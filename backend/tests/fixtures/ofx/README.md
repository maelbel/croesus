# OFX / QFX test files

**Every file in this folder is synthetic.** None comes from a real account: the amounts,
labels, bank and account numbers are made up. Each one reproduces formatting quirks seen in
exports from French banks, so the parser is tested against them:

| File | Format | Quirks covered |
| --- | --- | --- |
| `bank_a_ofx1_cp1252.ofx` | OFX 1.x (SGML) | Windows-1252 accents, CRLF line endings, leaf tags with no closing tag, `NAME` + `MEMO` labels, dates with a time and time zone, `&amp;` entity, closing balance |
| `bank_b_ofx1_no_fitid.ofx` | OFX 1.x (SGML) | No `FITID`, decimal commas, leaf tags that *are* closed, two identical purchases on the same day |
| `bank_c_ofx2.ofx` | OFX 2.x (XML) | UTF-8, XML declaration and `<?OFX?>` header, closing balance |
| `bank_d_card.qfx` | QFX (OFX 1.x) | Credit card statement (`CCSTMTRS`), Intuit `INTU.BID` tag |

## Adding real exports

Real exports catch quirks these files don't. To add one:

1. Export a short period (a week is enough) from your bank as OFX or QFX.
2. Anonymize it **before** copying it here: replace the account and bank numbers (`ACCTID`,
   `BANKID`, `BRANCHID`), the `FITID`s, every `NAME`/`MEMO` that identifies a person or place,
   and the amounts if you prefer. Keep the structure, encoding and line endings unchanged.
3. Save it in `real/` (e.g. `real/bank_x_2026.ofx`).

`test_ofx_parser.py` picks up every `real/*.ofx` and `real/*.qfx` file automatically and checks
it parses with every transaction accepted.
