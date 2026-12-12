"""Wrappers you could open: the French tax wrappers Insights knows, and whether you have each one.

A wrapper is "opened" when at least one of your accounts is of its kind and has money on it,
"empty" when you have such accounts but they're all at zero (or not valued yet), and "missing"
when you have none. Observations from your accounts, not advice.
"""

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.orm import Session

from app.modules.insights.models import InsightsSettings
from app.modules.insights.service import PEA_CEILING, SAVINGS_CEILINGS
from app.modules.wealth.models import Account, AccountType, SavingsKind
from app.modules.wealth.services.holdings import Holdings
from app.modules.wealth.services.networth import latest_valuations

# PER: what can be deducted from 2026 payments, from 2025 work income (employees). Revised every
# year with the PASS (plafond annuel de la sécurité sociale): update them each January.
PER_INCOME_SHARE = Decimal("0.10")
PER_FLOOR = Decimal(4_710)
PER_CAP = Decimal(37_680)


@dataclass(frozen=True)
class Wrapper:
    key: str
    ceiling: Decimal | None  # a deposit ceiling; None when there's none (assurance-vie) or it depends on income (PER)
    income_tested: bool = False  # only open to incomes under a limit: eligibility is yours to say


WRAPPERS = (
    Wrapper("livret_a", SAVINGS_CEILINGS[SavingsKind.LIVRET_A]),
    Wrapper("ldds", SAVINGS_CEILINGS[SavingsKind.LDDS]),
    Wrapper("lep", SAVINGS_CEILINGS[SavingsKind.LEP], income_tested=True),
    Wrapper("pea", PEA_CEILING),
    Wrapper("life_insurance", None),
    Wrapper("per", None),
)
KEYS = {w.key for w in WRAPPERS}


def _key(account: Account) -> str | None:
    if account.type == AccountType.REGULATED_SAVINGS and account.savings_kind in (
        SavingsKind.LIVRET_A, SavingsKind.LDDS, SavingsKind.LEP,
    ):
        return account.savings_kind.value
    if account.type in (AccountType.PEA, AccountType.LIFE_INSURANCE, AccountType.PER):
        return account.type.value
    return None


@dataclass
class WrapperStatus:
    wrapper: Wrapper
    status: str  # "opened", "empty" or "missing"
    hidden: bool
    eligible: bool | None  # for an income-tested wrapper: what you said; None otherwise


def wrapper_statuses(db: Session, holdings: Holdings, settings: InsightsSettings | None) -> list[WrapperStatus]:
    accounts = db.query(Account).filter(Account.id.in_(holdings.account_ids)).all()
    values = latest_valuations(db, holdings)
    held: dict[str, bool] = {}  # key -> whether any of its accounts has money on it
    for account in accounts:
        key = _key(account)
        if key is None:
            continue
        funded = account.id in values and values[account.id].value > 0
        held[key] = held.get(key, False) or funded
    hidden = set(settings.hidden_wrappers or []) if settings else set()
    lep_eligible = bool(settings and settings.lep_eligible)
    return [
        WrapperStatus(
            wrapper,
            "missing" if wrapper.key not in held else ("opened" if held[wrapper.key] else "empty"),
            wrapper.key in hidden,
            lep_eligible if wrapper.income_tested else None,
        )
        for wrapper in WRAPPERS
    ]
