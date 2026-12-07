"""Rules set a category on transactions whose label (and optionally amount and account) match.

Rules are tried in order and the first match wins. A category chosen by hand is never touched; a
category a rule set is re-evaluated whenever rules are applied again, so editing or deleting a
rule can change or clear it.
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.modules.cashflow.models import CategorySource, LabelOperator, Rule, Transaction
from app.modules.cashflow.services.allocations import (
    CONTRIBUTION,
    REPAYMENT,
    resync_liability,
)
from app.modules.cashflow.services.labels import normalize_label
from app.modules.cashflow.services.transfers import TRANSFER, paired_ids
from app.platform.events import TRANSACTION_CATEGORIZED, publish
from app.platform.links import Link, LinkOrigin, add_link

MAX_PATTERN_LENGTH = 200


def compile_pattern(operator: LabelOperator, value: str) -> re.Pattern | None:
    """The compiled regex for a regex rule; raises a 422 for an invalid one."""
    if operator != LabelOperator.REGEX:
        return None
    try:
        return re.compile(value, re.IGNORECASE)
    except re.error as exc:
        raise HTTPException(status_code=422, detail=f"Invalid regular expression: {exc}") from None


@dataclass(frozen=True)
class Matcher:
    rule: Rule
    pattern: re.Pattern | None
    needle: str

    @classmethod
    def of(cls, rule: Rule) -> "Matcher":
        try:
            pattern = compile_pattern(rule.label_operator, rule.label_value)
        except HTTPException:
            pattern = re.compile(r"(?!x)x")  # an invalid stored regex never matches
        return cls(rule=rule, pattern=pattern, needle=normalize_label(rule.label_value))

    def matches(self, label: str, amount: Decimal | None, account_id: int | None) -> bool:
        rule = self.rule
        if rule.account_id is not None and account_id != rule.account_id:
            return False
        if amount is not None:
            if rule.amount_min is not None and amount < rule.amount_min:
                return False
            if rule.amount_max is not None and amount > rule.amount_max:
                return False
        elif rule.amount_min is not None or rule.amount_max is not None:
            return False
        if self.pattern is not None:
            return self.pattern.search(label) is not None
        text = normalize_label(label)
        if rule.label_operator == LabelOperator.STARTS_WITH:
            return text.startswith(self.needle)
        return self.needle in text


def matchers(db: Session, user_id: int) -> list[Matcher]:
    rules = (
        db.query(Rule)
        .filter(Rule.user_id == user_id, Rule.enabled.is_(True))
        .order_by(Rule.position, Rule.id)
        .all()
    )
    return [Matcher.of(rule) for rule in rules]


def first_match(
    matchers_: list[Matcher],
    label: str,
    amount: Decimal | None,
    account_id: int | None,
    sets: str = "category_id",
) -> Rule | None:
    """The first matching rule that sets `sets` ("category_id" or "payee_id")."""
    return next(
        (m.rule for m in matchers_ if getattr(m.rule, sets) is not None and m.matches(label, amount, account_id)),
        None,
    )


def preview_rule(db: Session, user_id: int, candidate: Rule, exclude_transaction_id: int | None = None) -> int:
    """How many transactions would change category if `candidate` were added after every other
    rule and the rules applied: a dry run of apply_rules for what this rule alone decides. Nothing
    is saved."""
    active = matchers(db, user_id)
    added = Matcher.of(candidate)
    if candidate.category_id is None or not candidate.enabled:
        return 0
    query = db.query(Transaction).filter(
        Transaction.user_id == user_id,
        Transaction.category_source.is_distinct_from(CategorySource.MANUAL),
    )
    if exclude_transaction_id is not None:
        query = query.filter(Transaction.id != exclude_transaction_id)
    changed = 0
    for transaction in query:
        args = (transaction.label_clean, transaction.amount, transaction.account_id)
        # Rules already in place win: the new one only decides where none of them matches.
        if first_match(active, *args) is not None or not added.matches(*args):
            continue
        if (transaction.category_id, transaction.category_source) != (candidate.category_id, CategorySource.RULE):
            changed += 1
    return changed


def match_counts(db: Session, user_id: int) -> dict[int, int]:
    """How many transactions each rule wins: it's the first match for something it sets there,
    as apply_rules decides it (a category set by hand isn't a rule's; contributions and
    repayments are debits outside transfers). Every rule is listed, disabled ones at 0."""
    counts = {rule_id: 0 for (rule_id,) in db.query(Rule.id).filter(Rule.user_id == user_id)}
    active = matchers(db, user_id)
    if not active:
        return counts
    rows = db.query(Transaction).filter(Transaction.user_id == user_id).all()
    transfers = paired_ids(db, user_id, [t.id for t in rows])
    for transaction in rows:
        fields = ["payee_id"]
        if transaction.category_source != CategorySource.MANUAL:
            fields.append("category_id")
        if transaction.amount < 0 and transaction.id not in transfers:
            fields += ["contribution_account_id", "repayment_liability_id"]
        args = (active, transaction.label_clean, transaction.amount, transaction.account_id)
        for rule_id in {rule.id for field in fields if (rule := first_match(*args, field)) is not None}:
            counts[rule_id] += 1
    return counts


def apply_rules(db: Session, user_id: int, transaction_ids: list[int] | None = None) -> int:
    """Apply the user's rules to their transactions (or only `transaction_ids`). Categories set
    by hand are skipped; a rule's payee replaces the one guessed from the label. Returns how many
    transactions changed category."""
    query = db.query(Transaction).filter(Transaction.user_id == user_id)
    if transaction_ids is not None:
        if not transaction_ids:
            return 0
        query = query.filter(Transaction.id.in_(transaction_ids))
    active = matchers(db, user_id)
    changed = 0
    rows = query.all()
    already = {
        (link.kind, link.source_id)
        for link in db.query(Link).filter(
            Link.user_id == user_id,
            Link.kind.in_([CONTRIBUTION, REPAYMENT, TRANSFER]),
            Link.source_type == "transaction",
            Link.source_id.in_([t.id for t in rows] or [0]),
        )
    }
    transfers = paired_ids(db, user_id, [t.id for t in rows])
    loans_touched: set[int] = set()
    for transaction in rows:
        payee_rule = first_match(active, transaction.label_clean, transaction.amount, transaction.account_id, "payee_id")
        if payee_rule is not None:
            transaction.payee_id = payee_rule.payee_id
        # A debit a rule recognises as a contribution or a repayment, unless it's already linked
        # (by hand or as a transfer): those choices are never overridden.
        if transaction.amount < 0 and transaction.id not in transfers:
            args = (active, transaction.label_clean, transaction.amount, transaction.account_id)
            rule = first_match(*args, "contribution_account_id")
            if rule is not None and (CONTRIBUTION, transaction.id) not in already:
                add_link(
                    db, user_id, ("transaction", transaction.id), ("account", rule.contribution_account_id),
                    CONTRIBUTION, LinkOrigin.RULE,
                )
            rule = first_match(*args, "repayment_liability_id")
            if rule is not None and (REPAYMENT, transaction.id) not in already:
                add_link(
                    db, user_id, ("transaction", transaction.id), ("liability", rule.repayment_liability_id),
                    REPAYMENT, LinkOrigin.RULE,
                )
                loans_touched.add(rule.repayment_liability_id)
        if transaction.category_source == CategorySource.MANUAL:
            continue
        rule = first_match(active, transaction.label_clean, transaction.amount, transaction.account_id)
        category_id = rule.category_id if rule else None
        source = CategorySource.RULE if rule else None
        if (transaction.category_id, transaction.category_source) == (category_id, source):
            continue
        transaction.category_id, transaction.category_source = category_id, source
        changed += 1
        db.flush()
        publish(db, TRANSACTION_CATEGORIZED, user_id=user_id, transaction_id=transaction.id)
    db.flush()
    for liability_id in loans_touched:
        resync_liability(db, user_id, liability_id)
    return changed
