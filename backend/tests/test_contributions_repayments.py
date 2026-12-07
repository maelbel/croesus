"""Contributions to investment accounts, and loans whose balance follows their repayments."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config

from alembic import command
from app.modules.wealth.services.liability_balances import principal_of

TODAY = datetime.now(UTC).date()
ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


@pytest.fixture
def user(api):
    return api.act_as(api.create_user("alice"))


def _account(client, type_="checking", name="Compte") -> int:
    return client.post("/accounts", json={"name": name, "type": type_}).json()["id"]


def _tx(client, account, amount, label="VIR", day=TODAY, **extra) -> dict:
    response = client.post(
        "/cashflow/transactions",
        json={"account_id": account, "date": day.isoformat(), "amount": amount, "label": label, **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _loan(client, remaining="10000", monthly="500", rate=None, **extra) -> dict:
    body = {"name": "Prêt auto", "type": "consumer_loan", "initial_amount": "12000", "remaining_amount": remaining,
            "monthly_payment": monthly, "interest_rate": rate, "start_date": "2024-01-01", **extra}
    response = client.post("/liabilities", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _balances(client, loan_id) -> list[tuple[str, str, bool]]:
    return [(b["date"], b["amount"], b["derived"]) for b in client.get(f"/liabilities/{loan_id}/balances").json()]


def _remaining(client, loan_id) -> Decimal:
    return Decimal(next(x for x in client.get("/liabilities").json() if x["id"] == loan_id)["remaining_amount"])


class TestContributions:
    def test_listed_and_summed_apart_from_the_accounts_value(self, user):
        checking, pea = _account(user), _account(user, "pea", "PEA")
        user.post("/valuations", json={"account_id": pea, "date": TODAY.isoformat(), "value": "15000"})
        first = _tx(user, checking, "-300.00", "VIR PEA", day=TODAY - timedelta(days=30))
        second = _tx(user, checking, "-200.00", "VIR PEA")

        for transaction in (first, second):
            marked = user.post(f"/cashflow/transactions/{transaction['id']}/contribution", json={"account_id": pea})
            assert marked.json()["contribution_to"] == pea

        contributions = user.get(f"/cashflow/accounts/{pea}/contributions").json()
        assert [t["id"] for t in contributions["transactions"]] == [second["id"], first["id"]]
        assert Decimal(contributions["total"]) == Decimal("500.00")
        pea_value = next(v for v in user.get("/valuations", params={"account_id": pea}).json())
        assert Decimal(pea_value["value"]) == Decimal("15000.00")  # contributions never change the value

    def test_never_counted_as_spending(self, user):
        categories = {c["key"]: c["id"] for c in user.get("/cashflow/categories").json()}
        checking, pea = _account(user), _account(user, "pea", "PEA")
        envelope = user.post(
            "/envelopes", json={"name": "Épargne", "target_amount": "1000", "category_ids": [categories["savings"]]}
        ).json()
        contribution = _tx(user, checking, "-300.00", "VIR PEA", category_id=categories["savings.investments"])
        uncategorized = _tx(user, checking, "-50.00", "VIR PEA 2")

        user.post(f"/cashflow/transactions/{contribution['id']}/contribution", json={"account_id": pea})
        user.post(f"/cashflow/transactions/{uncategorized['id']}/contribution", json={"account_id": pea})

        found = next(e for e in user.get("/envelopes").json() if e["id"] == envelope["id"])
        assert Decimal(found["spent_this_month"]) == Decimal("0.00")
        assert user.get("/cashflow/transactions", params={"uncategorized": True}).json() == []

    def test_only_debits_into_investment_accounts(self, user):
        checking, savings, pea = _account(user), _account(user, "regulated_savings", "Livret"), _account(user, "pea")
        debit = _tx(user, checking, "-100.00")
        credit = _tx(user, checking, "100.00")

        assert user.post(f"/cashflow/transactions/{debit['id']}/contribution", json={"account_id": savings}).status_code == 422
        assert user.post(f"/cashflow/transactions/{credit['id']}/contribution", json={"account_id": pea}).status_code == 422

    def test_unmark(self, user):
        checking, pea = _account(user), _account(user, "pea")
        transaction = _tx(user, checking, "-100.00")
        user.post(f"/cashflow/transactions/{transaction['id']}/contribution", json={"account_id": pea})

        assert user.delete(f"/cashflow/transactions/{transaction['id']}/contribution").status_code == 204

        assert user.get(f"/cashflow/accounts/{pea}/contributions").json()["transactions"] == []

    def test_a_rule_marks_contributions_and_goes_with_its_account(self, user):
        checking, pea = _account(user), _account(user, "pea")
        user.post("/cashflow/rules", json={"label_operator": "contains", "label_value": "VERS PEA", "contribution_account_id": pea})
        transaction = _tx(user, checking, "-250.00", "VIR SEPA VERS PEA")
        user.post("/cashflow/rules/apply")

        assert user.get(f"/cashflow/accounts/{pea}/contributions").json()["transactions"][0]["id"] == transaction["id"]

        user.delete(f"/accounts/{pea}")
        assert user.get("/cashflow/rules").json() == []


class TestLoanBalance:
    def test_creating_and_editing_a_loan_records_manual_balances(self, user):
        loan = _loan(user, remaining="10000")
        assert _balances(user, loan["id"]) == [(TODAY.isoformat(), "10000.00", False)]

        user.patch(f"/liabilities/{loan['id']}", json={"remaining_amount": "9500"})
        assert _balances(user, loan["id"]) == [(TODAY.isoformat(), "9500.00", False)]  # same day: replaced

        user.patch(f"/liabilities/{loan['id']}", json={"name": "Voiture"})
        assert len(_balances(user, loan["id"])) == 1

    def test_the_balance_follows_repayments_with_interest(self, user):
        checking = _account(user)
        loan = _loan(user, remaining="10000", monthly="500", rate="6")
        start = TODAY - timedelta(days=60)
        user.post(f"/liabilities/{loan['id']}/balances", json={"date": start.isoformat(), "amount": "10000"})
        user.delete(f"/liabilities/{loan['id']}/balances/{_manual_today(user, loan['id'])}")

        for days in (30, 0):
            payment = _tx(user, checking, "-500.00", "ECHEANCE PRET", day=TODAY - timedelta(days=days))
            user.post(f"/cashflow/transactions/{payment['id']}/repayment", json={"liability_id": loan["id"]})

        # Month 1: interest 10000 × 6 % / 12 = 50, principal 450 → 9550. Month 2: interest 47.75 → 9097.75.
        assert _balances(user, loan["id"])[:2] == [
            (TODAY.isoformat(), "9097.75", True),
            ((TODAY - timedelta(days=30)).isoformat(), "9550.00", True),
        ]
        assert _remaining(user, loan["id"]) == Decimal("9097.75")

    def test_a_manual_value_is_never_overwritten_and_restarts_the_count(self, user):
        checking = _account(user)
        loan = _loan(user, remaining="5000", monthly="200")  # no rate: the whole payment is principal
        mid = TODAY - timedelta(days=10)
        early = _tx(user, checking, "-200.00", "ECHEANCE", day=TODAY - timedelta(days=20))
        late = _tx(user, checking, "-200.00", "ECHEANCE", day=TODAY - timedelta(days=5))
        user.post(f"/liabilities/{loan['id']}/balances", json={"date": (TODAY - timedelta(days=30)).isoformat(), "amount": "5000"})
        user.post(f"/liabilities/{loan['id']}/balances", json={"date": mid.isoformat(), "amount": "4700"})
        user.delete(f"/liabilities/{loan['id']}/balances/{_manual_today(user, loan['id'])}")

        for payment in (early, late):
            user.post(f"/cashflow/transactions/{payment['id']}/repayment", json={"liability_id": loan["id"]})

        balances = {day: (amount, derived) for day, amount, derived in _balances(user, loan["id"])}
        assert balances[mid.isoformat()] == ("4700.00", False)  # untouched
        assert balances[(TODAY - timedelta(days=20)).isoformat()] == ("4800.00", True)
        assert balances[(TODAY - timedelta(days=5)).isoformat()] == ("4500.00", True)  # counted from 4700

    def test_unlinking_or_deleting_a_repayment_recomputes(self, user):
        checking = _account(user)
        loan = _loan(user, remaining="1000", monthly="100")
        user.post(f"/liabilities/{loan['id']}/balances", json={"date": (TODAY - timedelta(days=40)).isoformat(), "amount": "1000"})
        user.delete(f"/liabilities/{loan['id']}/balances/{_manual_today(user, loan['id'])}")
        first = _tx(user, checking, "-100.00", day=TODAY - timedelta(days=20))
        second = _tx(user, checking, "-100.00", day=TODAY - timedelta(days=10))
        for payment in (first, second):
            user.post(f"/cashflow/transactions/{payment['id']}/repayment", json={"liability_id": loan["id"]})
        assert _remaining(user, loan["id"]) == Decimal("800.00")

        user.delete(f"/cashflow/transactions/{second['id']}/repayment")
        assert _remaining(user, loan["id"]) == Decimal("900.00")

        user.delete(f"/cashflow/transactions/{first['id']}")
        assert _remaining(user, loan["id"]) == Decimal("1000.00")

    def test_suggestions_are_close_to_the_monthly_payment_and_not_yet_linked(self, user):
        checking = _account(user)
        loan = _loan(user, monthly="500")
        exact = _tx(user, checking, "-500.00", "PRLV PRET")
        close = _tx(user, checking, "-504.00", "PRLV PRET", day=TODAY - timedelta(days=31))
        _tx(user, checking, "-520.00", "LOYER")  # 4 % off
        _tx(user, checking, "500.00", "REMBOURSEMENT")  # a credit
        linked = _tx(user, checking, "-500.00", "PRLV PRET", day=TODAY - timedelta(days=62))
        user.post(f"/cashflow/transactions/{linked['id']}/repayment", json={"liability_id": loan["id"]})

        suggestions = user.get(f"/cashflow/liabilities/{loan['id']}/repayment-suggestions").json()

        assert [s["id"] for s in suggestions] == [exact["id"], close["id"]]
        listed = user.get(f"/cashflow/liabilities/{loan['id']}/repayments").json()
        assert [t["id"] for t in listed["transactions"]] == [linked["id"]]

    def test_a_rule_links_repayments(self, user):
        checking = _account(user)
        loan = _loan(user, remaining="1000", monthly="100")
        user.post(
            "/cashflow/rules",
            json={"label_operator": "starts_with", "label_value": "ECHEANCE PRET", "repayment_liability_id": loan["id"]},
        )
        payment = _tx(user, checking, "-100.00", "ECHEANCE PRET 03/26", day=TODAY + timedelta(days=1))
        user.post("/cashflow/rules/apply")

        assert user.get(f"/cashflow/liabilities/{loan['id']}/repayments").json()["transactions"][0]["id"] == payment["id"]
        assert _remaining(user, loan["id"]) == Decimal("900.00")

        user.delete(f"/liabilities/{loan['id']}")
        assert user.get("/cashflow/rules").json() == []

    def test_each_repayment_says_how_it_was_matched(self, user):
        checking = _account(user)
        loan = _loan(user, remaining="1000", monthly="100")
        user.post(
            "/cashflow/rules",
            json={"label_operator": "starts_with", "label_value": "ECHEANCE PRET", "repayment_liability_id": loan["id"]},
        )
        by_rule = _tx(user, checking, "-100.00", "ECHEANCE PRET 03/26", day=TODAY - timedelta(days=30))
        user.post("/cashflow/rules/apply")
        by_hand = _tx(user, checking, "-100.00", "VIR BANQUE", day=TODAY - timedelta(days=1))
        user.post(f"/cashflow/transactions/{by_hand['id']}/repayment", json={"liability_id": loan["id"]})

        origins = user.get(f"/cashflow/liabilities/{loan['id']}/repayments").json()["origins"]

        assert origins == {str(by_rule["id"]): "rule", str(by_hand["id"]): "user"}

    def test_the_last_manual_balance_cant_be_deleted(self, user):
        loan = _loan(user)
        only = _manual_today(user, loan["id"])
        response = user.delete(f"/liabilities/{loan['id']}/balances/{only}")
        assert response.status_code == 422

    def test_net_worth_history_uses_the_balance_of_each_date(self, user):
        checking = _account(user)
        old_day, new_day = TODAY - timedelta(days=40), TODAY - timedelta(days=5)
        user.post("/valuations", json={"account_id": checking, "date": old_day.isoformat(), "value": "20000"})
        user.post("/valuations", json={"account_id": checking, "date": new_day.isoformat(), "value": "20000"})
        loan = _loan(user, remaining="9000", start_date=(TODAY - timedelta(days=400)).isoformat())
        user.post(f"/liabilities/{loan['id']}/balances", json={"date": old_day.isoformat(), "amount": "10000"})

        history = {h["date"]: Decimal(str(h["total_liabilities"])) for h in user.get("/dashboard/net-worth/history").json()}

        assert history[old_day.isoformat()] == Decimal(10000)  # not today's 9000 projected backward
        assert history[new_day.isoformat()] == Decimal(10000)
        assert Decimal(str(user.get("/dashboard/net-worth").json()["total_liabilities"])) == Decimal(9000)

    def test_another_owner_cant_touch_loans_or_links(self, api):
        alice, bob = api.create_user("alice"), api.create_user("bob")
        client = api.act_as(alice)
        checking, pea = _account(client), _account(client, "pea")
        loan = _loan(client)
        transaction = _tx(client, checking, "-500.00")

        client = api.act_as(bob)
        assert client.get(f"/liabilities/{loan['id']}/balances").status_code == 404
        assert client.post(f"/liabilities/{loan['id']}/balances", json={"date": "2026-01-01", "amount": "1"}).status_code == 404
        assert client.post(f"/cashflow/transactions/{transaction['id']}/repayment", json={"liability_id": loan["id"]}).status_code == 404
        assert client.get(f"/cashflow/accounts/{pea}/contributions").status_code == 404
        own = _tx(client, _account(client), "-500.00")
        assert client.post(f"/cashflow/transactions/{own['id']}/repayment", json={"liability_id": loan["id"]}).status_code == 404
        assert client.post(f"/cashflow/transactions/{own['id']}/contribution", json={"account_id": pea}).status_code == 404


def _manual_today(client, loan_id) -> int:
    return next(
        b["id"]
        for b in client.get(f"/liabilities/{loan_id}/balances").json()
        if b["date"] == TODAY.isoformat() and not b["derived"]
    )


@pytest.mark.parametrize(
    ("payment", "balance", "rate", "expected"),
    [
        ("500", "10000", "6", "450.00"),
        ("500", "10000", None, "500"),
        ("30", "10000", "6", "0"),  # interest above the payment: nothing comes off
        ("500", "200", "6", "200"),  # never more than what's left
    ],
)
def test_principal_of(payment, balance, rate, expected):
    assert principal_of(Decimal(payment), Decimal(balance), Decimal(rate) if rate else None) == Decimal(expected)


def test_migration_gives_each_loan_its_current_balance(tmp_path):
    engine = sa.create_engine(f"sqlite:///{(tmp_path / 'm.db').as_posix()}")

    def migrate(revision):
        with engine.begin() as connection:
            config = Config(str(ALEMBIC_INI))
            config.attributes["connection"] = connection
            command.upgrade(config, revision)

    migrate("048da2d218d3")
    with engine.begin() as conn:
        conn.execute(sa.text("INSERT INTO users (id, username, created_at) VALUES (9, 'u', '2026-01-01')"))
        conn.execute(sa.text(
            "INSERT INTO liabilities (id, name, type, currency, initial_amount, remaining_amount, created_at, updated_at, user_id) "
            "VALUES (1, 'Prêt', 'MORTGAGE', 'EUR', 200000, 150000, '2026-01-01', '2026-01-01', 9)"
        ))
    migrate("20c0390c8e60")

    with engine.connect() as conn:
        rows = conn.execute(sa.text("SELECT liability_id, date, amount, note FROM liability_balances")).all()
    assert [(r[0], date.fromisoformat(str(r[1])), Decimal(str(r[2])), r[3]) for r in rows] == [
        (1, TODAY, Decimal(150000), None)
    ]
    engine.dispose()


class TestLinkedAccount:
    """A loan names the account holding what it paid for (#141)."""

    def test_set_changed_and_cleared(self, user):
        flat = _account(user, "real_estate", "Appartement Lyon")
        car = _account(user, "other", "Voiture")
        loan = _loan(user, linked_account_id=flat)
        assert loan["linked_account_id"] == flat

        changed = user.patch(f"/liabilities/{loan['id']}", json={"linked_account_id": car}).json()
        assert changed["linked_account_id"] == car
        cleared = user.patch(f"/liabilities/{loan['id']}", json={"linked_account_id": None}).json()
        assert cleared["linked_account_id"] is None
        assert _loan(user)["linked_account_id"] is None

    def test_only_your_own_accounts(self, api):
        alice, bob = api.create_user("alice"), api.create_user("bob")
        flat = _account(api.act_as(alice), "real_estate", "Appartement Lyon")

        response = api.act_as(bob).post(
            "/liabilities",
            json={"name": "Prêt", "type": "mortgage", "initial_amount": "1000", "remaining_amount": "900", "linked_account_id": flat},
        )
        assert response.status_code == 404
        loan = _loan(api.act_as(bob))
        assert api.act_as(bob).patch(f"/liabilities/{loan['id']}", json={"linked_account_id": flat}).status_code == 404

    def test_deleting_the_account_unlinks_the_loan(self, user):
        flat = _account(user, "real_estate", "Appartement Lyon")
        loan = _loan(user, linked_account_id=flat)

        assert user.delete(f"/accounts/{flat}").status_code == 204

        [kept] = [x for x in user.get("/liabilities").json() if x["id"] == loan["id"]]
        assert kept["linked_account_id"] is None
