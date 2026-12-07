from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.ownership import get_owned_or_404, scoped
from app.core.users import User
from app.modules.cashflow.models import (
    Category,
    Payee,
    Rule,
    Transaction,
    TransactionSplit,
)
from app.modules.cashflow.schemas.category import (
    NO_ACTION,
    ApplyResult,
    CategoryCreate,
    CategoryRead,
    CategoryUpdate,
    RuleCreate,
    RuleMatches,
    RuleOrder,
    RulePreview,
    RulePreviewResult,
    RuleRead,
    RuleTest,
    RuleTestResult,
    RuleUpdate,
    has_action,
)
from app.modules.cashflow.services.allocations import (
    require_investment_account,
    require_liability,
)
from app.modules.cashflow.services.categories import (
    check_parent,
    ensure_default_categories,
    require_category,
)
from app.modules.cashflow.services.ledger import require_cash_account
from app.modules.cashflow.services.rules import (
    apply_rules,
    compile_pattern,
    first_match,
    match_counts,
    matchers,
    preview_rule,
)
from app.platform.links import remove_links_of_many

router = APIRouter(prefix="/cashflow", tags=["cashflow"])


# --- Categories --------------------------------------------------------------------------------


@router.get("/categories", response_model=list[CategoryRead])
def list_categories(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Every category, parents before their children. A new user gets the default set."""
    ensure_default_categories(db, user)
    db.commit()
    rows = scoped(db, Category, user).order_by(Category.position, Category.id).all()
    parents = [c for c in rows if c.parent_id is None]
    children = [c for c in rows if c.parent_id is not None]
    return [item for parent in parents for item in (parent, *[c for c in children if c.parent_id == parent.id])]


def _next_position(db: Session, user: User, parent_id: int | None) -> int:
    current = (
        scoped(db, Category, user).filter(Category.parent_id.is_(None) if parent_id is None else Category.parent_id == parent_id)
        .with_entities(func.max(Category.position))
        .scalar()
    )
    return 0 if current is None else current + 1


@router.post("/categories", response_model=CategoryRead, status_code=201)
def create_category(payload: CategoryCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_parent(db, user, payload.parent_id)
    category = Category(
        user_id=user.id,
        name=payload.name.strip(),
        parent_id=payload.parent_id,
        position=_next_position(db, user, payload.parent_id),
    )
    db.add(category)
    db.commit()
    db.refresh(category)
    return category


@router.patch("/categories/{category_id}", response_model=CategoryRead)
def update_category(
    category_id: int, payload: CategoryUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    """Rename (a default category then shows this name instead of its translation), move under
    another top-level category (`parent_id`, or null for top level), or reorder."""
    category = require_category(db, user, category_id)
    fields = payload.model_dump(exclude_unset=True)
    if "parent_id" in fields:
        check_parent(db, user, fields["parent_id"], moving=category)
        category.parent_id = fields["parent_id"]
    if fields.get("name"):
        category.name = fields["name"].strip()
    if fields.get("position") is not None:
        category.position = fields["position"]
    db.commit()
    db.refresh(category)
    return category


@router.delete("/categories/{category_id}", status_code=204)
def delete_category(category_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Deletes the category and its subcategories. Their transactions become uncategorized, and
    rules setting them and envelope mappings to them (links) are removed."""
    category = require_category(db, user, category_id)
    ids = [category.id] + [
        row_id for (row_id,) in db.query(Category.id).filter(Category.user_id == user.id, Category.parent_id == category.id)
    ]
    # Explicit, not left to the foreign keys: SQLite doesn't enforce their ON DELETE.
    db.query(Transaction).filter(Transaction.user_id == user.id, Transaction.category_id.in_(ids)).update(
        {Transaction.category_id: None, Transaction.category_source: None}, synchronize_session=False
    )
    db.query(TransactionSplit).filter(TransactionSplit.user_id == user.id, TransactionSplit.category_id.in_(ids)).update(
        {TransactionSplit.category_id: None}, synchronize_session=False
    )
    # A rule with other actions keeps them; one that only set this category goes.
    db.query(Rule).filter(
        Rule.user_id == user.id,
        Rule.category_id.in_(ids),
        Rule.payee_id.is_(None),
        Rule.contribution_account_id.is_(None),
        Rule.repayment_liability_id.is_(None),
    ).delete(
        synchronize_session=False
    )
    db.query(Rule).filter(Rule.user_id == user.id, Rule.category_id.in_(ids)).update(
        {Rule.category_id: None}, synchronize_session=False
    )
    remove_links_of_many(db, user.id, "category", ids)
    db.query(Category).filter(Category.user_id == user.id, Category.parent_id == category.id).delete(
        synchronize_session=False
    )
    db.delete(category)
    db.commit()


# --- Rules -------------------------------------------------------------------------------------


def _check_rule_targets(db: Session, user: User, fields: dict) -> None:
    if fields.get("category_id") is not None:
        require_category(db, user, fields["category_id"])
    if fields.get("payee_id") is not None:
        get_owned_or_404(db, Payee, fields["payee_id"], user, "Payee")
    if fields.get("account_id") is not None:
        require_cash_account(db, user, fields["account_id"])
    if fields.get("contribution_account_id") is not None:
        require_investment_account(db, user, fields["contribution_account_id"])
    if fields.get("repayment_liability_id") is not None:
        require_liability(db, user, fields["repayment_liability_id"])


@router.get("/rules", response_model=list[RuleRead])
def list_rules(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Rules in the order they're tried."""
    return scoped(db, Rule, user).order_by(Rule.position, Rule.id).all()


@router.get("/rules/matches", response_model=list[RuleMatches])
def list_rule_matches(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """How many transactions each rule is the first match for, in the rules' order."""
    counts = match_counts(db, user.id)
    rules = scoped(db, Rule, user).order_by(Rule.position, Rule.id).with_entities(Rule.id)
    return [RuleMatches(rule_id=rule_id, matched=counts.get(rule_id, 0)) for (rule_id,) in rules]


@router.post("/rules", response_model=RuleRead, status_code=201)
def create_rule(payload: RuleCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """A new rule, tried after the existing ones."""
    _check_rule_targets(db, user, payload.model_dump())
    compile_pattern(payload.label_operator, payload.label_value)
    last = scoped(db, Rule, user).with_entities(func.max(Rule.position)).scalar()
    rule = Rule(user_id=user.id, position=0 if last is None else last + 1, **payload.model_dump())
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


@router.patch("/rules/{rule_id}", response_model=RuleRead)
def update_rule(rule_id: int, payload: RuleUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rule = get_owned_or_404(db, Rule, rule_id, user, "Rule")
    fields = payload.model_dump(exclude_unset=True)
    _check_rule_targets(db, user, fields)
    for field, value in fields.items():
        setattr(rule, field, value)
    compile_pattern(rule.label_operator, rule.label_value)
    if rule.amount_min is not None and rule.amount_max is not None and rule.amount_min > rule.amount_max:
        raise HTTPException(status_code=422, detail="The minimum amount is above the maximum.")
    if not has_action(rule):
        raise HTTPException(status_code=422, detail=NO_ACTION)
    db.commit()
    db.refresh(rule)
    return rule


@router.delete("/rules/{rule_id}", status_code=204)
def delete_rule(rule_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Transactions it categorized keep their category until rules are applied again."""
    db.delete(get_owned_or_404(db, Rule, rule_id, user, "Rule"))
    db.commit()


@router.put("/rules/order", response_model=list[RuleRead])
def reorder_rules(payload: RuleOrder, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rules = {rule.id: rule for rule in scoped(db, Rule, user)}
    if sorted(payload.rule_ids) != sorted(rules):
        raise HTTPException(status_code=422, detail="Send every rule exactly once, in the new order.")
    for position, rule_id in enumerate(payload.rule_ids):
        rules[rule_id].position = position
    db.commit()
    return [rules[rule_id] for rule_id in payload.rule_ids]


@router.post("/rules/test", response_model=RuleTestResult)
def test_rules(payload: RuleTest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Which rule (and so which category), and which payee, a bank label would get, without
    saving anything."""
    active = matchers(db, user.id)
    rule = first_match(active, payload.label, payload.amount, payload.account_id)
    payee_rule = first_match(active, payload.label, payload.amount, payload.account_id, "payee_id")
    return RuleTestResult(
        rule_id=rule.id if rule else None,
        category_id=rule.category_id if rule else None,
        payee_id=payee_rule.payee_id if payee_rule else None,
    )


@router.post("/rules/preview", response_model=RulePreviewResult)
def preview_new_rule(payload: RulePreview, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """How many past transactions a rule would sort if it were created now (added last) and the
    rules applied: the count "Make it a rule?" shows. Nothing is saved."""
    fields = payload.model_dump(exclude={"exclude_transaction_id"})
    _check_rule_targets(db, user, fields)
    compile_pattern(payload.label_operator, payload.label_value)
    # Never added to the session: only matched against, then dropped.
    candidate = Rule(user_id=user.id, position=0, **fields)
    return RulePreviewResult(
        changed=preview_rule(db, user.id, candidate, payload.exclude_transaction_id)
    )


@router.post("/rules/apply", response_model=ApplyResult)
def apply_all_rules(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Apply the rules to every existing transaction. Categories set by hand are never changed."""
    changed = apply_rules(db, user.id)
    db.commit()
    return ApplyResult(changed=changed)

