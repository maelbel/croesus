# Design: export your data (CSV) and a PDF net worth report

Status: accepted, open questions settled (see Decisions). Tracks #175. Builds on household sharing (#205) and the
spreadsheet import (#174).

## Goal

Two ways to get your data out of Croesus, both in Settings (web and desktop):

- **Export everything**: a ZIP with one CSV per table of your own data, and a README documenting
  every column. It's for leaving, backing up by hand, or working on your figures in a spreadsheet.
- **Net worth report**: a PDF of totals, breakdown by account type, history and loans. It comes with
  or without charts, in English or French, for Mine or (in a household) Household.

Out of scope:
- restoring from an export (the encrypted backup on the roadmap is a separate item);
- exporting a single table, or a date range;
- scheduled or emailed reports;
- exporting chart snapshots (also a separate roadmap item).

## Where we start

- Nothing is exported today. `safe_csv_cell()` (`core/csv_safety.py`) exists for this and has no
  caller yet.
- Every user table has `user_id` (`Owned`). `scoped(db, Model, user)` is your own rows, and
  `readable` adds what household members share with you (#205).
- `holdings_for(db, user_id, scope)` gives the accounts and liabilities of Mine or Household.
  `get_current_net_worth` and `get_net_worth_history` (wealth) compute the figures the Dashboard
  shows, in the reference currency, and say which accounts or loans couldn't be converted.
- No PDF library is installed. pandas is.
- The API authenticates with a bearer token, so a plain `<a href>` can't download a file: the
  frontend has to fetch it as a blob. The desktop app (Tauri) has no save-file support: its plugins
  are shell, opener, process and log.
- Module boundaries are enforced (`tests/test_module_boundaries.py`). An export reads every app.

## 1. Where it lives

A new module, `app/modules/export/`, declared in `ALLOWED_DEPENDENCIES` as depending on `wealth`,
`cashflow` and `budget`. That way the other modules don't learn about exports, and it reuses their
models and services:

```
export/
  routes.py            GET /export/data.zip, GET /export/report.pdf
  tables.py            the list of exported tables and their documented columns
  csv_export.py        writes the ZIP from tables.py
  report/
    figures.py         what the report shows, computed from wealth's services
    pdf.py             lays it out with ReportLab
    text.py            the report's strings in en and fr, number and date formatting
    fonts/             Manrope Regular and Bold (OFL), with OFL.txt
```

## 2. The CSV export

### What's in it

One file per table, written only from rows whose `user_id` is yours. Your shared accounts and loans
are yours and are in it. Another member's are never in it, even when shared with you.

| File                        | Table                  | Notes |
|-----------------------------|------------------------|-------|
| `accounts.csv`              | accounts               | |
| `valuations.csv`            | valuations             | also the account's name and currency, readable by the spreadsheet import (below) |
| `holdings.csv`              | assets                 | with the account's name |
| `investment_operations.csv` | investment_operations  | with the account's name |
| `loans.csv`                 | liabilities            | |
| `loan_balances.csv`         | liability_balances     | with the loan's name |
| `transactions.csv`          | transactions           | with the account, category and payee names |
| `transaction_splits.csv`    | transaction_splits     | with the category name |
| `payees.csv`                | payees                 | |
| `payee_aliases.csv`         | payee_aliases          | |
| `categories.csv`            | categories             | with the parent's id |
| `rules.csv`                 | rules                  | |
| `recurring.csv`             | recurring              | with the account and payee names |
| `envelopes.csv`             | envelopes              | |
| `envelope_month_plans.csv`  | budget_month_plans     | with the envelope's name |
| `links.csv`                 | links                  | transfers, contributions, repayments |
| `bank_imports.csv`          | imports                | |
| `operation_imports.csv`     | operation_imports      | |
| `position_imports.csv`      | position_imports       | without `before` (internal undo data) |
| `valuation_imports.csv`     | valuation_imports      | without `before`; `account_ids` as `1;4` |
| `README.md`                 |                        | each file's columns, types and meaning, and the format rules below |

Each file keeps the row ids and foreign-key ids, so the files can be joined, and adds the readable
name beside a foreign key where it helps someone reading one file alone. `user_id` isn't written:
it's always you.

Left out, and said so in the README:

- **Sign-in and household**: `users`, `households`, `household_members`, `household_invites` (the
  last has no `user_id`, so the README names it in a line of its own).
  These are password hashes, invite token hashes, and other people.
- **The Assistant**: settings (an encrypted API key), conversations, messages, recaps, activity,
  confirmations. See open question 2.
- **Caches shared by everyone**: `fx_rate_cache`, `price_cache`, `price_history`, `price_series`.
- **App setup rather than data**: saved import layouts (`csv_layouts`, `operation_csv_layouts`,
  `position_csv_layouts`, `valuation_sheet_layouts`), `dashboard_layouts`, `app_preferences`, and
  the settings rows (`budget_settings`, `cashflow_settings`, `insights_settings`).
- `kept_separate_payees`: a "don't suggest merging these two" flag for payee cleanup.

`tables.py` is the single list: the export, the README and the tests all read it. A test fails when
a table with `user_id` is neither exported nor listed as left out, so a future table can't be
forgotten silently.

### Format

- UTF-8 with a BOM, so Excel shows accents; comma-delimited; CRLF line ends (RFC 4180). See open
  question 3.
- Header row with the column names in English (`snake_case`), the same as in the README.
- Numbers as plain numbers: dot decimal mark, no thousands separator, no currency sign (`-1234.50`).
- Dates `YYYY-MM-DD`, timestamps ISO 8601 in UTC (`2026-12-13T09:30:00Z`), booleans `true` /
  `false`, empty for none.
- **Every text cell goes through `safe_csv_cell()`**: labels, names, notes, enums. Numbers, dates and
  booleans are written by the exporter itself and can't start with a formula trigger, so a negative
  amount stays a number. A text cell that starts with `=`, `+`, `-`, `@`, a tab or a carriage
  return gets a leading `'`, and the README says so.
- Rows ordered by id (by date then id for valuations, transactions and balances).

### Read back by the spreadsheet import (#174)

`valuations.csv` starts with the columns the import's layout guess expects, in this order:

```
date,account,value,currency,note,fully_priced,id,account_id,created_at
2024-01-31,Livret A,1000.00,EUR,,true,12,3,2024-02-01T08:00:00Z
```

The guess then gives "one row per value", with the date, account, value and currency columns, a
comma delimiter and a dot decimal mark. Each account name is matched to the account of the same name.
Importing it back into the same Croesus shows every value as unchanged. A test checks that layout
guess and that round trip.

### Size

Built in a temporary file (`SpooledTemporaryFile`, kept in memory up to 10 MB), then streamed. Years
of transactions come to a few MB. File name: `croesus-export-2026-12-13.zip`.

## 3. The PDF report

### Options

- **Scope**: Mine (everything you own, shared or not) or Household. Household is offered only when
  you're in one, with the same accounts and loans as the Dashboard's Household view (`holdings_for`).
- **Charts**: with or without. Without, each chart becomes a table, which is good for printing in
  black and white.
- **Language**: English or French. It defaults to the app's language, and it decides the strings,
  number and date formats, and account type names.

Figures are in the reference currency, as on the Dashboard, with the same rules: the latest
valuation of each account, the current FX rate, and an account or loan with no FX rate left out of
the totals and listed.

### Pages

A4 portrait, 15 mm margins, Manrope, the app's chart colours. Every page has the footer
"Croesus · Net worth report · 13 December 2026 · Page 2 of 4".

**Page 1: Cover and summary**

```
┌──────────────────────────────────────────────┐
│ CROESUS (logo)                               │
│                                              │
│ Net worth report                             │
│ Alex Martin                    ← Mine        │
│ Household "Martin" — Alex, Sam ← Household   │
│   Includes what each member shares with the  │
│   household.                                 │
│ As of 13 December 2026 · in EUR              │
│──────────────────────────────────────────────│
│ Net worth            123 456,78 €            │
│ Assets               150 000,00 €            │
│ Loans                 26 543,22 €            │
│ Over 12 months       +8 210,00 € (+7.1 %)    │
│                                              │
│ ⚠ Left out, no exchange rate: Account X (CHF)│  ← only when partial
└──────────────────────────────────────────────┘
```

"Over 12 months" compares with the history point 12 months before today. It's left out when the
history is shorter.

**Page 2: Breakdown by account type**
- With charts: a donut of assets by account type, with a legend of type, value and share.
- Without: the same as a table.
- Then a table of every account, grouped by type in the breakdown's order: a band per type with its
  subtotal, then its accounts: name, institution, owner (Household only), date of its latest
  valuation, value in its own currency, value in the reference currency. Then a total. A long list
  runs onto more pages.

**Page 3: History**
- With charts: net worth over the whole history, month-end points, with assets and loans as two
  thinner lines.
- Without: a table of each year-end and the last 12 month-ends: assets, loans, net worth, change.
- A note repeats the history's known limits (the current FX rate on every date, and a loan without
  recorded balances counted at its current balance from its start date).

**Page 4: Loans** (left out when there are none)
- A table: name, type, owner (Household only), initial amount, remaining, monthly payment, rate, end
  date. Then a total.
- With charts: remaining balance over time per loan, from `liability_balances`, converted into the
  reference currency, when a loan has two recorded balances or more.

### Language

The report's strings live in `report/text.py`, a dictionary per language, like the frontend's
locales but only for these pages: around 40 strings, plus account and loan type names. Numbers and
dates are formatted by a small helper:

- French: `123 456,78 €`, `13 décembre 2026`;
- English: `€123,456.78`, `13 December 2026`.

No new dependency (Babel would be one).

### Library

**ReportLab** (BSD), new backend dependency. It draws the text, the tables and the charts (`Pie`,
`LinePlot`) itself, with no browser, no native GTK/Pango (WeasyPrint needs them, which is painful on
Windows and in the desktop app's bundled backend) and no matplotlib. Manrope is embedded from
`report/fonts/` (SIL Open Font License, which allows it). The PDF has a title, author "Croesus" and
language metadata.

File name: `croesus-net-worth-2026-12-13.pdf`, or `…-household-…` for Household.

## 4. API

```
GET /export/data.zip                                       → application/zip
GET /export/report.pdf?scope=mine|household&lang=en|fr&charts=true|false → application/pdf
```

- Both are rate-limited like the imports, and send `Content-Disposition: attachment` and
  `Cache-Control: no-store`.
- `scope=household` without a household falls back to Mine, as `holdings_for` does.
- They're read-only, so there's no history and no audit.

## 5. Frontend

**Settings › Export**: a new category, after Household and before the Danger zone, with two cards.

- **Export everything**: one line on what's in the ZIP, and that another member's shared items
  aren't. A "Download ZIP" button.
- **Net worth report**:
  - Mine / Household, only shown in a household;
  - a "Include charts" switch, on by default;
  - language, English or French, defaulting to the app's;
  - a "Download PDF" button.

Each button shows a spinner while the file is fetched, and an error toast if it fails.

`lib/download.ts` fetches the file with the token as a `Blob`, then saves it:

- **Browser**: an object URL and an `<a download>`.
- **Desktop**: a new Rust command, `save_file(name, bytes)`, in `src-tauri/src/lib.rs`. It opens
  the system's Save dialog (`tauri-plugin-dialog`, new) with the suggested name and writes the bytes
  where the user chose. Writing in Rust rather than with `tauri-plugin-fs` means the page gets no
  general file-system permission, only "save these bytes where the user just chose". The dialog is
  also the only way that behaves the same on Windows, macOS and Linux: WKWebView ignores
  `<a download>`.

i18n: every new string, in en and fr.

## 6. Tests

Backend (pytest), synthetic data only:

- **Every table**: the ZIP holds a file for each exported table, with the documented columns. A
  table with `user_id` is either exported or listed as left out. Every column has a README entry.
- **Only your rows**: with a second user who has data in every table, none of their rows is in your
  export, matched by id and by distinctive names.
- **Household**: a member's export doesn't contain another member's shared account, its valuations
  or holdings, or a shared loan. It does contain the member's own shared ones.
- **Formula safety**: a label, payee, account name and note starting with `=`, `+`, `-`, `@` and a
  tab come out with a leading `'`. A negative amount comes out as `-12.50`, unquoted.
- **Round trip**: `valuations.csv`, sent to `/valuation-imports/inspect`, is guessed as rows with the
  right columns. Its preview shows every value unchanged and nothing rejected.
- **Format**: BOM, CRLF, dot decimals, ISO dates, `true` / `false`.
- **PDF** (read back with `pypdf`, as a test dependency only): it opens, and has 3 or 4 pages
  (4 with loans) for a short account list. The cover says Mine or names the household. The totals match
  `get_current_net_worth`. French formatting appears with `lang=fr`. Without charts there are no
  drawings, and the tables are there instead. A loan-free user has no Loans page. A partial total is
  flagged.
- **API**: a 401 without a token, the rate limit, the headers, and `scope=household` without a
  household.
- The module boundary declaration.

Frontend (vitest): the Export section's options (scope only in a household, language default), and
`download.ts` for the browser path and the desktop path (with the Tauri command mocked).

"The PDF matches its design" is checked by eye: I'll attach the PDFs generated from the seed data
(Mine and Household, en and fr, with and without charts) to the PR.

## Implementation notes

- Manrope is embedded as static Regular and Bold, made from the OFL variable font Google Fonts
  ships (no Reserved Font Name). It has no narrow no-break space, so French groups thousands with a
  no-break space. A test checks every character of the report's strings is in the font.
- Rate limit: 10 exports a minute.
- `/export/report.pdf` takes a household scope, so it's in the household-sharing tests' list of
  routes reading shared data, with a test there.
- Reading `valuations.csv` back found two things in the spreadsheet import (#174), fixed there:
  - a column of whole numbers (`id`) voted for a decimal mark, so the guess had none;
  - Croesus's own computed values came back as new entries. A value equal to the day's computed
    one is now unchanged.
- Desktop: the `save_file` command takes the bytes as the raw request body and the suggested name in
  an `x-file-name` header. Rust isn't installed where this was built, so `src-tauri` was neither
  compiled nor run locally, and `Cargo.lock` gets `tauri-plugin-dialog` on the first `cargo` run
  (CI's `cargo check`).

## Decisions

1. **PDF library**: ReportLab (adds about 4 MB to the desktop app's backend).
2. **The Assistant's conversations and recaps** are left out of the CSV export.
3. **CSV format**: comma-delimited with a dot decimal mark, the same for everyone.
4. **Desktop save**: the system Save dialog, through a Rust command and `tauri-plugin-dialog`.
