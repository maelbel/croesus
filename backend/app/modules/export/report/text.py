"""The report's words, numbers and dates, in English and French.

Only the strings these pages need; the app's own translations live in the frontend. French groups
thousands with a no-break space (U+00A0: the narrow one isn't in the embedded font).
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

STRINGS: dict[Lang, dict[str, str]] = {
    Lang.EN: {
        "title": "Net worth report",
        "household": "Household",
        "household_named": "Household “{name}”",
        "household_note": "Includes what each member shares with the household.",
        "as_of": "As of {date} · in {currency}",
        "net_worth": "Net worth",
        "assets": "Assets",
        "loans": "Loans",
        "over_12_months": "Over 12 months",
        "left_out": "Left out of the totals, no exchange rate: {names}.",
        "footer": "Croesus · Net worth report · {date} · Page {page} of {pages}",
        "by_type": "Breakdown by account type",
        "type": "Type",
        "value": "Value",
        "share": "Share",
        "other_types": "Other types",
        "accounts": "Accounts",
        "account": "Account",
        "institution": "Institution",
        "owner": "Owner",
        "latest_value": "Latest value",
        "value_own_currency": "In its currency",
        "value_reference": "In {currency}",
        "no_value": "No value yet",
        "subtotal": "Subtotal",
        "total": "Total",
        "history": "History",
        "history_empty": "No values recorded yet.",
        "history_note": "Each account counts at its latest value on or before each date, converted at today's "
                        "exchange rate. A loan without recorded balances counts at its current balance from its "
                        "start date.",
        "date": "Date",
        "change": "Change",
        "year_ends": "Year ends",
        "last_12_months": "Last 12 months",
        "loan": "Loan",
        "initial": "Borrowed",
        "remaining": "Remaining",
        "monthly": "Monthly",
        "rate": "Rate",
        "ends": "Ends",
        "loan_balances": "Remaining balance over time",
        "no_loans": "No loans.",
        "author": "Croesus",
    },
    Lang.FR: {
        "title": "Bilan patrimonial",
        "household": "Foyer",
        "household_named": "Foyer « {name} »",
        "household_note": "Comprend ce que chaque membre partage avec le foyer.",
        "as_of": "Au {date} · en {currency}",
        "net_worth": "Patrimoine net",
        "assets": "Actifs",
        "loans": "Emprunts",
        "over_12_months": "Sur 12 mois",
        "left_out": "Exclus des totaux, faute de taux de change : {names}.",
        "footer": "Croesus · Bilan patrimonial · {date} · Page {page} sur {pages}",
        "by_type": "Répartition par type de compte",
        "type": "Type",
        "value": "Valeur",
        "share": "Part",
        "other_types": "Autres types",
        "accounts": "Comptes",
        "account": "Compte",
        "institution": "Établissement",
        "owner": "Titulaire",
        "latest_value": "Dernière valeur",
        "value_own_currency": "Dans sa devise",
        "value_reference": "En {currency}",
        "no_value": "Pas encore de valeur",
        "subtotal": "Sous-total",
        "total": "Total",
        "history": "Historique",
        "history_empty": "Aucune valeur enregistrée.",
        "history_note": "Chaque compte est pris à sa dernière valeur connue à chaque date, convertie au taux de "
                        "change du jour. Un emprunt sans soldes enregistrés est pris à son solde actuel à partir "
                        "de sa date de début.",
        "date": "Date",
        "change": "Variation",
        "year_ends": "Fins d'année",
        "last_12_months": "12 derniers mois",
        "loan": "Emprunt",
        "initial": "Emprunté",
        "remaining": "Restant dû",
        "monthly": "Mensualité",
        "rate": "Taux",
        "ends": "Fin",
        "loan_balances": "Restant dû dans le temps",
        "no_loans": "Aucun emprunt.",
        "author": "Croesus",
    },
}

ACCOUNT_TYPES: dict[Lang, dict[str, str]] = {
    Lang.EN: {
        "checking": "Checking account", "regulated_savings": "Regulated savings", "pea": "PEA",
        "life_insurance": "Life insurance", "per": "PER (retirement)", "brokerage": "Brokerage account",
        "crypto": "Crypto", "real_estate": "Real estate", "scpi": "SCPI", "other": "Other",
    },
    Lang.FR: {
        "checking": "Compte courant", "regulated_savings": "Épargne réglementée", "pea": "PEA",
        "life_insurance": "Assurance-vie", "per": "PER (retraite)", "brokerage": "Compte-titres",
        "crypto": "Crypto", "real_estate": "Immobilier", "scpi": "SCPI", "other": "Autre",
    },
}

LOAN_TYPES: dict[Lang, dict[str, str]] = {
    Lang.EN: {"mortgage": "Mortgage", "consumer_loan": "Consumer loan", "other": "Other"},
    Lang.FR: {"mortgage": "Prêt immobilier", "consumer_loan": "Crédit à la consommation", "other": "Autre"},
}


class Words:
    """The report's text and formats in one language."""

    def __init__(self, lang: Lang) -> None:
        self.lang = lang

    def __call__(self, key: str, **values: object) -> str:
        return STRINGS[self.lang][key].format(**values)

    def account_type(self, value: str) -> str:
        return ACCOUNT_TYPES[self.lang][value]

    def loan_type(self, value: str) -> str:
        return LOAN_TYPES[self.lang][value]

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
