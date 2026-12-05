"""Turning a bank label into a payee name.

French bank labels wrap the payee in noise that changes from one transaction to the next: the
payment type (CB, PRLV SEPA, VIR…), card numbers, dates, and phrases like "FACTURE CARTE DU
12/03". Stripping it leaves the part that identifies who was paid:

    CB CARREFOUR MARKET 12/03 CARTE 4970XXXX1234   ->  CARREFOUR MARKET
    PRLV SEPA EDF CLIENTS PARTICULIERS             ->  EDF CLIENTS PARTICULIERS

Migration 048da2d218d3 keeps a frozen copy of this logic for its backfill; changing the rules here
only affects transactions imported afterwards.
"""

import re

# Payment-type prefixes, longest first so "PAIEMENT CB" wins over "CB".
_PREFIXES = [
    "PAIEMENT PAR CARTE",
    "PAIEMENT CB",
    "ACHAT CB",
    "CARTE BANCAIRE",
    "PRLV SEPA",
    "PRELEVEMENT SEPA",
    "PRÉLÈVEMENT SEPA",
    "PRELEVEMENT",
    "PRÉLÈVEMENT",
    "VIR SEPA INST",
    "VIR SEPA",
    "VIREMENT SEPA",
    "VIR INST",
    "VIREMENT",
    "RETRAIT DAB",
    "RETRAIT",
    "ECHEANCE PRET",
    "ÉCHÉANCE PRÊT",
    "AVOIR CB",
    "CARTE",
    "PRLV",
    "VIR",
    "CB",
]
_PREFIX = re.compile(r"^(?:" + "|".join(re.escape(p) for p in _PREFIXES) + r")\b[\s:.-]*", re.IGNORECASE)
_NOISE = [
    re.compile(r"\b(?:FACTURE|FACT)\s+CARTE\s+DU\s+\S+", re.IGNORECASE),
    re.compile(r"\bCARTE\s+[X\d*]{4,}\S*", re.IGNORECASE),
    re.compile(r"\b[X*]{2,}\d{2,}\b", re.IGNORECASE),
    re.compile(r"\b\d{1,2}[/.-]\d{1,2}(?:[/.-]\d{2,4})?\b"),
    re.compile(r"\b(?:[ÉE]CH[ÉE]ANCE\s+)?N\s*[°º]\s*\d+", re.IGNORECASE),
    # Month names change every month ("SALAIRE MARS", "SALAIRE AVRIL"): one payee, not twelve.
    re.compile(
        r"\b(?:JANVIER|F[ÉE]VRIER|MARS|AVRIL|MAI|JUIN|JUILLET|AO[ÛU]T|SEPTEMBRE|OCTOBRE|NOVEMBRE|D[ÉE]CEMBRE"
        r"|JANUARY|FEBRUARY|MARCH|APRIL|JUNE|JULY|AUGUST|SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b\d{4,}\b"),
    re.compile(r"\b(?:DU|LE)\s*$", re.IGNORECASE),
]
_SPACES = re.compile(r"\s+")
_EDGES = re.compile(r"^[\s\-_.,:;/*]+|[\s\-_.,:;/*]+$")


def payee_name(label: str) -> str | None:
    """The payee part of a bank label, or None when nothing meaningful is left."""
    text = _SPACES.sub(" ", label).strip()
    for _ in range(2):  # "PAIEMENT CB CB ..." style double prefixes
        text = _PREFIX.sub("", text)
    for pattern in _NOISE:
        text = pattern.sub(" ", text)
    text = _EDGES.sub("", _SPACES.sub(" ", text))
    if len(text) < 2 or not re.search(r"[A-Za-zÀ-ÿ]", text):
        return None
    return text[:200]


def payee_key(name: str) -> str:
    """How payee names are matched: case-insensitive, whitespace-insensitive."""
    return _SPACES.sub(" ", name).strip().casefold()[:200]
