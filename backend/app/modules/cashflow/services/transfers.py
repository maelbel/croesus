"""Transfers between your own cash accounts.

Money moved from checking to a Livret A shows up twice: a debit on one account and the matching
credit on the other. Paired, the two are one transfer: shown once, and never counted as income,
spending or envelope spending.

Pairing is automatic for new transactions: same absolute amount, opposite signs, two different
accounts of the same owner, at most 3 days apart. The closest date wins; a true tie is left
unpaired rather than guessed. Pairs can also be made or undone by hand. A pair is a link of kind
"transfer" from the debit to the credit.
"""

from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import and_, or_, select, union
from sqlalchemy.orm import Session

from app.modules.cashflow.models import Transaction
from app.modules.cashflow.services.splits import parts_of
from app.platform.links import Link, LinkOrigin, add_link

TRANSFER = "transfer"
MAX_DAYS_APART = 3


def _transfer_links(db: Session, user_id: int):
    return db.query(Link).filter(
        Link.user_id == user_id,
        Link.kind == TRANSFER,
        Link.source_type == "transaction",
        Link.target_type == "transaction",
    )


def paired_ids(db: Session, user_id: int, transaction_ids: list[int] | None = None) -> dict[int, int]:
    """transaction id -> the other transaction of its transfer, for the given ids (or all)."""
    query = _transfer_links(db, user_id)
    if transaction_ids is not None:
        if not transaction_ids:
            return {}
        query = query.filter(or_(Link.source_id.in_(transaction_ids), Link.target_id.in_(transaction_ids)))
    pairs: dict[int, int] = {}
    for link in query:
        pairs[link.source_id] = link.target_id
        pairs[link.target_id] = link.source_id
    return pairs


def transfer_ids_select(user_id: int):
    """A SELECT of every transaction id that's half of a transfer, for NOT IN filters."""
    links = select(Link.source_id).where(
        Link.user_id == user_id, Link.kind == TRANSFER, Link.source_type == "transaction"
    )
    return union(links, select(Link.target_id).where(
        Link.user_id == user_id, Link.kind == TRANSFER, Link.target_type == "transaction"
    ))


def not_spending_selects(user_id: int) -> list:
    """The parts of not_spending_ids_select, for callers that add their own to the same flat
    UNION (SQLite rejects a UNION nested inside another one within NOT IN (...))."""
    return [
        select(Link.source_id).where(Link.user_id == user_id, Link.kind == TRANSFER, Link.source_type == "transaction"),
        select(Link.target_id).where(Link.user_id == user_id, Link.kind == TRANSFER, Link.target_type == "transaction"),
        select(Link.source_id).where(
            Link.user_id == user_id, Link.kind == "contribution", Link.source_type == "transaction"
        ),
    ]


def not_spending_ids_select(user_id: int):
    """Every transaction that's never income or spending: both sides of transfers between your
    own accounts, and contributions to your investment accounts."""
    return union(*not_spending_selects(user_id))


def annotate(db: Session, user_id: int, transactions: list[Transaction]) -> list[Transaction]:
    """Set `transfer_with`, `contribution_to` (account), `repayment_of` (liability) and
    `recurring_of` (the recurring payment it's one of) on each transaction for the API response,
    and `splits`, its parts when split across categories."""

    ids = [t.id for t in transactions]
    pairs = paired_ids(db, user_id, ids)
    targets: dict[str, dict[int, int]] = {"contribution": {}, "repayment": {}, "recurring": {}}
    if ids:
        for link in db.query(Link).filter(
            Link.user_id == user_id,
            Link.kind.in_(list(targets)),
            Link.source_type == "transaction",
            Link.source_id.in_(ids),
        ):
            targets[link.kind][link.source_id] = link.target_id
    for transaction in transactions:
        transaction.transfer_with = pairs.get(transaction.id)
        transaction.contribution_to = targets["contribution"].get(transaction.id)
        transaction.repayment_of = targets["repayment"].get(transaction.id)
        transaction.recurring_of = targets["recurring"].get(transaction.id)
    parts = parts_of(db, user_id, ids)
    for transaction in transactions:
        transaction.splits = parts.get(transaction.id, [])
    return transactions


def _link(db: Session, user_id: int, a: Transaction, b: Transaction, origin: LinkOrigin) -> None:
    debit, credit = (a, b) if a.amount < 0 else (b, a)
    add_link(db, user_id, ("transaction", debit.id), ("transaction", credit.id), TRANSFER, origin)


def pair_transfers(db: Session, user_id: int, transaction_ids: list[int]) -> int:
    """Pair each of these transactions with its counterpart on another account, when exactly one
    closest candidate exists. Returns how many pairs were made."""
    if not transaction_ids:
        return 0
    already = paired_ids(db, user_id)
    made = 0
    candidates = (
        db.query(Transaction)
        .filter(Transaction.user_id == user_id, Transaction.id.in_(transaction_ids))
        .order_by(Transaction.date, Transaction.id)
        .all()
    )
    for transaction in candidates:
        if transaction.id in already or transaction.amount == 0:
            continue
        window = timedelta(days=MAX_DAYS_APART)
        matches = [
            other
            for other in db.query(Transaction).filter(
                Transaction.user_id == user_id,
                Transaction.account_id != transaction.account_id,
                Transaction.amount == -transaction.amount,
                and_(Transaction.date >= transaction.date - window, Transaction.date <= transaction.date + window),
            )
            if other.id not in already
        ]
        if not matches:
            continue
        distances = sorted((abs((m.date - transaction.date).days), m.id, m) for m in matches)
        if len(distances) > 1 and distances[0][0] == distances[1][0]:
            continue  # two equally close candidates: don't guess
        other = distances[0][2]
        _link(db, user_id, transaction, other, LinkOrigin.AUTO)
        already[transaction.id], already[other.id] = other.id, transaction.id
        made += 1
    db.flush()
    return made


def pair_by_hand(db: Session, user_id: int, a: Transaction, b: Transaction) -> None:
    if a.id == b.id or a.account_id == b.account_id:
        raise HTTPException(status_code=422, detail="A transfer is between two different accounts.")
    if a.amount != -b.amount or a.amount == 0:
        raise HTTPException(status_code=422, detail="A transfer's two sides must have the same amount, one out and one in.")
    already = paired_ids(db, user_id, [a.id, b.id])
    if a.id in already or b.id in already:
        raise HTTPException(status_code=409, detail="One of these transactions is already part of a transfer.")
    _link(db, user_id, a, b, LinkOrigin.USER)
    db.flush()


def unpair(db: Session, user_id: int, transaction_id: int) -> None:
    _transfer_links(db, user_id).filter(
        or_(Link.source_id == transaction_id, Link.target_id == transaction_id)
    ).delete(synchronize_session=False)
    db.flush()
