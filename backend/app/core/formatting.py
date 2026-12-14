"""Numbers, amounts and dates written in English or French, for what the server words itself (the
PDF report, e-mails). The app's own translations live in the frontend. French groups thousands with a
no-break space (U+00A0: the narrow one isn't in the PDF report's embedded font).
"""

from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from enum import StrEnum


class Lang(StrEnum):
    EN = "en"
    FR = "fr"


_MONTHS = {
    Lang.EN: ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
              "November", "December"),
    Lang.FR: ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
              "novembre", "décembre"),
}
_SHORT_MONTHS = {
    Lang.EN: ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
    Lang.FR: ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."),
}
_SYMBOLS = {"EUR": "€", "USD": "$", "GBP": "£", "JPY": "¥"}
_NBSP = " "


class Formats:
    """Numbers, amounts and dates in one language."""

    def __init__(self, lang: Lang) -> None:
        self.lang = lang

    def number(self, value: Decimal, places: int = 2) -> str:
        """`1,234.56` / `1 234,56`, without a sign."""
        quantum = Decimal(1).scaleb(-places)
        text = f"{abs(value).quantize(quantum, rounding=ROUND_HALF_EVEN):,.{places}f}"
        if self.lang == Lang.FR:
            text = text.replace(",", _NBSP).replace(".", ",")
        return text

    def money(self, value: Decimal, currency: str, signed: bool = False) -> str:
        """`€1,234.56`, `CHF 1,234.56` / `1 234,56 €`. `signed` writes a + on a positive amount."""
        sign = "-" if value < 0 else ("+" if signed and value > 0 else "")
        number = self.number(value)
        symbol = _SYMBOLS.get(currency)
        if self.lang == Lang.FR:
            return f"{sign}{number}{_NBSP}{symbol or currency}"
        return f"{sign}{symbol}{number}" if symbol else f"{sign}{currency}{_NBSP}{number}"

    def percent(self, value: Decimal, signed: bool = False) -> str:
        """`7.1%` / `7,1 %`, from a ratio (0.071)."""
        sign = "-" if value < 0 else ("+" if signed and value > 0 else "")
        number = self.number(value * 100, places=1)
        return f"{sign}{number}{_NBSP}%" if self.lang == Lang.FR else f"{sign}{number}%"

    def rate(self, value: Decimal) -> str:
        """An interest rate already in percent: `3.25%` / `3,25 %`."""
        number = self.number(value, places=2)
        return f"{number}{_NBSP}%" if self.lang == Lang.FR else f"{number}%"

    def date(self, value: date) -> str:
        """`13 December 2026` / `13 décembre 2026`."""
        day = "1er" if self.lang == Lang.FR and value.day == 1 else str(value.day)
        return f"{day} {_MONTHS[self.lang][value.month - 1]} {value.year}"

    def short_date(self, value: date) -> str:
        """`13 Dec 2026` / `13 déc. 2026`."""
        return f"{value.day} {self.month(value)}"

    def month(self, value: date) -> str:
        """`Dec 2026` / `déc. 2026`."""
        return f"{_SHORT_MONTHS[self.lang][value.month - 1]} {value.year}"
