"""Sample cash flow data for scripts/seed.py: six months of French-style transactions, then the
app's own services process them exactly as they would a real import (payees, rules, transfers,
contributions, repayments, derived balances). Reproducible: every random choice comes from a
fixed-seed generator.

What each Phase 5 screen gets:
- Cash flow: ~6 months of transactions on the checking account and the Livret A, one past import.
- Inbox: a few labels no rule matches (Amazon, SNCF, the Cofidis loan).
- Categories & rules: the default categories and ten rules.
- Payees: one per merchant, built from the labels.
- Transfers: a monthly checking → Livret A transfer, paired.
- Contributions: a monthly payment into the PEA.
- Loans: mortgage and car loan repaid monthly (derived balances); the personal loan's Cofidis
  debits are left for the loan page's suggestions.
- Envelopes: "Courses" and "Restaurants" filled by their categories.
"""

import random
from datetime import date, timedelta
from decimal import Decimal

from dateutil.relativedelta import relativedelta
from sqlalchemy.orm import Session

from app.core.users import User
from app.modules.budget.models.envelope import Envelope
from app.modules.budget.services.linked_envelopes import set_linked_categories
from app.modules.cashflow.models import (
    Category,
    Import,
    LabelOperator,
    Rule,
    Transaction,
)
from app.modules.cashflow.services.allocations import resync_liability
from app.modules.cashflow.services.categories import ensure_default_categories
from app.modules.cashflow.services.importer import dedup_keys
from app.modules.cashflow.services.ledger import sync_ledger_valuations
from app.modules.cashflow.services.ofx import ParsedTransaction
from app.modules.cashflow.services.payees import assign_payees
from app.modules.cashflow.services.rules import apply_rules
from app.modules.cashflow.services.transfers import pair_transfers
from app.modules.wealth.models import Account, Liability, Valuation
from app.modules.wealth.services.liability_balances import record_manual_balance

MONTHS = 6
CARD = "CARTE 4970XXXX1234"
FR_MONTHS = ["JANVIER", "FEVRIER", "MARS", "AVRIL", "MAI", "JUIN", "JUILLET", "AOUT", "SEPTEMBRE",
             "OCTOBRE", "NOVEMBRE", "DECEMBRE"]


def _ddmm(day: date) -> str:
    return day.strftime("%d/%m")


def _money(rng: random.Random, low: float, high: float) -> Decimal:
    return Decimal(str(round(rng.uniform(low, high), 2)))


def _monthly_rows(rng: random.Random, month: date, today: date) -> tuple[list, list]:
    """(checking rows, Livret A rows) for one month, as (date, amount, label)."""
    checking: list[tuple[date, Decimal, str]] = []
    savings: list[tuple[date, Decimal, str]] = []

    def on(day_of_month: int) -> date | None:
        day = month.replace(day=min(day_of_month, 28))
        return day if day <= today else None

    def add(rows, day_of_month, amount, label):
        day = on(day_of_month)
        if day is not None:
            rows.append((day, amount, label))

    add(checking, 1, Decimal("3250.00"), f"VIR SEPA SALAIRE ACME SAS {FR_MONTHS[month.month - 1]}")
    add(checking, 5, Decimal("-1180.00"), "PRLV SEPA CREDIT AGRICOLE PRET IMMO 0042871")
    add(checking, 8, -_money(rng, 72, 96), "PRLV SEPA EDF CLIENTS PARTICULIERS")
    add(checking, 10, Decimal("-19.99"), "PRLV SEPA FREE MOBILE")
    add(checking, 10, Decimal("-13.49"), "PRLV SEPA NETFLIX.COM")
    add(checking, 12, Decimal("-410.00"), "PRLV SEPA CETELEM PRET AUTO 0099314")
    add(checking, 14, Decimal("-220.00"), "PRLV SEPA COFIDIS")
    # The same 300 € leaves checking and lands on the Livret A the next day: a transfer to pair.
    add(checking, 15, Decimal("-300.00"), "VIR SEPA VERS LIVRET A")
    add(savings, 16, Decimal("300.00"), "VIR SEPA DEPUIS COMPTE COURANT")
    add(checking, 20, Decimal("-200.00"), "VIR SEPA VERS PEA BOURSORAMA")
    add(checking, 3, -Decimal(rng.choice(["50.00", "100.00"])), "RETRAIT DAB {d} BNP PARIBAS PARIS 11")

    for week_day in (2, 9, 16, 23):
        add(checking, week_day + rng.randint(0, 2), -_money(rng, 38, 125), f"CB CARREFOUR MARKET {{d}} {CARD}")
    for _ in range(rng.randint(6, 9)):
        add(checking, rng.randint(1, 28), -_money(rng, 1.2, 8.9), "CB BOULANGERIE PAUL {d}")
    for _ in range(rng.randint(1, 3)):
        add(checking, rng.randint(1, 28), -_money(rng, 22, 64), f"CB LE PETIT BISTROT {{d}} {CARD}")
    if rng.random() < 0.7:
        add(checking, rng.randint(1, 28), -_money(rng, 12, 85), "PAIEMENT CB AMAZON EU SARL {d}")
    if rng.random() < 0.4:
        add(checking, rng.randint(1, 28), -_money(rng, 35, 120), "CB SNCF INTERNET {d}")

    def fill(rows):
        return [(day, amount, label.replace("{d}", _ddmm(day))) for day, amount, label in rows]

    return fill(checking), fill(savings)


def _rules(db: Session, owner: User, categories: dict[str, int], pea: Account, mortgage: Liability, car_loan: Liability):
    specs = [
        (LabelOperator.STARTS_WITH, "VIR SEPA SALAIRE", {"category_id": categories["income.salary"]}),
        (LabelOperator.CONTAINS, "CARREFOUR", {"category_id": categories["food.groceries"]}),
        (LabelOperator.CONTAINS, "BOULANGERIE", {"category_id": categories["food.groceries"]}),
        (LabelOperator.CONTAINS, "BISTROT", {"category_id": categories["food.restaurants"]}),
        (LabelOperator.CONTAINS, "EDF", {"category_id": categories["housing.utilities"]}),
        (LabelOperator.CONTAINS, "FREE MOBILE", {"category_id": categories["bills.phone_internet"]}),
        (LabelOperator.CONTAINS, "NETFLIX", {"category_id": categories["leisure.subscriptions"]}),
        (LabelOperator.STARTS_WITH, "RETRAIT DAB", {"category_id": categories["other.cash_withdrawal"]}),
        (
            LabelOperator.CONTAINS,
            "PRET IMMO",
            {"category_id": categories["housing.rent"], "repayment_liability_id": mortgage.id},
        ),
        (
            LabelOperator.CONTAINS,
            "CETELEM PRET AUTO",
            {"category_id": categories["transport.car"], "repayment_liability_id": car_loan.id},
        ),
        (LabelOperator.REGEX, r"VERS PEA\b", {"contribution_account_id": pea.id}),
    ]
    for position, (operator, value, actions) in enumerate(specs):
        db.add(Rule(user_id=owner.id, position=position, label_operator=operator, label_value=value, **actions))
    db.flush()
    return len(specs)


def seed_cash_flow(
    db: Session,
    owner: User,
    accounts: dict[str, Account],
    liabilities: dict[str, Liability],
    envelope_color: str,
    today: date,
) -> dict[str, int]:
    rng = random.Random(107)
    checking, livret, pea = accounts["Compte courant"], accounts["Livret A"], accounts["PEA"]
    mortgage, car_loan = liabilities["Crédit immobilier"], liabilities["Prêt auto"]
    window_start = (today - relativedelta(months=MONTHS - 1)).replace(day=1)

    # Cash accounts follow their ledger from here on: keep the seeded values up to the day before
    # the window as the starting point, and let the transactions derive the rest.
    for account in (checking, livret):
        db.query(Valuation).filter(Valuation.account_id == account.id, Valuation.date >= window_start).delete(
            synchronize_session=False
        )
    # Loans: their seeded balance becomes a manual entry at the window's start; repayments then
    # bring it down month by month.
    for liability in liabilities.values():
        record_manual_balance(db, liability, liability.remaining_amount, window_start - timedelta(days=1))

    ensure_default_categories(db, owner)
    categories = {c.key: c.id for c in db.query(Category).filter(Category.user_id == owner.id, Category.key.isnot(None))}
    rule_count = _rules(db, owner, categories, pea, mortgage, car_loan)

    checking_rows, savings_rows = [], []
    month = window_start
    while month <= today:
        rows_c, rows_s = _monthly_rows(rng, month, today)
        checking_rows += rows_c
        savings_rows += rows_s
        month += relativedelta(months=1)

    # The first two months came in as one bank file (the Imports tab and undo have something to
    # show); the rest was "added by hand".
    imported_until = window_start + relativedelta(months=2)
    imported = sorted(r for r in checking_rows if r[0] < imported_until)
    parsed = [ParsedTransaction(fitid=None, date=d, amount=a, label=lbl) for d, a, lbl in imported]
    bank_import = Import(
        user_id=owner.id, account_id=checking.id, file_name="releve_compte_courant.ofx", format="ofx1",
        new_count=len(imported), duplicate_count=0, rejected_count=0,
    )
    db.add(bank_import)
    db.flush()
    keys = dict(zip(imported, dedup_keys(checking.id, parsed), strict=True))

    transactions = []
    for account, rows in ((checking, checking_rows), (livret, savings_rows)):
        for row in sorted(rows):
            day, amount, label = row
            transaction = Transaction(user_id=owner.id, account_id=account.id, date=day, amount=amount, label=label)
            if account is checking and row in keys:
                transaction.import_id, transaction.dedup_key = bank_import.id, keys[row]
            transactions.append(transaction)
    db.add_all(transactions)
    db.flush()
    ids = [t.id for t in transactions]

    # The same processing a real import gets.
    assign_payees(db, owner.id, ids)
    apply_rules(db, owner.id, ids)
    transfers = pair_transfers(db, owner.id, ids)
    for account in (checking, livret):
        sync_ledger_valuations(db, account.id)
    # The bank file's closing balance agrees with the ledger: the account page shows it as matched.
    closing = (
        db.query(Valuation)
        .filter(Valuation.account_id == checking.id, Valuation.date < imported_until)
        .order_by(Valuation.date.desc(), Valuation.id.desc())
        .first()
    )
    if closing is not None:
        bank_import.balance, bank_import.balance_date = closing.value, closing.date
    for liability in liabilities.values():
        resync_liability(db, owner.id, liability.id)

    # Two envelopes that fill themselves from their categories this month.
    for name, target, key, icon in (("Courses", "450.00", "food.groceries", "shopping-cart"),
                                    ("Restaurants", "120.00", "food.restaurants", "utensils")):
        envelope = Envelope(user_id=owner.id, name=name, target_amount=Decimal(target), color=envelope_color, icon=icon)
        db.add(envelope)
        db.flush()
        set_linked_categories(db, owner, envelope, [categories[key]])

    return {"transactions": len(transactions), "rules": rule_count, "transfers": transfers, "linked envelopes": 2}
