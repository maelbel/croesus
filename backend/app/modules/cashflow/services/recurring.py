"""Recurring payments: found in the ledger, confirmed by the user, then followed.

Detection looks for payments to the same payee, on the same account, of about the same amount
(within 25 % of the latest one, so a price change or a drifting bill stays one series), at a
regular interval: weekly, monthly or yearly. It only ever *suggests*: nothing counts as a bill
until the user confirms it, and a dismissed suggestion is never made again.

A recurring payment's payments are links of kind "recurring" (transaction → recurring). New
transactions are matched as they arrive (import or by hand) when they land near a due date;
each match also updates the expected amount, so the history shows when the price changed.

Money moved to your own accounts (the outgoing half of a transfer, or a contribution to an
investment account) is followed the same way: a regular one is **savings**, a recurring expense
that's not a bill. The incoming half of a transfer is never recurring income.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import pairwise

from fastapi import HTTPException
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.modules.cashflow.models import Payee, Transaction
from app.modules.cashflow.models.recurring import (
    Recurring,
    RecurringInterval,
    RecurringKind,
    RecurringStatus,
)
from app.modules.cashflow.services.schedule import TOLERANCE_DAYS, Schedule
from app.modules.cashflow.services.transfers import not_spending_ids_select
from app.platform.links import (
    Link,
    LinkOrigin,
    add_link,
    remove_links_of,
    remove_links_of_many,
)

RECURRING = "recurring"
AMOUNT_TOLERANCE = Decimal("0.25")
LOOKBACK = timedelta(days=760)  # two yearly payments and some slack
GAP_DAYS = {  # days between two payments, banks' weekend shifts included
    RecurringInterval.WEEKLY: (5, 9),
    RecurringInterval.MONTHLY: (25, 36),
    RecurringInterval.YEARLY: (350, 380),
}
MIN_PAYMENTS = {RecurringInterval.WEEKLY: 4, RecurringInterval.MONTHLY: 3, RecurringInterval.YEARLY: 2}
ACTIVE = (RecurringStatus.SUGGESTED, RecurringStatus.CONFIRMED)


def today() -> date:
    return datetime.now(UTC).date()


def schedule_of(recurring: Recurring) -> Schedule:
    return Schedule(recurring.interval, recurring.anchor_day, recurring.anchor_month)


def kind_of(amount: Decimal) -> RecurringKind:
    return RecurringKind.INCOME if amount > 0 else RecurringKind.EXPENSE


def similar_amounts(a: Decimal, b: Decimal) -> bool:
    a, b = abs(a), abs(b)
    return abs(a - b) <= AMOUNT_TOLERANCE * max(a, b)


def _links(db: Session, user_id: int):
    return db.query(Link).filter(
        Link.user_id == user_id, Link.kind == RECURRING, Link.source_type == "transaction"
    )


def linked_transaction_ids_select(user_id: int):
    return select(Link.source_id).where(
        Link.user_id == user_id, Link.kind == RECURRING, Link.source_type == "transaction"
    )


def _not_money_coming_from_own_accounts(user_id: int):
    """Transactions that can be a recurring payment: anything but the incoming half of money
    moved between your own accounts (the outgoing half is savings)."""
    return ~and_(Transaction.amount > 0, Transaction.id.in_(not_spending_ids_select(user_id)))


def between_own_accounts(db: Session, user_id: int, recurring_ids: list[int]) -> set[int]:
    """The recurring items (of these) whose payments move money to or from your own accounts:
    savings, not bills or income."""
    if not recurring_ids:
        return set()
    rows = db.query(Link.target_id).filter(
        Link.user_id == user_id,
        Link.kind == RECURRING,
        Link.source_type == "transaction",
        Link.target_id.in_(recurring_ids),
        Link.source_id.in_(not_spending_ids_select(user_id)),
    ).distinct()
    return {recurring_id for (recurring_id,) in rows}


def confirmed_payment_ids_select(user_id: int):
    """Every transaction that's a payment of a confirmed recurring item (a bill, or income)."""
    confirmed = select(Recurring.id).where(Recurring.user_id == user_id, Recurring.status == RecurringStatus.CONFIRMED)
    return linked_transaction_ids_select(user_id).where(Link.target_id.in_(confirmed))


# --- Payments and due dates ---------------------------------------------------------------


def payments_of(db: Session, user_id: int, recurring_ids: list[int]) -> dict[int, list[tuple[date, Decimal]]]:
    """recurring id -> (date, amount) of each linked payment, oldest first."""
    if not recurring_ids:
        return {}
    rows = (
        db.query(Link.target_id, Transaction.date, Transaction.amount)
        .join(Transaction, Transaction.id == Link.source_id)
        .filter(Link.user_id == user_id, Link.kind == RECURRING, Link.target_id.in_(recurring_ids))
        .order_by(Transaction.date, Transaction.id)
    )
    history: dict[int, list[tuple[date, Decimal]]] = defaultdict(list)
    for recurring_id, day, amount in rows:
        history[recurring_id].append((day, amount))
    return history


def next_due(recurring: Recurring, last_paid: date | None) -> date:
    """The next due date: the one after the latest payment's, never before `start_date`."""
    schedule = schedule_of(recurring)
    first = next(schedule.dates_from(recurring.start_date))
    if last_paid is None:
        return first
    return max(first, schedule.next_due_after(last_paid))


@dataclass(frozen=True)
class PriceChange:
    date: date
    previous_amount: Decimal
    amount: Decimal

    @property
    def went_up(self) -> bool:
        return self.amount > self.previous_amount


def last_price_change(payments: list[tuple[date, Decimal]]) -> PriceChange | None:
    """The latest payment whose amount differs from the one before it."""
    for (_, before), (day, after) in reversed(list(pairwise(payments))):
        if abs(after) != abs(before):
            return PriceChange(day, abs(before), abs(after))
    return None


@dataclass(frozen=True)
class ExpectedPayment:
    recurring_id: int
    account_id: int
    payee_id: int
    payee_name: str
    kind: RecurringKind
    interval: RecurringInterval
    date: date
    amount: Decimal  # signed: money out is negative


def expected_payments(
    db: Session, user_id: int, start: date, end: date, account_ids: list[int] | None = None
) -> list[ExpectedPayment]:
    """Payments of confirmed recurring items due in [start, end], by date. A due date already
    past (not seen in the ledger yet) isn't carried forward."""
    query = db.query(Recurring, Payee.name).join(Payee, Payee.id == Recurring.payee_id).filter(
        Recurring.user_id == user_id, Recurring.status == RecurringStatus.CONFIRMED
    )
    if account_ids is not None:
        query = query.filter(Recurring.account_id.in_(account_ids))
    rows = query.all()
    history = payments_of(db, user_id, [r.id for r, _ in rows])
    expected = []
    for recurring, payee_name in rows:
        payments = history.get(recurring.id, [])
        due = next_due(recurring, payments[-1][0] if payments else None)
        sign = 1 if recurring.kind is RecurringKind.INCOME else -1
        for day in schedule_of(recurring).between(max(start, due), end):
            expected.append(
                ExpectedPayment(
                    recurring.id, recurring.account_id, recurring.payee_id, payee_name,
                    recurring.kind, recurring.interval, day, sign * recurring.amount,
                )
            )
    return sorted(expected, key=lambda p: (p.date, p.kind is RecurringKind.EXPENSE, p.payee_name.lower()))


PER_YEAR = {RecurringInterval.WEEKLY: 52, RecurringInterval.MONTHLY: 12, RecurringInterval.YEARLY: 1}


@dataclass(frozen=True)
class RecurringView:
    """A recurring item with what its payments say: next due date, history, price change."""

    recurring: Recurring
    payee_name: str
    payments: list[tuple[date, Decimal]]
    savings: bool = False  # money moved to your own accounts, not a bill

    @property
    def last_paid(self) -> date | None:
        return self.payments[-1][0] if self.payments else None

    @property
    def next_date(self) -> date:
        return next_due(self.recurring, self.last_paid)

    @property
    def yearly_amount(self) -> Decimal:
        return (self.recurring.amount * PER_YEAR[self.recurring.interval]).quantize(Decimal("0.01"))

    @property
    def monthly_amount(self) -> Decimal:
        return (self.recurring.amount * PER_YEAR[self.recurring.interval] / 12).quantize(Decimal("0.01"))

    @property
    def last_price_change(self) -> PriceChange | None:
        return last_price_change(self.payments)


def recurring_views(db: Session, user_id: int, recurrings: list[Recurring]) -> list[RecurringView]:
    names = dict(
        db.query(Payee.id, Payee.name).filter(Payee.id.in_({r.payee_id for r in recurrings}))
    ) if recurrings else {}
    ids = [r.id for r in recurrings]
    history = payments_of(db, user_id, ids)
    savings = between_own_accounts(db, user_id, ids)
    return [RecurringView(r, names.get(r.payee_id, ""), history.get(r.id, []), r.id in savings) for r in recurrings]


# --- Detection ----------------------------------------------------------------------------


def _clusters_by_amount(transactions: list[Transaction]) -> list[list[Transaction]]:
    """Split one payee's transactions (newest first) into series of similar amounts, each
    compared with its latest amount."""
    clusters: list[list[Transaction]] = []
    for transaction in transactions:
        cluster = next((c for c in clusters if similar_amounts(c[0].amount, transaction.amount)), None)
        if cluster is None:
            clusters.append([transaction])
        else:
            cluster.append(transaction)
    return clusters


def _regular_run(payments: list[Transaction], interval: RecurringInterval, on: date) -> list[Transaction] | None:
    """The latest payments (newest first) spaced at `interval`, if there are enough of them and
    the series hasn't stopped. Any gap off the interval ends the run."""
    low, high = GAP_DAYS[interval]
    if (on - payments[0].date).days > high + TOLERANCE_DAYS[interval]:
        return None
    run = [payments[0]]
    for payment in payments[1:]:
        if not low <= (run[-1].date - payment.date).days <= high:
            break
        run.append(payment)
    return run if len(run) >= MIN_PAYMENTS[interval] else None


def _anchor(run: list[Transaction], interval: RecurringInterval) -> tuple[int, int | None]:
    """(anchor_day, anchor_month): the most common day of the month (the later one on a tie,
    so payments on the 31st, 28 Feb and 30 Apr anchor on the 31st)."""
    if interval is RecurringInterval.WEEKLY:
        return run[0].date.weekday(), None
    days = Counter(payment.date.day for payment in run)
    day = max(days.items(), key=lambda item: (item[1], item[0]))[0]
    return day, run[0].date.month if interval is RecurringInterval.YEARLY else None


def _known(existing: list[Recurring], account_id: int, payee_id: int, kind: RecurringKind,
           interval: RecurringInterval, amount: Decimal) -> bool:
    return any(
        r.account_id == account_id and r.payee_id == payee_id and r.kind == kind
        and r.interval == interval and similar_amounts(r.amount, amount)
        for r in existing
    )


def detect_recurring(db: Session, user_id: int, on: date | None = None) -> list[Recurring]:
    """Suggest the recurring payments the ledger shows and nobody has confirmed or dismissed
    yet. Returns the new suggestions; their payments are linked to them."""
    on = on or today()
    transactions = (
        db.query(Transaction)
        .filter(
            Transaction.user_id == user_id,
            Transaction.payee_id.isnot(None),
            Transaction.amount != 0,
            Transaction.date >= on - LOOKBACK,
            Transaction.date <= on,
            _not_money_coming_from_own_accounts(user_id),
            Transaction.id.notin_(linked_transaction_ids_select(user_id)),
        )
        .order_by(Transaction.date.desc(), Transaction.id.desc())
        .all()
    )
    groups: dict[tuple[int, int, RecurringKind], list[Transaction]] = defaultdict(list)
    for transaction in transactions:
        groups[(transaction.account_id, transaction.payee_id, kind_of(transaction.amount))].append(transaction)

    existing = db.query(Recurring).filter(Recurring.user_id == user_id).all()
    suggestions = []
    for (account_id, payee_id, kind), payee_transactions in groups.items():
        for cluster in _clusters_by_amount(payee_transactions):
            for interval in RecurringInterval:
                run = _regular_run(cluster, interval, on)
                if run is None:
                    continue
                amount = abs(run[0].amount)
                if not _known(existing, account_id, payee_id, kind, interval, amount):
                    anchor_day, anchor_month = _anchor(run, interval)
                    recurring = Recurring(
                        user_id=user_id, account_id=account_id, payee_id=payee_id, kind=kind,
                        status=RecurringStatus.SUGGESTED, interval=interval, anchor_day=anchor_day,
                        anchor_month=anchor_month, amount=amount, start_date=run[-1].date,
                    )
                    db.add(recurring)
                    db.flush()
                    for payment in run:
                        add_link(db, user_id, ("transaction", payment.id), (RECURRING, recurring.id), RECURRING, LinkOrigin.AUTO)
                    existing.append(recurring)
                    suggestions.append(recurring)
                break
    db.flush()
    return suggestions


# --- Following new payments ---------------------------------------------------------------


def match_payments(db: Session, user_id: int, transaction_ids: list[int]) -> int:
    """Link each of these transactions to the recurring item (suggested or confirmed) it pays:
    same account, payee and direction, a similar amount, on or after its next due date (within
    the tolerance). The item's expected amount follows the payment. Returns how many matched."""
    if not transaction_ids:
        return 0
    recurrings = db.query(Recurring).filter(Recurring.user_id == user_id, Recurring.status.in_(ACTIVE)).all()
    if not recurrings:
        return 0
    transactions = (
        db.query(Transaction)
        .filter(
            Transaction.user_id == user_id,
            Transaction.id.in_(transaction_ids),
            Transaction.payee_id.isnot(None),
            _not_money_coming_from_own_accounts(user_id),
            Transaction.id.notin_(linked_transaction_ids_select(user_id)),
        )
        .order_by(Transaction.date, Transaction.id)
        .all()
    )
    history = payments_of(db, user_id, [r.id for r in recurrings])
    last_paid = {recurring_id: payments[-1][0] for recurring_id, payments in history.items()}
    matched = 0
    for transaction in transactions:
        for recurring in recurrings:
            if (
                recurring.account_id != transaction.account_id
                or recurring.payee_id != transaction.payee_id
                or recurring.kind != kind_of(transaction.amount)
                or not similar_amounts(recurring.amount, transaction.amount)
            ):
                continue
            settled = schedule_of(recurring).due_date_paid_by(transaction.date)
            if settled is None or settled < next_due(recurring, last_paid.get(recurring.id)):
                continue
            add_link(db, user_id, ("transaction", transaction.id), (RECURRING, recurring.id), RECURRING, LinkOrigin.AUTO)
            last_paid[recurring.id] = max(transaction.date, last_paid.get(recurring.id, transaction.date))
            recurring.amount = abs(transaction.amount)
            matched += 1
            break
    db.flush()
    return matched


# --- Changes made by the user, or following other rows ------------------------------------


def reschedule(
    recurring: Recurring, interval: RecurringInterval, anchor_day: int, anchor_month: int | None, on: date
) -> None:
    """Change when it's due, from `on`: payments made on the old schedule don't move the new
    one into the past. Weekly anchors on a weekday (0-6), monthly on a day (1-31), yearly on a
    day and a month."""
    if interval is RecurringInterval.WEEKLY and not 0 <= anchor_day <= 6:
        raise HTTPException(status_code=422, detail="A weekly payment is anchored on a weekday, 0 (Monday) to 6.")
    if interval is not RecurringInterval.WEEKLY and not 1 <= anchor_day <= 31:
        raise HTTPException(status_code=422, detail="The day of the month goes from 1 to 31.")
    if (interval is RecurringInterval.YEARLY) != (anchor_month is not None):
        raise HTTPException(status_code=422, detail="Only a yearly payment has a month, and it needs one.")
    recurring.interval, recurring.anchor_day, recurring.anchor_month = interval, anchor_day, anchor_month
    recurring.start_date = max(recurring.start_date, on)


def confirm(db: Session, recurring: Recurring) -> None:
    recurring.status = RecurringStatus.CONFIRMED
    db.flush()


def dismiss(db: Session, recurring: Recurring) -> None:
    """Not recurring: its payments are let go, and the row stays so it's never suggested again."""
    recurring.status = RecurringStatus.DISMISSED
    remove_links_of(db, recurring.user_id, (RECURRING, recurring.id))
    db.flush()


def delete_recurring_where(db: Session, user_id: int, *criteria) -> None:
    """Delete the user's recurring items matching `criteria`, with their links (SQLite doesn't
    enforce the foreign keys' ON DELETE CASCADE)."""
    query = db.query(Recurring).filter(Recurring.user_id == user_id, *criteria)
    remove_links_of_many(db, user_id, RECURRING, [r.id for r in query])
    query.delete(synchronize_session=False)
    db.flush()
