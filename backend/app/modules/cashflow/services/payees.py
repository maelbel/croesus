"""Payees: assigning them from labels, renaming and merging."""

from sqlalchemy.orm import Session

from app.modules.cashflow.models import Payee, PayeeAlias, Recurring, Rule, Transaction
from app.modules.cashflow.services.payee_names import payee_key, payee_name
from app.modules.cashflow.services.payee_overview import forget_pairs_of
from app.modules.cashflow.services.recurring import delete_recurring_where


def find_or_create_payee(db: Session, user_id: int, name: str) -> Payee:
    """The payee for this name: through a merge alias, an existing payee, or a new one."""
    key = payee_key(name)
    alias = db.query(PayeeAlias).filter(PayeeAlias.user_id == user_id, PayeeAlias.key == key).first()
    if alias is not None:
        return db.get(Payee, alias.payee_id)
    payee = db.query(Payee).filter(Payee.user_id == user_id, Payee.key == key).first()
    if payee is None:
        payee = Payee(user_id=user_id, name=name, key=key)
        db.add(payee)
        db.flush()
    return payee


def assign_payees(db: Session, user_id: int, transaction_ids: list[int]) -> None:
    """Give each of these transactions without a payee the one its label names."""
    if not transaction_ids:
        return
    transactions = (
        db.query(Transaction)
        .filter(Transaction.user_id == user_id, Transaction.id.in_(transaction_ids), Transaction.payee_id.is_(None))
        .all()
    )
    for transaction in transactions:
        name = payee_name(transaction.label_clean)
        if name is not None:
            transaction.payee_id = find_or_create_payee(db, user_id, name).id
    db.flush()


def merge_payees(db: Session, user_id: int, source: Payee, target: Payee) -> None:
    """Fold `source` into `target`: its transactions, rules, recurring payments and aliases move over, and its own
    key becomes an alias so later imports of that label land on `target`."""
    db.query(Transaction).filter(Transaction.user_id == user_id, Transaction.payee_id == source.id).update(
        {Transaction.payee_id: target.id}, synchronize_session=False
    )
    db.query(Rule).filter(Rule.user_id == user_id, Rule.payee_id == source.id).update(
        {Rule.payee_id: target.id}, synchronize_session=False
    )
    db.query(PayeeAlias).filter(PayeeAlias.user_id == user_id, PayeeAlias.payee_id == source.id).update(
        {PayeeAlias.payee_id: target.id}, synchronize_session=False
    )
    db.query(Recurring).filter(Recurring.user_id == user_id, Recurring.payee_id == source.id).update(
        {Recurring.payee_id: target.id}, synchronize_session=False
    )
    db.add(PayeeAlias(user_id=user_id, key=source.key, payee_id=target.id))
    forget_pairs_of(db, user_id, source.id)
    db.delete(source)
    db.flush()


def delete_payee(db: Session, user_id: int, payee: Payee) -> None:
    """Its transactions keep no payee; aliases, rules setting it and its recurring payments go
    with it."""
    delete_recurring_where(db, user_id, Recurring.payee_id == payee.id)
    db.query(Transaction).filter(Transaction.user_id == user_id, Transaction.payee_id == payee.id).update(
        {Transaction.payee_id: None}, synchronize_session=False
    )
    db.query(PayeeAlias).filter(PayeeAlias.user_id == user_id, PayeeAlias.payee_id == payee.id).delete(
        synchronize_session=False
    )
    db.query(Rule).filter(
        Rule.user_id == user_id,
        Rule.payee_id == payee.id,
        Rule.category_id.is_(None),
        Rule.contribution_account_id.is_(None),
        Rule.repayment_liability_id.is_(None),
    ).delete(
        synchronize_session=False
    )
    db.query(Rule).filter(Rule.user_id == user_id, Rule.payee_id == payee.id).update(
        {Rule.payee_id: None}, synchronize_session=False
    )
    forget_pairs_of(db, user_id, payee.id)
    db.delete(payee)
    db.flush()
