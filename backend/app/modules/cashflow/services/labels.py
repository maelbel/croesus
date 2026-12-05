import re

_SPACES = re.compile(r"\s+")


def clean_label(label: str) -> str:
    """The bank's text, tidied for display: collapsed whitespace, no surrounding spaces.
    Payee extraction (stripping card numbers, CB/PRLV prefixes...) comes later (#91)."""
    return _SPACES.sub(" ", label).strip()


def normalize_label(label: str) -> str:
    """The form used to recognise the same transaction across imports: case- and
    whitespace-insensitive."""
    return clean_label(label).casefold()
