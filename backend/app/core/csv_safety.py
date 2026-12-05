"""Protection against CSV formula injection, for every CSV file Croesus writes.

Bank labels and payee names are untrusted text. A cell starting with `=`, `+`, `-` or `@` (or a
tab or carriage return, which some spreadsheets skip before evaluating) is run as a formula when
the exported file is opened in Excel, LibreOffice or Google Sheets, e.g. a label like
`=HYPERLINK("http://evil.example","click")`.

**Any export must pass every text cell through safe_csv_cell().** Numbers should be written as
numbers, not text: they don't need it, and a negative amount must not gain a quote.
"""

_FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")


def safe_csv_cell(value: str) -> str:
    """The text as a spreadsheet will display it, never as a formula: a leading apostrophe is
    added when the text starts with a formula trigger."""
    return f"'{value}" if value.startswith(_FORMULA_TRIGGERS) else value
