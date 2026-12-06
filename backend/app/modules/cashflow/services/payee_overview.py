"""What the Payees screen shows about each payee, and the duplicate suggestions above its list.

For each payee: its transactions' count, net total and last date (transfers between your own
accounts left out), its main category, its last six months' total, the bank labels it was built
from, and its rule: the rule that gives its transactions their category, whose category is the
payee's "default category".

A duplicate suggestion is two payees whose names are the same words once little words and
accents are set aside, one name's words all found in the other's ("SUPERMARCHE DU COIN" and
"SUPERMARCHE COIN PARIS"). The one with fewer transactions is proposed to merge into the other;
nothing merges until the user confirms, and a pair kept separate is never suggested again.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.modules.cashflow.models import KeptSeparatePayees, Payee, Rule, Transaction
from app.modules.cashflow.services.payee_names import label_pattern, name_words
from app.modules.cashflow.services.rules import first_match, matchers
from app.modules.cashflow.services.stats import add_months, month_start
from app.modules.cashflow.services.transfers import not_spending_ids_select

CENT = Decimal("0.01")
MAX_LABELS = 5
SIX_MONTHS = 6


@dataclass
class PayeeOverview:
    count: int = 0
    total: Decimal = Decimal(0)
    last_date: date | None = None
    six_month_total: Decimal = Decimal(0)
    categories: Counter = field(default_factory=Counter)
    labels: Counter = field(default_factory=Counter)  # as shown: label_pattern
    raw_labels: set[str] = field(default_factory=set)  # as rules see them: label_clean
    rule: Rule | None = None

    @property
    def top_category_id(self) -> int | None:
        return self.categories.most_common(1)[0][0] if self.categories else None

    @property
    def shown_labels(self) -> list[str]:
        return [label for label, _ in self.labels.most_common(MAX_LABELS)]


def payee_overviews(db: Session, user_id: int, today: date) -> dict[int, PayeeOverview]:
    """Every payee's overview, by payee id (payees without transactions included)."""
    since = add_months(month_start(today), -(SIX_MONTHS - 1))
    overviews: dict[int, PayeeOverview] = defaultdict(PayeeOverview)
    for (payee_id,) in db.query(Payee.id).filter(Payee.user_id == user_id):
        overviews[payee_id] = PayeeOverview()
    rows = db.query(
        Transaction.payee_id, Transaction.date, Transaction.amount, Transaction.category_id, Transaction.label_clean
    ).filter(
        Transaction.user_id == user_id,
        Transaction.payee_id.isnot(None),
        Transaction.id.notin_(not_spending_ids_select(user_id)),
    )
    for payee_id, day, amount, category_id, label in rows:
        overview = overviews[payee_id]
        overview.count += 1
        overview.total += amount
        overview.last_date = max(overview.last_date or day, day)
        if day >= since:
            overview.six_month_total += amount
        if category_id is not None:
            overview.categories[category_id] += 1
        overview.labels[label_pattern(label)] += 1
        overview.raw_labels.add(label)
    _find_rules(db, user_id, overviews)
    for overview in overviews.values():
        overview.total = overview.total.quantize(CENT)
        overview.six_month_total = overview.six_month_total.quantize(CENT)
    return overviews


def _find_rules(db: Session, user_id: int, overviews: dict[int, PayeeOverview]) -> None:
    """Each payee's rule: an enabled rule setting both this payee and a category, else the rule
    that decides the category of every one of its labels (none when its labels go different ways)."""
    active = matchers(db, user_id)
    by_payee: dict[int, Rule] = {}
    for matcher in active:
        rule = matcher.rule
        if rule.payee_id is not None and rule.category_id is not None:
            by_payee.setdefault(rule.payee_id, rule)
    for payee_id, overview in overviews.items():
        if payee_id in by_payee:
            overview.rule = by_payee[payee_id]
            continue
        deciding = {first_match(active, label, None, None) for label in overview.raw_labels}
        if len(deciding) == 1:
            overview.rule = deciding.pop()


@dataclass(frozen=True)
class Duplicate:
    source: Payee  # proposed to merge into target
    target: Payee
    source_count: int


def find_duplicates(db: Session, user_id: int, overviews: dict[int, PayeeOverview]) -> list[Duplicate]:
    """Pairs of payees that look like the same one, the most used targets first."""
    payees = db.query(Payee).filter(Payee.user_id == user_id).all()
    kept = {
        (a, b)
        for a, b in db.query(KeptSeparatePayees.payee_id, KeptSeparatePayees.other_payee_id).filter(
            KeptSeparatePayees.user_id == user_id
        )
    }
    words = {payee.id: name_words(payee.key) for payee in payees}
    count = {payee.id: overviews[payee.id].count if payee.id in overviews else 0 for payee in payees}
    found: list[Duplicate] = []
    for index, first in enumerate(payees):
        for second in payees[index + 1 :]:
            a, b = words[first.id], words[second.id]
            if not (a <= b or b <= a) or not _enough(min(a, b, key=len)):
                continue
            if (min(first.id, second.id), max(first.id, second.id)) in kept:
                continue
            source, target = (first, second) if (count[first.id], -first.id) < (count[second.id], -second.id) else (second, first)
            found.append(Duplicate(source, target, count[source.id]))
    return sorted(found, key=lambda d: (-count[d.target.id], d.source.id))


def _enough(words: frozenset[str]) -> bool:
    """Whether the shorter name says enough to suggest a merge: at least one word of three
    letters or more ("LA" or "SA" alone would match far too much)."""
    return any(len(word) >= 3 for word in words)


def keep_separate(db: Session, user_id: int, payee_id: int, other_payee_id: int) -> None:
    """Never suggest this pair again."""
    a, b = sorted((payee_id, other_payee_id))
    exists = db.query(KeptSeparatePayees).filter(
        KeptSeparatePayees.user_id == user_id, KeptSeparatePayees.payee_id == a, KeptSeparatePayees.other_payee_id == b
    ).first()
    if exists is None:
        db.add(KeptSeparatePayees(user_id=user_id, payee_id=a, other_payee_id=b))
        db.flush()


def forget_pairs_of(db: Session, user_id: int, payee_id: int) -> None:
    """A payee merged away or deleted takes its kept-separate pairs along (explicitly: SQLite
    doesn't enforce ON DELETE)."""
    db.query(KeptSeparatePayees).filter(
        KeptSeparatePayees.user_id == user_id,
        or_(KeptSeparatePayees.payee_id == payee_id, KeptSeparatePayees.other_payee_id == payee_id),
    ).delete(synchronize_session=False)
