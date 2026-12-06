"""What leaves the server, and what never does.

Everything sent to a provider is listed in OUTBOUND_DATA, each entry with the read scope that
allows it (the settings screen shows that list, filtered by the user's switches, before a cloud
provider is saved). Free text written by banks or the user (labels, payee, account and category
names, notes, questions) goes through `redact` first, so account numbers, IBANs and card numbers
never leave, whichever the provider. Amounts are never redacted: they're figures Croesus
computed, sent in their own fields, not inside the text.
"""

import enum
import re
from dataclasses import dataclass

REDACTED = "[redacted]"

# An IBAN: country code and check digits, then 11 to 30 letters or digits, written in one piece
# or in groups of four (the last group shorter and with a digit, so the next word isn't taken).
_IBAN = re.compile(
    r"\b[A-Z]{2}\d{2}(?:[A-Z0-9]{11,30}|(?:[ -]?[A-Z0-9]{4}){3,7}(?:[ -]?(?=[A-Z0-9]{0,3}\d)[A-Z0-9]{1,4})?)\b",
    re.IGNORECASE,
)
# An account or card number: 9 digits or more, possibly in groups; masked card numbers too
# (XXXX XXXX XXXX 1234, ****1234).
_LONG_NUMBER = re.compile(r"(?<![\d.,])\d(?:[ -]?\d){8,}(?![\d.,])")
_MASKED_NUMBER = re.compile(r"(?:[X*]{4}[ -]?){1,3}\d{4}\b", re.IGNORECASE)


def redact(text: str) -> str:
    text = _IBAN.sub(REDACTED, text)
    text = _MASKED_NUMBER.sub(REDACTED, text)
    return _LONG_NUMBER.sub(REDACTED, text)


class Scope(str, enum.Enum):
    """What the Assistant may read, one switch each in its settings."""

    TRANSACTIONS = "transactions"  # and payees, categories, income and spending
    ACCOUNTS = "accounts"  # and valuations, balances
    ENVELOPES = "envelopes"
    LIABILITIES = "liabilities"
    NOTES = "notes"  # the user's own notes on transactions


@dataclass(frozen=True)
class OutboundData:
    source: str
    fields: tuple[str, ...]
    scope: Scope | None  # None: always sent


OUTBOUND_DATA = (
    OutboundData("your_questions", ("text",), None),
    OutboundData("transactions", ("date", "amount", "cleaned_label", "payee", "category"), Scope.TRANSACTIONS),
    OutboundData("categories", ("name",), Scope.TRANSACTIONS),
    OutboundData("payees", ("name",), Scope.TRANSACTIONS),
    OutboundData("income_and_spending", ("monthly_totals", "category_totals", "savings_rate"), Scope.TRANSACTIONS),
    OutboundData("accounts", ("name", "type", "currency", "value", "projected_balance", "expected_bills"), Scope.ACCOUNTS),
    OutboundData("envelopes", ("name", "target", "available", "spent", "left_to_spend"), Scope.ENVELOPES),
    OutboundData("liabilities", ("name", "remaining", "monthly_payment", "interest_rate"), Scope.LIABILITIES),
    OutboundData("notes", ("your_notes_on_transactions",), Scope.NOTES),
)

# Whatever the settings say.
NEVER_SENT = (
    "account_numbers",
    "ibans",
    "card_numbers",
    "raw_bank_labels",
    "raw_bank_files",
    "account_notes",
    "institutions",
    "api_keys",
)
