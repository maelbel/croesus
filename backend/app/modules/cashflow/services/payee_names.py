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
import unicodedata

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


# What else varies in a label: a month/year reference (10/2026), taken before _NOISE's dates
# would cut it to "10/20", and a card number with its middle masked (4970XXXX1234), taken after
# _NOISE has removed "CARTE 4970XXXX1234" whole.
_MONTH_YEAR = re.compile(r"\b\d{1,2}/\d{4}\b")
_MASKED_CARD = re.compile(r"\b\d{2,}[X*]{2,}\d{2,}\b", re.IGNORECASE)


def label_pattern(label: str) -> str:
    """A bank label without what changes from one transaction to the next (dates, card and
    reference numbers), its payment-type prefix kept: how the payee's bank labels are shown.

        CB SUPERMARCHE DU COIN 02/11 PARIS 4970XXXX1234  ->  CB SUPERMARCHE DU COIN PARIS
    """
    text = _SPACES.sub(" ", label).strip()
    text = _MONTH_YEAR.sub(" ", text)
    for pattern in _NOISE[:-1]:  # the last one trims a trailing "DU"/"LE", part of a name here
        text = pattern.sub(" ", text)
    text = _MASKED_CARD.sub(" ", text)
    return _EDGES.sub("", _SPACES.sub(" ", text))[:200]


# Little words that don't tell two payees apart ("SUPERMARCHE DU COIN" / "SUPERMARCHE COIN").
_LITTLE_WORDS = {"de", "du", "des", "la", "le", "les", "l", "d", "et", "a", "au", "aux", "en", "the", "of", "and"}


def name_words(name: str) -> frozenset[str]:
    """The words of a payee name that identify it: lower case, accents and punctuation dropped,
    little words left out."""
    folded = unicodedata.normalize("NFD", name.casefold())
    folded = "".join(char for char in folded if not unicodedata.combining(char))
    return frozenset(word for word in re.split(r"[^a-z0-9]+", folded) if word and word not in _LITTLE_WORDS)
