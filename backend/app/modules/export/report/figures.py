"""What the net worth report shows, from wealth's own figures: the same totals, history and loans as
the Dashboard, for Mine or Household."""

import calendar
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.household import (
    Household,
    Scope,
    household_user_ids,
    membership_of,
    owner_names,
)
from app.core.users import User, shown_name
from app.modules.wealth.models import Account, Liability
from app.modules.wealth.services import fx
from app.modules.wealth.services.holdings import Holdings, holdings_for
from app.modules.wealth.services.liability_balances import balance_history
from app.modules.wealth.services.networth import (
    get_current_net_worth,
    get_net_worth_history,
    latest_valuations,
)


@dataclass(frozen=True)
class AccountLine:
    name: str
    type: str
    institution: str | None
    owner: str | None  # Household only
    currency: str
    latest_date: date | None
    value: Decimal | None  # in its own currency; None without any valuation
    converted: Decimal | None  # in the report's currency; None without a value or an exchange rate


@dataclass(frozen=True)
class TypeTotal:
    type: str
    value: Decimal
    share: Decimal  # of the assets counted, 0 to 1


@dataclass(frozen=True)
class HistoryPoint:
    date: date
    assets: Decimal
    loans: Decimal
    net_worth: Decimal


@dataclass(frozen=True)
class LoanLine:
    name: str
    type: str
    owner: str | None  # Household only
    currency: str
    initial: Decimal
    remaining: Decimal
    monthly: Decimal | None
    rate: Decimal | None
    end_date: date | None
    # Recorded balances, oldest first, in the report's currency (none without an exchange rate).
    balances: list[tuple[date, Decimal]] = field(default_factory=list)


@dataclass(frozen=True)
class ReportFigures:
    scope: Scope
    person: str  # Mine: the user's name
    household_name: str | None  # Household only
    members: list[str]  # Household only
    as_of: date
    currency: str
    net_worth: Decimal
    assets: Decimal
    loans_total: Decimal
    change_12_months: Decimal | None  # None when the history is shorter
    change_12_months_ratio: Decimal | None
    left_out: list[str]  # "Name (CHF)": no exchange rate, so not in the totals
    by_type: list[TypeTotal]
    accounts: list[AccountLine]
    history: list[HistoryPoint]  # month ends, then today
    loans: list[LoanLine]


def _months_before(day: date, months: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def _month_end(day: date) -> date:
    return date(day.year, day.month, calendar.monthrange(day.year, day.month)[1])


def month_ends(points: list[HistoryPoint], as_of: date) -> list[HistoryPoint]:
    """The history at each month's end (the latest point on or before it), the last one at `as_of`."""
    if not points:
        return []
    result: list[HistoryPoint] = []
    index = 0
    current: HistoryPoint | None = None
    day = _month_end(points[0].date)
    while True:
        cutoff = min(day, as_of)
        while index < len(points) and points[index].date <= cutoff:
            current = points[index]
            index += 1
        if current is not None:
            result.append(HistoryPoint(cutoff, current.assets, current.loans, current.net_worth))
        if cutoff == as_of:
            return result
        day = _month_end(date(day.year + day.month // 12, day.month % 12 + 1, 1))


def _on(points: list[HistoryPoint], day: date) -> HistoryPoint | None:
    before = [point for point in points if point.date <= day]
    return before[-1] if before else None


def _household(db: Session, user: User, scope: Scope) -> tuple[str | None, list[str]]:
    membership = membership_of(db, user.id) if scope == Scope.HOUSEHOLD else None
    if membership is None:
        return None, []
    household = db.get(Household, membership.household_id)
    names = owner_names(db, household_user_ids(db, user.id))
    return household.name if household else None, sorted(names.values(), key=str.casefold)


def _accounts(db: Session, holdings: Holdings, currency: str, owners: dict[int, str] | None) -> list[AccountLine]:
    latest = latest_valuations(db, holdings)
    lines = []
    for account in db.query(Account).filter(Account.id.in_(holdings.account_ids)):
        valuation = latest.get(account.id)
        converted = None
        if valuation is not None:
            try:
                converted = fx.convert(db, valuation.value, account.currency, currency)
            except fx.FxRateUnavailableError:
                converted = None
        lines.append(AccountLine(
            name=account.name, type=account.type.value, institution=account.institution,
            owner=owners.get(account.user_id) if owners is not None else None,
            currency=account.currency.value, latest_date=valuation.date if valuation else None,
            value=valuation.value if valuation else None, converted=converted,
        ))
    return sorted(lines, key=lambda line: (line.type, -(line.converted or 0), line.name.casefold()))


def _by_type(accounts: list[AccountLine]) -> list[TypeTotal]:
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for line in accounts:
        if line.converted is not None:
            totals[line.type] += line.converted
    counted = sum(totals.values(), Decimal(0))
    return sorted(
        (TypeTotal(kind, value, value / counted if counted else Decimal(0)) for kind, value in totals.items()),
        key=lambda total: -total.value,
    )


def _converted(db: Session, entries: list[tuple[date, Decimal]], currency: str, to: str) -> list[tuple[date, Decimal]]:
    try:
        return [(day, fx.convert(db, amount, currency, to)) for day, amount in entries]
    except fx.FxRateUnavailableError:
        return []


def _loans(db: Session, holdings: Holdings, currency: str, owners: dict[int, str] | None) -> list[LoanLine]:
    loans = db.query(Liability).filter(Liability.id.in_(holdings.liability_ids)).order_by(Liability.name).all()
    balances = balance_history(db, [loan.id for loan in loans])
    return [
        LoanLine(
            name=loan.name, type=loan.type.value, owner=owners.get(loan.user_id) if owners is not None else None,
            currency=loan.currency.value, initial=loan.initial_amount, remaining=loan.remaining_amount,
            monthly=loan.monthly_payment, rate=loan.interest_rate, end_date=loan.end_date,
            balances=_converted(db, balances.get(loan.id, []), loan.currency.value, currency),
        )
        for loan in loans
    ]


def report_figures(db: Session, user: User, scope: Scope, as_of: date) -> ReportFigures:
    household_name, members = _household(db, user, scope)
    scope = Scope.HOUSEHOLD if members else Scope.MINE
    holdings = holdings_for(db, user.id, scope)
    currency = get_settings().reference_currency
    owners = None
    if scope == Scope.HOUSEHOLD:
        account_owners = [a.user_id for a in db.query(Account).filter(Account.id.in_(holdings.account_ids))]
        loan_owners = [loan.user_id for loan in db.query(Liability).filter(Liability.id.in_(holdings.liability_ids))]
        owners = owner_names(db, [*account_owners, *loan_owners])

    totals = get_current_net_worth(db, holdings, currency)
    points = [
        HistoryPoint(date.fromisoformat(p["date"]), p["total_assets"], p["total_liabilities"], p["net_worth"])
        for p in get_net_worth_history(db, holdings, currency)
    ]
    history = month_ends(points, as_of)
    year_ago = _on(points, _months_before(as_of, 12))
    change = ratio = None
    if year_ago is not None:
        change = totals["net_worth"] - year_ago.net_worth
        ratio = change / abs(year_ago.net_worth) if year_ago.net_worth else None

    accounts = _accounts(db, holdings, currency, owners)
    loans = _loans(db, holdings, currency, owners)
    left_out = [
        *(f"{a.name} ({a.currency.value})" for a in db.query(Account).filter(Account.id.in_(totals["unconverted_accounts"]))),
        *(f"{loan.name} ({loan.currency.value})"
          for loan in db.query(Liability).filter(Liability.id.in_(totals["unconverted_liabilities"]))),
    ]
    return ReportFigures(
        scope=scope, person=shown_name(user), household_name=household_name, members=members, as_of=as_of,
        currency=currency, net_worth=totals["net_worth"], assets=totals["total_assets"],
        loans_total=totals["total_liabilities"], change_12_months=change, change_12_months_ratio=ratio,
        left_out=left_out, by_type=_by_type(accounts), accounts=accounts, history=history, loans=loans,
    )
