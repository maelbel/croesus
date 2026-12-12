"""What Insights computes on the server: contributions vs performance across investment accounts,
and how far each tax wrapper is from its legal deposit ceiling.

The rest of the page (savings rate, emergency fund, debt payoff) reuses figures other apps already
serve, so it isn't repeated here.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.cashflow.models import Transaction
from app.modules.cashflow.services.contributions import contribution_flows_by_owner
from app.modules.cashflow.services.transfers import transfer_ids_select
from app.modules.wealth.models import Account, AccountType, SavingsKind
from app.modules.wealth.services import fx
from app.modules.wealth.services.holdings import Holdings
from app.modules.wealth.services.networth import latest_valuations
from app.modules.wealth.services.operation_ledger import (
    accounts_with_operations,
    income_costs,
)

INVESTMENT_TYPES = (
    AccountType.PEA, AccountType.LIFE_INSURANCE, AccountType.PER, AccountType.BROKERAGE, AccountType.CRYPTO, AccountType.SCPI,
)

# Legal deposit ceilings, in euros. Interest credited can take a balance past them; deposits can't.
PEA_CEILING = Decimal(150_000)
SAVINGS_CEILINGS = {
    SavingsKind.LIVRET_A: Decimal(22_950),
    SavingsKind.LDDS: Decimal(12_000),
    SavingsKind.LEP: Decimal(10_000),
}
NEAR_CEILING = Decimal("0.95")
CENT = Decimal("0.01")


@dataclass
class Investment:
    account: Account
    value: Decimal | None  # latest valuation, in the account's currency
    paid_in: Decimal | None  # contributions linked to it; None when none are linked yet


@dataclass
class Ceiling:
    account: Account
    ceiling: Decimal
    used: Decimal  # deposits counted against the ceiling
    basis: str  # "contributions" (PEA) or "balance_less_interest" (regulated savings)
    balance: Decimal | None

    @property
    def left(self) -> Decimal:
        return max(Decimal(0), self.ceiling - self.used)

    @property
    def ratio(self) -> Decimal:
        return self.used / self.ceiling


def _interest(db: Session, user_id: int, account_ids: list[int]) -> dict[int, Decimal]:
    """Credits on each account that aren't a transfer from another of your accounts: interest."""
    if not account_ids:
        return {}
    rows = (
        db.query(Transaction.account_id, func.sum(Transaction.amount))
        .filter(Transaction.user_id == user_id, Transaction.account_id.in_(account_ids), Transaction.amount > 0,
                Transaction.id.not_in(transfer_ids_select(user_id)))
        .group_by(Transaction.account_id)
        .all()
    )
    return {account_id: total for account_id, total in rows}


def investments(db: Session, holdings: Holdings) -> list[Investment]:
    accounts = (
        db.query(Account).filter(Account.id.in_(holdings.account_ids), Account.type.in_(INVESTMENT_TYPES)).order_by(Account.name).all()
    )
    values = latest_valuations(db, holdings)
    paid = contribution_flows_by_owner(db, {a.id: a.user_id for a in accounts})
    return [
        Investment(a, values[a.id].value if a.id in values else None, paid[a.id].total if a.id in paid else None)
        for a in accounts
    ]


@dataclass(frozen=True)
class OperationsSummary:
    since: date
    income: Decimal
    realized_gains: Decimal
    fees: Decimal
    accounts: list[int]
    unconverted: list[int]


def operations_summary(db: Session, holdings: Holdings, today: date) -> OperationsSummary | None:
    """Dividends and interest, realized gains and fees since the first operation of each account
    with a broker history, in the reference currency; None when no account has one."""
    reference = get_settings().reference_currency
    accounts = {a.id: a for a in db.query(Account).filter(Account.id.in_(holdings.account_ids))}
    income = gains = fees = Decimal(0)
    counted: list[int] = []
    unconverted: list[int] = []
    starts: list[date] = []
    for account_id in accounts_with_operations(db, holdings.account_ids):
        figures = income_costs(db, account_id, today)
        period = figures.since_start
        currency = accounts[account_id].currency
        try:
            converted = [fx.convert(db, amount, currency, reference)
                         for amount in (period.dividends + period.interest, period.realized_gains, period.fees)]
        except fx.FxRateUnavailableError:
            unconverted.append(account_id)
            continue
        income, gains, fees = income + converted[0], gains + converted[1], fees + converted[2]
        counted.append(account_id)
        if figures.first_operation is not None:
            starts.append(figures.first_operation)
    if not counted and not unconverted:
        return None
    return OperationsSummary(
        since=min(starts, default=today),
        income=income.quantize(CENT),
        realized_gains=gains.quantize(CENT),
        fees=fees.quantize(CENT),
        accounts=sorted(counted),
        unconverted=sorted(unconverted),
    )


def investment_totals(db: Session, investments: list[Investment]) -> tuple[Decimal, Decimal, list[int]]:
    """Value and paid in over the accounts with contributions, in the reference currency, and the
    accounts left out because their currency couldn't be converted."""
    reference = get_settings().reference_currency
    value = paid_in = Decimal(0)
    unconverted = []
    for item in investments:
        if item.paid_in is None or item.value is None:
            continue
        try:
            value += fx.convert(db, item.value, item.account.currency, reference)
            paid_in += fx.convert(db, item.paid_in, item.account.currency, reference)
        except fx.FxRateUnavailableError:
            unconverted.append(item.account.id)
    return value.quantize(CENT), paid_in.quantize(CENT), unconverted


def ceilings(db: Session, holdings: Holdings) -> list[Ceiling]:
    """Each PEA (from its contributions) and each Livret A, LDDS or LEP (its balance less the
    interest seen in the ledger), against its ceiling, closest to it first."""
    accounts = db.query(Account).filter(Account.id.in_(holdings.account_ids)).order_by(Account.name).all()
    values = latest_valuations(db, holdings)
    paid = contribution_flows_by_owner(db, {a.id: a.user_id for a in accounts})
    savings = [a for a in accounts if a.type == AccountType.REGULATED_SAVINGS and a.savings_kind in SAVINGS_CEILINGS]
    interest = _interest(db, holdings.user_id, [a.id for a in savings])
    result = []
    for account in accounts:
        balance = values[account.id].value if account.id in values else None
        if account.type == AccountType.PEA:
            # Deposits only: a withdrawal doesn't free up room under the ceiling.
            deposited = paid[account.id].deposited if account.id in paid else Decimal(0)
            result.append(Ceiling(account, PEA_CEILING, deposited, "contributions", balance))
        elif account in savings and balance is not None:
            used = max(Decimal(0), balance - interest.get(account.id, Decimal(0))).quantize(CENT)
            result.append(Ceiling(account, SAVINGS_CEILINGS[account.savings_kind], used, "balance_less_interest", balance))
    return sorted(result, key=lambda c: c.ratio, reverse=True)


def five_years_after(opened: date | None) -> date | None:
    """A PEA's 5th anniversary: from then, withdrawals keep its tax advantage."""
    if opened is None:
        return None
    try:
        return opened.replace(year=opened.year + 5)
    except ValueError:  # 29 February
        return opened.replace(year=opened.year + 5, day=28)
