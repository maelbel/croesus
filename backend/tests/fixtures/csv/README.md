# CSV test files

**Every file in this folder is synthetic.** None comes from a real account: the amounts, labels
and account numbers are made up. Each one reproduces formatting seen in bank CSV exports:

| File | Layout | Quirks covered |
| --- | --- | --- |
| `bank_e_fr_debit_credit.csv` | `;`, `dd/mm/yyyy`, `,` decimals | Windows-1252 accents, CRLF, account info lines before the header, newest first, separate debit and credit columns (debits written positive), `1 234,56` with a non-breaking space, balance column |
| `bank_f_fr_signed.csv` | `;`, `dd/mm/yyyy`, `,` decimals | UTF-8 with BOM, one signed amount column with `€`, `-1 234,56` with a narrow no-break space, quoted labels containing `;`, two identical purchases on the same day |
| `bank_g_en_comma.csv` | `,`, `yyyy-mm-dd`, `.` decimals | `1,234.56` thousands, quoted fields containing `,`, balance column, oldest first |
| `bank_h_broker_decimals.csv` | `,`, `yyyy-mm-dd`, `.` decimals | A broker's export: every field quoted, amounts with 6 decimals (`10.000000`), an ISO timestamp column before the date, CRLF |

## Adding real exports

1. Export a short period from your bank as CSV.
2. Anonymize it **before** copying it here: account numbers, names in labels, and amounts if you
   prefer. Keep the separators, encoding and line endings unchanged.
3. Save it in `real/`, next to a `.json` file with the same name holding its layout (the same
   fields as the `csv_layout` sent to the API, e.g. `real/bank_x.csv` + `real/bank_x.json`).

`test_csv_import.py` picks up every `real/*.csv` that has a layout and checks every row is read.
