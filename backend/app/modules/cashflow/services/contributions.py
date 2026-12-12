"""What was paid into each investment account, from one place (#188, rule 1).

An account's contributions are the cash transfers linked to it (marked by hand, by a rule or by
Croesus) until its broker history starts, then the deposits and withdrawals of that history:
- an account without imported operations: every linked transfer, as before;
- an account with operations: linked transfers dated before its first operation, plus its
  deposits (+) and withdrawals (−). A transfer from then on is the same money as a deposit in the
  history, so it isn't counted twice.

Paid-in figures (Contributions vs performance, the benchmark's XIRR) use the net flows. The PEA
ceiling counts deposits only (`deposited`): a withdrawal doesn't free up room under it.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.modules.cashflow.models import Transaction
from app.modules.cashflow.services.allocations import CONTRIBUTION
from app.modules.wealth.models import InvestmentOperation, OperationType
from app.platform.links import Link

CENT = Decimal("0.01")
_CASH_MOVEMENTS = (OperationType.DEPOSIT, OperationType.WITHDRAWAL)


@dataclass(frozen=True)
class Flow:
    account_id: int
    date: date
    amount: Decimal  # paid in (+) or taken out (−)
    source: str  # "transfer" | "operation"
    source_id: int  # the transaction's or the operation's id


@dataclass(frozen=True)
class Contributions:
    """One account's contributions."""

    flows: list[Flow]
    ledger_start: date | None  # its first operation, when it has a broker history

    @property
    def total(self) -> Decimal:
        """Net: paid in less taken out."""
        return sum((flow.amount for flow in self.flows), Decimal(0)).quantize(CENT)

    @property
    def deposited(self) -> Decimal:
        """Gross: only what was paid in, as the PEA ceiling counts it."""
        return sum((flow.amount for flow in self.flows if flow.amount > 0), Decimal(0)).quantize(CENT)


def ledger_starts(db: Session, user_id: int, account_ids: list[int] | None = None) -> dict[int, date]:
    """Each account's first operation, for the accounts that have a broker history."""
    query = db.query(InvestmentOperation.account_id, func.min(InvestmentOperation.date)).filter(
        InvestmentOperation.user_id == user_id
    )
    if account_ids is not None:
        query = query.filter(InvestmentOperation.account_id.in_(account_ids))
    return dict(query.group_by(InvestmentOperation.account_id).all())


def contribution_flows(db: Session, user_id: int, account_ids: list[int] | None = None) -> dict[int, Contributions]:
    """Each account's contributions, flows oldest first; every account with any is a key. Without
    `account_ids`, every account of the user."""
    starts = ledger_starts(db, user_id, account_ids)
    flows: dict[int, list[Flow]] = defaultdict(list)

    transfers = (
        db.query(Link.target_id, Transaction.id, Transaction.date, Transaction.amount)
        .join(Transaction, Transaction.id == Link.source_id)
        .filter(Link.user_id == user_id, Link.kind == CONTRIBUTION, Link.source_type == "transaction",
                Link.target_type == "account")
    )
    if account_ids is not None:
        transfers = transfers.filter(Link.target_id.in_(account_ids))
    for account_id, transaction_id, day, amount in transfers:
        start = starts.get(account_id)
        if start is None or day < start:
            flows[account_id].append(Flow(account_id, day, -amount, "transfer", transaction_id))

    movements = db.query(InvestmentOperation).filter(
        InvestmentOperation.user_id == user_id, InvestmentOperation.type.in_(_CASH_MOVEMENTS)
    )
    if account_ids is not None:
        movements = movements.filter(InvestmentOperation.account_id.in_(account_ids))
    for operation in movements:
        flows[operation.account_id].append(
            Flow(operation.account_id, operation.date, operation.amount, "operation", operation.id)
        )

    return {
        account_id: Contributions(
            flows=sorted(account_flows, key=lambda flow: (flow.date, flow.source, flow.source_id)),
            ledger_start=starts.get(account_id),
        )
        for account_id, account_flows in flows.items()
    }


def contribution_flows_by_owner(db: Session, owners: dict[int, int]) -> dict[int, Contributions]:
    """contribution_flows over accounts that can belong to different people ({account_id: owner_id}),
    each read from its own owner's links and ledger: a household's shared accounts (#205)."""
    by_owner: dict[int, list[int]] = defaultdict(list)
    for account_id, owner_id in owners.items():
        by_owner[owner_id].append(account_id)
    result: dict[int, Contributions] = {}
    for owner_id, account_ids in by_owner.items():
        result.update(contribution_flows(db, owner_id, account_ids))
    return result


def contributions_of(db: Session, user_id: int, account_id: int) -> Contributions:
    """One account's contributions, empty when it has none."""
    found = contribution_flows(db, user_id, [account_id]).get(account_id)
    return found or Contributions(flows=[], ledger_start=ledger_starts(db, user_id, [account_id]).get(account_id))
