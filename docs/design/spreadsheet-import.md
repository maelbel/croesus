# Design: import history from a spreadsheet

Status: accepted, open questions settled (see Decisions). Tracks #174. Builds on the Import page (#195) and household sharing (#205).

## Goal

Someone moving from a spreadsheet tracker uploads it once and gets their valuation history, instead of
typing it in by hand. A fourth kind of file on the Import page, next to bank, positions and
operations: a CSV or XLSX of **valuations** (date, value, account), across one or several accounts,
with a preview before anything is saved and an undo afterwards.

Out of scope: transactions (they keep the bank import), holdings, loans and their balances, currency
conversion, formulas, and importing into another member's account.

## Where we start

- `valuations` (`wealth/models/valuation.py`): `account_id`, `date`, `value` (14,2), `note`,
  `fully_priced`. There is no uniqueness on (account, date); the latest entry of a day is the one
  that counts (`networth.latest_valuations`).
- Two kinds of valuation are computed, not entered, and are told apart by their note:
  - `AUTO_VALUATION_NOTE` ("Auto-calculated from holdings"): today's value of an account with
    holdings. It's rewritten on each sync, but never over a manual entry for the same day.
  - `LEDGER_VALUATION_NOTE` ("Derived from transactions"): one per day with transactions on a cash
    account. They're all deleted and recomputed on every change, from the manual valuations
    (`manual_anchors`), and skip days that already have a valuation.
  Every other valuation is manual: the user's own figure.
- The three existing imports each go into **one** account. They share the following:
  `platform/file_import/` (upload size cap of 5 MB, rate limit, CSV decoding, strict
  `parse_number` / `parse_date`, errors meant for the user), the flow
  File → Columns → Review → Saved (`fileImportFlow.ts`), saved CSV layouts, and an import record
  kept in the history with `undone_at`. An import can be undone for 30 days (`UNDO_WINDOW`), but
  not while a later import of the same account is still in place (`has_later_import`). Undo puts
  things back as they were, whether they were edited since or not.
- Imports are owner-only since #205: `scoped(db, Account, user)`, so another member's shared account
  is a 404.
- Nothing reads XLSX yet. The only dependency that could, `pandas`, would need `openpyxl` anyway.

## 1. Reading the file

### Format

Detected from content, not the name: an XLSX is a ZIP (`PK\x03\x04`) holding `xl/workbook.xml`.
Everything else is read as CSV, as today. `.xls` (the old binary format) and `.ods` are refused
with a message saying to save the file as XLSX or CSV.

### XLSX: `platform/file_import/xlsx.py` (new)

Uses `openpyxl` (new backend dependency) in `read_only=True, data_only=True` mode, so formulas are
never evaluated: a formula cell reads as the value the spreadsheet last saved, and a cell with no
saved value reads as empty. The file is untrusted, so:

- the 5 MB upload cap applies as for any import, and the ZIP's declared uncompressed size is checked
  before opening it (refused above 50 MB), against ZIP bombs;
- XML inside is read by openpyxl via `defusedxml` when installed (it already is), so DTDs and
  entities are refused;
- at most 20 sheets, 5,000 rows and 200 columns are read; more is refused with a message, not
  truncated silently;
- macros (`.xlsm`), external links and embedded objects are ignored, never followed.

Cells come out typed: an Excel date becomes a `date` without going through a date format, and a
number becomes a `Decimal` from its stored value (so no decimal-mark question). A cell holding text
goes through the same `parse_date` / `parse_number` as CSV, so a date or amount typed as text is
read by the same strict rules.

A workbook with several sheets: the user picks the sheet. By default it's the one with the most
rows (the first of them on a tie), as a tracker often starts with a short notes or readme sheet.

### CSV

As today: `decode_csv`, `guess_delimiter`, `inspect_rows`. Delimiter, decimal mark and date format
are part of the layout.

### Shared output

Both readers produce a grid of cells (`str | date | Decimal | None`), so everything after it
(layouts, parsing, preview) is the same for CSV and XLSX.

## 2. Layouts

Two shapes, chosen on the Columns step and guessed on inspection (a header row with several numeric
columns after a date column suggests "one column per account").

**One row per value**

| Date       | Account       | Value    | Currency |
|------------|---------------|----------|----------|
| 2024-01-31 | Savings       | 1 000,00 | EUR      |

The user picks the date, account and value columns, plus an optional currency column. Each distinct
value of the account column is mapped to one of their accounts (or to "skip").

**One column per account**

| Date       | Savings  | Brokerage |
|------------|----------|-----------|
| 2024-01-31 | 1 000,00 | 2 000,00  |

The user picks the date column, then maps each other column to an account (or "skip"). An empty cell
means "no value that day" and isn't a rejected row.

Common settings: header row (yes/no, plus rows to skip above it), sheet (XLSX), and delimiter,
decimal mark and date format (CSV or text cells).

**Account mapping** is always confirmed by the user. A column header or account value that matches an
account name (case and accents ignored) is pre-selected, nothing more. Only the user's own accounts
are offered (section 5).

**Saved layout**: one per user (`valuation_sheet_layouts`, unique on `user_id`), not per account
because one file covers several. It stores the shape, the column choices and the account mapping by
header text, so next month's file with the same columns is ready to review. A mapping to an account
that no longer exists, or is no longer the user's, is dropped when read back.

## 3. Rows and preview

Each (account, date, value) read from the file becomes one of:

- **new**: the account has no manual valuation that day;
- **update**: it has one with a different value (the preview shows the old and the new value);
- **unchanged**: it has one with the same value (nothing is written);
- **rejected**, with the reason, the line (and the column in the wide shape):
  - the date or value can't be read (the reason from `parse_date` / `parse_number`);
  - a value of 1e12 or more (the column holds 14 digits, 2 after the mark);
  - the currency column is set and doesn't match the account's currency (no conversion);
  - the same account and date twice in the file (both are rejected: neither is guessed to be right);
  - the account is mapped to "skip" (counted, not listed one by one).

The rows that can be read are imported, and the rejected ones are listed. The preview is computed
from the file sent again with the layout, like the other imports: nothing is stored before Save.

**Computed valuations**: a day that only has a computed valuation (auto or ledger) shows as **new**,
with "replaces the calculated value X" in the preview. The import never edits a computed valuation.
It adds a manual one, which already takes precedence: the ledger skips days that have a valuation,
and the holdings sync never overwrites a manual entry for today. Undo removes the manual one, and
the computed one comes back on the next sync.
A value equal to the day's computed one is **unchanged** and nothing is written, so a Croesus export
read back (#175) leaves computed values computed.

**Several manual valuations on the same day**: the latest one is updated, as it's the one that
counts. The others are left alone.

Imported valuations get the note "Imported from a spreadsheet", and `fully_priced = True`. That note
isn't a computed-valuation note, so the ledger treats them as manual anchors, which is what they are.

## 4. Storage, history and undo

### Model

```
valuation_imports   id, user_id (Owned), file_name, format ('csv' | 'xlsx'),
                    account_ids    JSON  [int]     -- every account the import wrote to
                    added_count, changed_count, unchanged_count, skipped_count, rejected_count
                    before         JSON  {"added_ids": [...],
                                          "changed": [{"id", "value", "note", "fully_priced"}]}
                    imported_at, undone_at
valuation_sheet_layouts  id, user_id (Owned) unique, settings JSON, updated_at
```

`account_ids` is a list (not a single `account_id` column, unlike the other imports) because one
file covers several accounts. The history's account filter matches an import if the account is in
the list.

### Save

In one transaction: insert the new valuations, update the changed ones, write the record, then for
each cash account touched call `sync_ledger_valuations`, and for each account with holdings
`sync_account_valuation_from_holdings`, so computed values follow the new anchors.

### Undo

Same rules as the other imports: within 30 days, and not while a later spreadsheet import that wrote
to any of the same accounts is still in place. Undo deletes the valuations in `added_ids` that still
exist and belong to an account in `account_ids`. It puts back the value, note and `fully_priced` of
each one in `changed`, whether it was edited since or not, and skips any that were deleted since.
Then it re-syncs computed valuations as on save. The record stays in the history with `undone_at`
set.

So undo touches exactly the valuations the import created or updated, and nothing else.

### API (`wealth/routes/valuation_imports.py`)

```
POST   /valuation-imports/inspect   file              → format, sheets, first rows, guessed and saved layout,
                                                        the accounts values can go into
POST   /valuation-imports/preview   file + layout     → rows by status, rejected with reasons
POST   /valuation-imports           file + layout     → the record (201); saves the layout if asked
GET    /valuation-imports                             → the user's records, newest first
DELETE /valuation-imports/{id}                        → undo (204)
```

Not under `/accounts/{id}/` as the other imports are, since one file covers several accounts. Same
rate limit as the other imports.

## 5. Only into your own accounts

- The Columns step offers only `scoped(db, Account, user)` accounts, never `readable` ones: another
  member's shared account doesn't appear, even in the Household view.
- Preview and Save check every mapped account id against `scoped`. An id that isn't the user's
  makes the whole request a 404 (`Account not found`), as for any other owned row. It isn't a
  rejected row, because the UI never offers such an id, so receiving one isn't a file problem.
- Undo and the history read only the user's own records (`scoped(db, ValuationImport, user)`).
- Every account type is offered. Valuations aren't restricted by type, unlike broker files.

## 6. Frontend

- `importHub.ts`: `spreadsheet` becomes a fourth `ImportKind`. Unlike the other three it isn't tied
  to one account. The Import page shows it as its own entry ("Valuation history from a
  spreadsheet") next to the account picker, rather than as a kind of the chosen account.
  `importStepsRoute('spreadsheet')` goes to a new `import-spreadsheet` route.
- Steps, with the existing `ImportSteps.vue`: File (CSV/XLSX, sheet picker) → Columns (shape,
  columns, account mapping, live check) → Review (new / update with old → new / unchanged, by
  account, rejected rows with reasons) → Saved (counts, undo).
  `fileImportFlow.ts` assumes one `accountId` and a URL under the account, so the spreadsheet store
  either generalizes `base` to not need an account or has its own small flow. I'll decide when
  implementing, preferring the change that keeps the three existing stores untouched.
- `ImportHistory.vue` lists spreadsheet imports with the other kinds. Its account filter matches on
  `account_ids`, and undo goes through `useImportUndo`.
- i18n: every new string, in the existing locales.

## 7. Tests

Backend (pytest), synthetic fixtures only, with XLSX fixtures built in the test with openpyxl rather
than checked in as binaries:

- both shapes import, from CSV and XLSX;
- unreadable rows are listed with their reason, and the rest import;
- duplicate (account, date) in the file, currency mismatch, empty cells in the wide shape;
- new / update / unchanged against existing manual valuations, and a computed valuation replaced
  rather than edited;
- undo removes exactly what was created and restores exactly what was updated, and is refused for a
  later import or past 30 days;
- ledger and holdings valuations re-synced after save and after undo;
- another member's shared account: not in the inspection's accounts, and preview, save and undo
  refuse it (404);
- XLSX safety: formulas read as saved values, a ZIP bomb, too many rows/sheets, `.xls` refused,
  not an XLSX despite the name.

Frontend (vitest): the hub's new kind, the layout guess, the mapping and the history filter on
`account_ids`.

## Implementation notes

- The ledger's note (`LEDGER_VALUATION_NOTE`) moved to `wealth/models/valuation.py`, so wealth can
  tell computed valuations from manual ones without importing from cash flow. Cash flow re-exports it.
- After save and undo, each account written to gets `VALUATION_RECORDED` (the ledger re-syncs through
  it) and a holdings sync.
- The layout guess: a column of whole numbers (an id) reads with either decimal mark, so it has no
  say in the decimal mark (#175, found reading back an export).
- `parse_number` no longer crashes on a cell holding only a currency code or a sign ("EUR", "-"): it
  refuses it as not a number, like any other unreadable value.

## Decisions

1. **Negative values** are imported as written, as a manual entry allows them (an overdrawn checking
   account). There's no warning.
2. **Values past 2 decimals** are rounded half-even to 2, as the column stores them. The preview
   shows the rounded value next to what the file says.
3. **Notes**: a spreadsheet's note column isn't imported in this first version.
4. **Existing values**: the Review step has one "Also update existing values" switch, on by default.
   When it's off, updates are counted as skipped and nothing existing is written.
