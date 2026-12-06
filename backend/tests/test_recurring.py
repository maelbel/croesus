"""Recurring payments (detected, confirmed, followed), upcoming bills with the projected balance,
and "left to spend"."""

from datetime import date
from decimal import Decimal

import pytest

import app.modules.budget.routes.left_to_spend as left_to_spend_routes
import app.modules.cashflow.routes.recurring as recurring_routes
import app.modules.cashflow.services.recurring as recurring_service
from app.modules.cashflow.models import (
    Payee,
    RecurringInterval,
    RecurringKind,
    RecurringStatus,
    Transaction,
)
from app.modules.cashflow.services.recurring import detect_recurring, recurring_views
from app.modules.cashflow.services.schedule import Schedule
from app.modules.wealth.models import Account, AccountType

MONTHLY, WEEKLY, YEARLY = RecurringInterval.MONTHLY, RecurringInterval.WEEKLY, RecurringInterval.YEARLY


class TestSchedule:
    def test_the_31st_falls_on_the_last_day_of_shorter_months(self):
        schedule = Schedule(MONTHLY, 31)
        assert schedule.between(date(2027, 1, 1), date(2027, 4, 30)) == [
            date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31), date(2027, 4, 30),
        ]
        assert schedule.between(date(2028, 2, 1), date(2028, 2, 29)) == [date(2028, 2, 29)]

    def test_a_yearly_29_february_is_paid_on_the_28th_in_other_years(self):
        schedule = Schedule(YEARLY, 29, 2)
        assert schedule.between(date(2027, 1, 1), date(2028, 12, 31)) == [date(2027, 2, 28), date(2028, 2, 29)]

    def test_weekly_dates_follow_the_weekday(self):
        assert Schedule(WEEKLY, 4).between(date(2026, 11, 2), date(2026, 11, 20)) == [  # Fridays
            date(2026, 11, 6), date(2026, 11, 13), date(2026, 11, 20),
        ]

    @pytest.mark.parametrize(
        ("anchor", "paid_on", "next_due"),
        [
            (1, date(2027, 1, 30), date(2027, 3, 1)),  # paid two days early: that was February's
            (1, date(2027, 2, 3), date(2027, 3, 1)),  # paid late: that was February's
            (31, date(2027, 3, 2), date(2027, 3, 31)),  # 28 February's, paid after a weekend
            (31, date(2027, 2, 28), date(2027, 3, 31)),
            (30, date(2027, 1, 30), date(2027, 2, 28)),
        ],
    )
    def test_next_due_date_stays_on_schedule(self, anchor, paid_on, next_due):
        assert Schedule(MONTHLY, anchor).next_due_after(paid_on) == next_due


# --- Detection, on fixed dates --------------------------------------------------------------


class Ledger:
    """Rows written straight to the database, for detection on a chosen day."""

    def __init__(self, db):
        self.db = db
        self.account = self.add_account("Compte courant")
        self.payees: dict[str, Payee] = {}

    def add_account(self, name: str) -> Account:
        account = Account(user_id=1, name=name, type=AccountType.CHECKING)
        self.db.add(account)
        self.db.flush()
        return account

    def pay(self, payee: str, amount: str, *days: date, account: Account | None = None) -> list[Transaction]:
        if payee not in self.payees:
            self.payees[payee] = Payee(user_id=1, name=payee, key=payee.upper())
            self.db.add(self.payees[payee])
            self.db.flush()
        rows = [
            Transaction(
                user_id=1, account_id=(account or self.account).id, date=day, amount=Decimal(amount),
                label=f"PRLV {payee}", payee_id=self.payees[payee].id,
            )
            for day in days
        ]
        self.db.add_all(rows)
        self.db.flush()
        return rows

    def detect(self, on: date):
        return recurring_views(self.db, 1, detect_recurring(self.db, 1, on))


@pytest.fixture
def ledger(db_session):
    return Ledger(db_session)


class TestDetection:
    def test_a_monthly_bill_is_suggested_not_confirmed(self, ledger):
        ledger.pay("Loyer", "-780.00", date(2026, 8, 5), date(2026, 9, 5), date(2026, 10, 5))

        [view] = ledger.detect(on=date(2026, 11, 1))
        recurring = view.recurring
        assert recurring.status == RecurringStatus.SUGGESTED
        assert (recurring.kind, recurring.interval, recurring.anchor_day) == (RecurringKind.EXPENSE, MONTHLY, 5)
        assert recurring.amount == Decimal("780.00")
        assert view.next_date == date(2026, 11, 5)
        assert view.yearly_amount == Decimal("9360.00")
        assert len(view.payments) == 3

    def test_income_is_detected_as_income(self, ledger):
        ledger.pay("Salaire", "2450.00", date(2026, 8, 28), date(2026, 9, 28), date(2026, 10, 28))
        [view] = ledger.detect(on=date(2026, 11, 1))
        assert view.recurring.kind == RecurringKind.INCOME

    def test_the_31st_of_the_month(self, ledger):
        ledger.pay("Assurance", "-24.60", date(2026, 8, 31), date(2026, 9, 30), date(2026, 10, 31))
        [view] = ledger.detect(on=date(2026, 11, 3))
        assert view.recurring.anchor_day == 31
        assert view.next_date == date(2026, 11, 30)

    def test_february(self, ledger):
        ledger.pay("Assurance", "-24.60", date(2026, 12, 31), date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31))
        [view] = ledger.detect(on=date(2027, 4, 2))
        assert view.recurring.anchor_day == 31
        assert view.next_date == date(2027, 4, 30)
        assert len(view.payments) == 4

    def test_a_drifting_amount_stays_one_series_with_its_price_change(self, ledger):
        ledger.pay("Streamflix", "-9.99", date(2026, 6, 12), date(2026, 7, 12))
        ledger.pay("Streamflix", "-10.99", date(2026, 8, 12), date(2026, 9, 12))
        ledger.pay("Streamflix", "-11.49", date(2026, 10, 12))

        [view] = ledger.detect(on=date(2026, 11, 1))
        assert view.recurring.amount == Decimal("11.49")
        assert len(view.payments) == 5
        change = view.last_price_change
        assert (change.date, change.previous_amount, change.amount, change.went_up) == (
            date(2026, 10, 12), Decimal("10.99"), Decimal("11.49"), True,
        )

    def test_a_very_different_amount_from_the_same_payee_is_another_series(self, ledger):
        ledger.pay("Free", "-19.99", date(2026, 8, 3), date(2026, 9, 3), date(2026, 10, 3))
        ledger.pay("Free", "-39.99", date(2026, 8, 10), date(2026, 9, 10), date(2026, 10, 10))
        views = ledger.detect(on=date(2026, 11, 1))
        assert sorted(v.recurring.amount for v in views) == [Decimal("19.99"), Decimal("39.99")]

    def test_weekly_and_yearly(self, ledger):
        ledger.pay("Panier bio", "-25.00", date(2026, 10, 9), date(2026, 10, 16), date(2026, 10, 23), date(2026, 10, 30))
        ledger.pay("Assurance auto", "-480.00", date(2025, 3, 15), date(2026, 3, 16))
        views = {v.payee_name: v for v in ledger.detect(on=date(2026, 11, 2))}

        weekly = views["Panier bio"]
        assert weekly.recurring.interval == WEEKLY
        assert weekly.next_date == date(2026, 11, 6)
        yearly = views["Assurance auto"]
        assert (yearly.recurring.interval, yearly.recurring.anchor_month) == (YEARLY, 3)
        assert yearly.next_date == date(2027, 3, 16)
        assert yearly.monthly_amount == Decimal("40.00")

    @pytest.mark.parametrize(
        "days",
        [
            # irregular
            [date(2026, 7, 2), date(2026, 7, 20), date(2026, 8, 30), date(2026, 9, 6), date(2026, 10, 21)],
            # only twice
            [date(2026, 9, 5), date(2026, 10, 5)],
            # stopped months ago
            [date(2026, 3, 5), date(2026, 4, 5), date(2026, 5, 5)],
        ],
    )
    def test_no_suggestion_without_a_regular_ongoing_series(self, ledger, days):
        ledger.pay("Boulangerie", "-12.00", *days)
        assert ledger.detect(on=date(2026, 11, 1)) == []

    def test_running_again_suggests_nothing_new(self, ledger):
        ledger.pay("Loyer", "-780.00", date(2026, 8, 5), date(2026, 9, 5), date(2026, 10, 5))
        assert len(ledger.detect(on=date(2026, 11, 1))) == 1
        assert ledger.detect(on=date(2026, 11, 1)) == []


# --- Through the API, on a fixed today ------------------------------------------------------

TODAY = date(2026, 11, 4)  # 30-day month, payday on the 28th: 24 days to go


@pytest.fixture
def user(api, monkeypatch):
    for module in (recurring_service, recurring_routes, left_to_spend_routes):
        monkeypatch.setattr(module, "today", lambda: TODAY)
    return api.act_as(api.create_user("alice"))


def _account(client, name="Compte courant", type_="checking") -> int:
    return client.post("/accounts", json={"name": name, "type": type_}).json()["id"]


def _tx(client, account: int, amount: str, label: str, day: date, **extra) -> dict:
    response = client.post(
        "/cashflow/transactions",
        json={"account_id": account, "date": day.isoformat(), "amount": amount, "label": label, **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _monthly(client, account: int, amount: str, label: str, day: int) -> None:
    for month in (8, 9, 10):
        _tx(client, account, amount, label, date(2026, month, day))


def _detect_and_confirm(client) -> dict[str, dict]:
    suggestions = client.post("/cashflow/recurring/detect").json()
    for item in suggestions:
        assert client.post(f"/cashflow/recurring/{item['id']}/confirm").status_code == 200
    return {item["payee_name"]: item for item in client.get("/cashflow/recurring").json()}


@pytest.fixture
def household(user):
    """A checking account with rent, a subscription, a phone bill and a salary, all confirmed,
    and 1,500.00 on 1 November."""
    checking = _account(user)
    savings = _account(user, "Livret A", "regulated_savings")
    _monthly(user, checking, "-780.00", "PRLV SEPA LOYER", 5)
    _monthly(user, checking, "-14.99", "PRLV SEPA STREAMFLIX", 12)
    _monthly(user, checking, "-19.99", "PRLV SEPA FORFAIT MOBILE", 2)
    _monthly(user, checking, "2450.00", "VIR SEPA SALAIRE", 28)
    items = _detect_and_confirm(user)
    assert user.post("/valuations", json={"account_id": checking, "date": "2026-11-01", "value": "1500.00"}).status_code == 201
    return user, checking, savings, items


class TestConfirmAndDismiss:
    def test_each_payment_says_which_recurring_payment_it_belongs_to(self, household):
        client, checking, _, items = household
        rent = items["LOYER"]
        listed = client.get("/cashflow/transactions", params={"account_id": checking}).json()
        assert {t["label"]: t["recurring_of"] for t in listed if t["date"] == "2026-10-05"} == {"PRLV SEPA LOYER": rent["id"]}
        assert all(t["recurring_of"] is not None for t in listed)

    def test_suggestions_wait_for_the_user(self, user):
        account = _account(user)
        _monthly(user, account, "-10.99", "PRLV MUSIQUE PLUS", 2)
        [suggestion] = user.post("/cashflow/recurring/detect").json()
        assert suggestion["status"] == "suggested"
        assert suggestion["next_date"] == "2026-11-02"
        assert user.get("/cashflow/recurring/subscriptions").json()["items"] == []
        assert user.get("/cashflow/upcoming", params={"account_id": account}).json()["payments"] == []

        confirmed = user.post(f"/cashflow/recurring/{suggestion['id']}/confirm").json()
        assert confirmed["status"] == "confirmed"
        assert [s["payee_name"] for s in user.get("/cashflow/recurring/subscriptions").json()["items"]] == ["MUSIQUE PLUS"]

    def test_a_dismissed_suggestion_never_comes_back(self, user):
        account = _account(user)
        _monthly(user, account, "-10.99", "PRLV MUSIQUE PLUS", 2)
        [suggestion] = user.post("/cashflow/recurring/detect").json()
        user.post(f"/cashflow/recurring/{suggestion['id']}/dismiss")

        assert user.post("/cashflow/recurring/detect").json() == []
        assert user.get("/cashflow/recurring").json() == []
        assert len(user.get("/cashflow/recurring", params={"status": "dismissed"}).json()) == 1

    def test_editing_the_schedule(self, user):
        account = _account(user)
        _monthly(user, account, "-10.99", "PRLV MUSIQUE PLUS", 2)
        [item] = user.post("/cashflow/recurring/detect").json()

        moved = user.patch(f"/cashflow/recurring/{item['id']}", json={"anchor_day": 15, "amount": "12.00"}).json()
        assert (moved["next_date"], moved["amount"]) == ("2026-11-15", "12.00")
        assert user.patch(f"/cashflow/recurring/{item['id']}", json={"interval": "yearly"}).status_code == 422
        assert user.patch(f"/cashflow/recurring/{item['id']}", json={"interval": "weekly", "anchor_day": 9}).status_code == 422
        yearly = user.patch(f"/cashflow/recurring/{item['id']}", json={"interval": "yearly", "anchor_month": 12}).json()
        assert yearly["next_date"] == "2026-12-15"

    def test_another_owners_recurring_payments_are_out_of_reach(self, api, household):
        _, _, _, items = household
        api.act_as(api.create_user("bob"))
        bob = api.http
        rent = items["LOYER"]["id"]
        assert bob.get("/cashflow/recurring").json() == []
        assert bob.post(f"/cashflow/recurring/{rent}/dismiss").status_code == 404
        assert bob.patch(f"/cashflow/recurring/{rent}", json={"amount": "1"}).status_code == 404
        assert bob.delete(f"/cashflow/recurring/{rent}").status_code == 404
        assert bob.get("/cashflow/recurring/subscriptions").json()["items"] == []


class TestFollowingPayments:
    def test_a_new_payment_moves_the_next_date_and_flags_a_price_rise(self, household):
        client, checking, _, items = household
        assert items["STREAMFLIX"]["next_date"] == "2026-11-12"

        _tx(client, checking, "-16.99", "PRLV SEPA STREAMFLIX", date(2026, 11, 13))

        [streamflix] = [s for s in client.get("/cashflow/recurring/subscriptions").json()["items"] if s["payee_name"] == "STREAMFLIX"]
        assert streamflix["next_date"] == "2026-12-12"
        assert streamflix["amount"] == "16.99"
        assert streamflix["last_price_change"] == {
            "date": "2026-11-13", "previous_amount": "14.99", "amount": "16.99", "went_up": True,
        }

    def test_an_off_schedule_payment_to_the_same_payee_is_not_the_bill(self, household):
        client, checking, _, _ = household
        _tx(client, checking, "-14.99", "PRLV SEPA STREAMFLIX", date(2026, 11, 25))
        [streamflix] = [s for s in client.get("/cashflow/recurring").json() if s["payee_name"] == "STREAMFLIX"]
        assert streamflix["next_date"] == "2026-11-12"

    def test_deleting_the_payment_brings_the_due_date_back(self, household):
        client, checking, _, _ = household
        payment = _tx(client, checking, "-19.99", "PRLV SEPA FORFAIT MOBILE", date(2026, 11, 2))
        assert next(r for r in client.get("/cashflow/recurring").json() if r["payee_name"] == "FORFAIT MOBILE")["next_date"] == "2026-12-02"

        client.delete(f"/cashflow/transactions/{payment['id']}")
        assert next(r for r in client.get("/cashflow/recurring").json() if r["payee_name"] == "FORFAIT MOBILE")["next_date"] == "2026-11-02"

    def test_deleting_the_payee_or_the_account_removes_them(self, household):
        client, checking, _, items = household
        client.delete(f"/cashflow/payees/{items['LOYER']['payee_id']}")
        assert "LOYER" not in {r["payee_name"] for r in client.get("/cashflow/recurring").json()}

        client.delete(f"/accounts/{checking}")
        assert client.get("/cashflow/recurring").json() == []


def _november(client, checking: int, savings: int, food: int) -> None:
    """Four days into November: groceries and a refund, a restaurant, the phone bill, and 200
    moved to the Livret A."""
    _tx(client, checking, "-60.00", "CB SUPERMARCHE", date(2026, 11, 2), category_id=food)
    _tx(client, checking, "10.00", "REMB SUPERMARCHE", date(2026, 11, 3), category_id=food)
    _tx(client, checking, "-40.00", "CB RAMEN KODO", date(2026, 11, 3))
    _tx(client, checking, "-19.99", "PRLV SEPA FORFAIT MOBILE", date(2026, 11, 2))
    _tx(client, checking, "-200.00", "VIR VERS LIVRET A", date(2026, 11, 3))
    _tx(client, savings, "200.00", "VIR DEPUIS COMPTE COURANT", date(2026, 11, 3))


class TestUpcoming:
    def test_expected_payments_and_the_lowest_point_before_payday(self, household):
        client, checking, savings, _ = household
        food = next(c["id"] for c in client.get("/cashflow/categories").json() if c["key"] == "food")
        _november(client, checking, savings, food)

        result = client.get("/cashflow/upcoming", params={"account_id": checking}).json()

        assert [(p["date"], p["payee_name"], p["amount"]) for p in result["payments"]] == [
            ("2026-11-05", "LOYER", "-780.00"),
            ("2026-11-12", "STREAMFLIX", "-14.99"),
            ("2026-11-28", "SALAIRE", "2450.00"),
            ("2026-12-02", "FORFAIT MOBILE", "-19.99"),
        ]
        balance = Decimal("1500.00") - 60 + 10 - 40 - Decimal("19.99") - 200
        assert Decimal(result["balance"]) == balance == Decimal("1190.01")
        # Day-to-day: groceries and the restaurant (100.00) over the last 90 days; bills and
        # the transfer don't count.
        assert result["daily_spending"] == "1.11"
        assert result["next_income"] == "2026-11-28"
        assert len(result["projection"]) == 31
        lowest = balance - 780 - Decimal("14.99") - 23 * Decimal("1.11")  # 5 to 27 November
        assert result["lowest"] == {"date": "2026-11-27", "balance": str(lowest)}

    def test_without_a_starting_balance_the_payments_are_still_listed(self, user):
        account = _account(user)
        _monthly(user, account, "-780.00", "PRLV SEPA LOYER", 5)
        _detect_and_confirm(user)
        result = user.get("/cashflow/upcoming", params={"account_id": account}).json()
        assert result["balance"] is None
        assert result["projection"] == [] and result["lowest"] is None
        assert [p["date"] for p in result["payments"]] == ["2026-11-05"]  # 5 December is past the 30 days

    def test_only_for_cash_accounts_of_the_user(self, api, user):
        pea = _account(user, "PEA", "pea")
        assert user.get("/cashflow/upcoming", params={"account_id": pea}).status_code == 422
        checking = _account(user)
        api.act_as(api.create_user("bob"))
        assert api.http.get("/cashflow/upcoming", params={"account_id": checking}).status_code == 404


class TestLeftToSpend:
    def test_matches_a_hand_calculation(self, household):
        client, checking, savings, _ = household
        food = next(c["id"] for c in client.get("/cashflow/categories").json() if c["key"] == "food")
        envelope = client.post("/envelopes", json={"name": "Courses", "target_amount": "300", "category_ids": [food]}).json()
        assert client.put("/budget/settings", json={"everything_else_monthly": "400.00"}).json() == {
            "everything_else_monthly": "400.00"
        }
        _november(client, checking, savings, food)

        result = client.get("/budget/left-to-spend").json()

        # Budget: 300 + 400 budgeted; groceries 60 − 10 refunded, restaurant 40. The phone bill
        # and the transfer aren't spending.
        assert result["budget_total"] == "700.00"
        assert result["spent"] == "90.00"
        assert result["budget_left"] == "610.00"
        assert result["lines"] == [
            {"envelope_id": envelope["id"], "name": "Courses", "budget": "300.00", "spent": "50.00", "left": "250.00"},
            {"envelope_id": None, "name": "Everything else", "budget": "400.00", "spent": "40.00", "left": "360.00"},
        ]
        # Cash: 1,190.01 today, rent and Streamflix due before the salary on the 28th.
        assert result["payday"] == "2026-11-28" and result["payday_is_income"] is True
        assert result["balance"] == "1190.01"
        assert result["bills_before_payday"] == "794.99"
        assert result["cash_left"] == "395.02"
        # The lower one wins, spread over the 24 days to payday.
        assert (result["left"], result["limited_by"]) == ("395.02", "cash")
        assert result["days_until_payday"] == 24
        assert result["per_day"] == "16.46"
        assert result["budget_used"] == "0.1286"  # 90 / 700
        assert result["month_elapsed"] == "0.1333"  # 4 / 30

    def test_with_nothing_budgeted_the_cash_decides(self, household):
        client, _, _, _ = household
        result = client.get("/budget/left-to-spend").json()
        assert result["lines"] == [] and result["budget_left"] is None
        assert result["limited_by"] == "cash"
        assert result["left"] == str(Decimal("1500.00") - Decimal("794.99"))

    def test_without_income_payday_is_the_first_of_next_month(self, user):
        _account(user)
        user.put("/budget/settings", json={"everything_else_monthly": "260.00"})
        result = user.get("/budget/left-to-spend").json()
        assert (result["payday"], result["payday_is_income"], result["days_until_payday"]) == ("2026-12-01", False, 27)
        assert (result["left"], result["limited_by"], result["balance"]) == ("260.00", "budget", None)
        assert result["per_day"] == "9.63"

    def test_settings_are_per_user(self, api, user):
        user.put("/budget/settings", json={"everything_else_monthly": "400.00"})
        api.act_as(api.create_user("bob"))
        assert api.http.get("/budget/settings").json() == {"everything_else_monthly": None}
