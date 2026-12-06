"""Payees built from labels, and transfers between your own accounts paired and kept out of
spending."""

import importlib.util
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config

from alembic import command
from app.modules.cashflow.services.payee_names import payee_name

MIGRATION = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "048da2d218d3_add_payees.py"
ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"
TODAY = datetime.now(UTC).date()

LABELS = {
    "CB CARREFOUR MARKET 12/03 CARTE 4970XXXX1234": "CARREFOUR MARKET",
    "PAIEMENT CB 1203 AMAZON EU SARL": "AMAZON EU SARL",
    "PRLV SEPA EDF CLIENTS PARTICULIERS": "EDF CLIENTS PARTICULIERS",
    "PRLV SEPA ÉLECTRICITÉ & GAZ ÉCHÉANCE N° 3": "ÉLECTRICITÉ & GAZ",
    "CB CAFÉ DU MARCHÉ FACTURE CARTE DU 28/02": "CAFÉ DU MARCHÉ",
    "VIR SALAIRE MARS": "SALAIRE",
    "VIR SEPA SALAIRE AVRIL 2026": "SALAIRE",
    "CB 12/03": None,
}


class TestPayeeNames:
    @pytest.mark.parametrize(("label", "expected"), LABELS.items())
    def test_noise_is_stripped(self, label, expected):
        assert payee_name(label) == expected

    def test_the_migration_backfill_uses_the_same_rules(self):
        spec = importlib.util.spec_from_file_location("migration_048da2d218d3", MIGRATION)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        for label in LABELS:
            assert migration._payee_name(label) == payee_name(label)


@pytest.fixture
def user(api):
    return api.act_as(api.create_user("alice"))


def _account(client, name="Compte courant", type_="checking") -> int:
    return client.post("/accounts", json={"name": name, "type": type_}).json()["id"]


def _tx(client, account, amount, label="CB CARREFOUR MARKET 12/03", day=TODAY, **extra) -> dict:
    response = client.post(
        "/cashflow/transactions",
        json={"account_id": account, "date": day.isoformat(), "amount": amount, "label": label, **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _payees(client) -> dict[str, dict]:
    return {p["name"]: p for p in client.get("/cashflow/payees").json()}


def _get_tx(client, transaction_id) -> dict:
    return next(t for t in client.get("/cashflow/transactions").json() if t["id"] == transaction_id)


class TestPayees:
    def test_transactions_get_the_payee_their_label_names(self, user):
        account = _account(user)
        first = _tx(user, account, "-42.00", "CB CARREFOUR MARKET 12/03 CARTE 4970XXXX1234")
        second = _tx(user, account, "-18.00", "CB CARREFOUR MARKET 14/03")

        payees = _payees(user)
        assert list(payees) == ["CARREFOUR MARKET"]
        assert payees["CARREFOUR MARKET"]["transaction_count"] == 2
        assert Decimal(payees["CARREFOUR MARKET"]["total"]) == Decimal("-60.00")
        assert first["payee_id"] == second["payee_id"] == payees["CARREFOUR MARKET"]["id"]

    def test_rename_keeps_the_payee_for_new_transactions(self, user):
        account = _account(user)
        payee_id = _tx(user, account, "-42.00")["payee_id"]

        renamed = user.patch(f"/cashflow/payees/{payee_id}", json={"name": "Carrefour"}).json()

        assert renamed["name"] == "Carrefour"
        assert _tx(user, account, "-5.00", "CB CARREFOUR MARKET 20/03")["payee_id"] == payee_id

    def test_merge_moves_transactions_and_sticks_for_later_imports(self, user):
        account = _account(user)
        market = _tx(user, account, "-42.00", "CB CARREFOUR MARKET 12/03")["payee_id"]
        city = _tx(user, account, "-8.00", "CB CARREFOUR CITY 13/03")["payee_id"]

        merged = user.post(f"/cashflow/payees/{city}/merge", json={"into_payee_id": market}).json()

        assert (merged["id"], merged["transaction_count"]) == (market, 2)
        assert list(_payees(user)) == ["CARREFOUR MARKET"]
        assert _tx(user, account, "-3.00", "CB CARREFOUR CITY 20/03")["payee_id"] == market
        assert user.post(f"/cashflow/payees/{market}/merge", json={"into_payee_id": market}).status_code == 422

    def test_detail_has_monthly_totals_and_top_category(self, user):
        groceries = next(c["id"] for c in user.get("/cashflow/categories").json() if c["key"] == "food.groceries")
        account = _account(user)
        payee = _tx(user, account, "-40.00", day=TODAY.replace(day=1), category_id=groceries)["payee_id"]
        _tx(user, account, "-10.00", "CB CARREFOUR MARKET 30/11", day=TODAY.replace(day=1) - timedelta(days=1))

        detail = user.get(f"/cashflow/payees/{payee}").json()

        assert [(m["month"], Decimal(m["total"])) for m in detail["monthly"]] == [
            ((TODAY.replace(day=1) - timedelta(days=1)).strftime("%Y-%m"), Decimal("-10.00")),
            (TODAY.strftime("%Y-%m"), Decimal("-40.00")),
        ]
        assert detail["top_category_id"] == groceries
        listed = user.get("/cashflow/transactions", params={"payee_id": payee}).json()
        assert len(listed) == 2

    def test_delete_keeps_the_transactions(self, user):
        account = _account(user)
        transaction = _tx(user, account, "-42.00")

        assert user.delete(f"/cashflow/payees/{transaction['payee_id']}").status_code == 204

        assert _get_tx(user, transaction["id"])["payee_id"] is None

    def test_a_rule_can_set_the_payee(self, user):
        account = _account(user)
        landlord = _tx(user, account, "-900.00", "VIR SEPA M DUPONT")["payee_id"]
        user.patch(f"/cashflow/payees/{landlord}", json={"name": "Landlord"})
        rule = user.post("/cashflow/rules", json={"label_operator": "contains", "label_value": "LOYER", "payee_id": landlord}).json()

        user.post("/cashflow/rules/apply")
        rent = _tx(user, account, "-900.00", "VIR SEPA LOYER MARS")
        user.post("/cashflow/rules/apply")

        assert _get_tx(user, rent["id"])["payee_id"] == landlord
        assert user.post("/cashflow/rules/test", json={"label": "VIR LOYER"}).json() == {
            "rule_id": None,
            "category_id": None,
            "payee_id": landlord,
        }
        assert rule["category_id"] is None
        assert user.post("/cashflow/rules", json={"label_operator": "contains", "label_value": "x"}).status_code == 422

    def test_another_owner_cant_touch_payees(self, api):
        alice, bob = api.create_user("alice"), api.create_user("bob")
        client = api.act_as(alice)
        payee = _tx(client, _account(client), "-1.00")["payee_id"]

        client = api.act_as(bob)
        assert client.get("/cashflow/payees").json() == []
        assert client.get(f"/cashflow/payees/{payee}").status_code == 404
        assert client.patch(f"/cashflow/payees/{payee}", json={"name": "x"}).status_code == 404
        assert client.delete(f"/cashflow/payees/{payee}").status_code == 404


class TestTransfers:
    @pytest.fixture
    def accounts(self, user):
        return user, _account(user, "Compte courant"), _account(user, "Livret A", "regulated_savings")

    def test_opposite_amounts_on_two_accounts_within_3_days_are_paired(self, accounts):
        client, checking, savings = accounts
        out = _tx(client, checking, "-500.00", "VIR VERS LIVRET A", day=TODAY - timedelta(days=2))
        into = _tx(client, savings, "500.00", "VIR DEPUIS COMPTE", day=TODAY)

        assert (into["transfer_with"], _get_tx(client, out["id"])["transfer_with"]) == (out["id"], into["id"])

    def test_not_paired_when_too_far_apart_same_account_or_ambiguous(self, accounts):
        client, checking, savings = accounts
        _tx(client, checking, "-100.00", day=TODAY - timedelta(days=4))
        far = _tx(client, savings, "100.00", day=TODAY)
        assert far["transfer_with"] is None

        same_a = _tx(client, checking, "-70.00")
        same_b = _tx(client, checking, "70.00")
        assert same_b["transfer_with"] is None and _get_tx(client, same_a["id"])["transfer_with"] is None

        third = _account(client, "Compte joint")
        _tx(client, checking, "-30.00", day=TODAY - timedelta(days=1))
        _tx(client, third, "-30.00", day=TODAY + timedelta(days=1))
        tie = _tx(client, savings, "30.00", day=TODAY)
        assert tie["transfer_with"] is None  # two equally close candidates: not guessed

    def test_import_pairs_with_existing_transactions(self, accounts):
        client, checking, savings = accounts
        _tx(client, checking, "-2150.00", "VIR SALAIRE VERS EPARGNE", day=TODAY)
        ofx = (Path(__file__).parent / "fixtures" / "ofx" / "bank_a_ofx1_cp1252.ofx").read_bytes()
        ofx = ofx.replace(b"20260303", TODAY.strftime("%Y%m%d").encode())  # the salary credit, today

        client.post("/cashflow/imports", data={"account_id": str(savings)}, files={"file": ("a.ofx", ofx)})

        salary = next(t for t in client.get("/cashflow/transactions").json() if t["label"] == "VIR SALAIRE MARS")
        assert salary["transfer_with"] is not None

    def test_pair_and_unpair_by_hand(self, accounts):
        client, checking, savings = accounts
        out = _tx(client, checking, "-200.00", day=TODAY - timedelta(days=10))
        into = _tx(client, savings, "200.00", day=TODAY)
        assert into["transfer_with"] is None

        pair = client.post(f"/cashflow/transactions/{out['id']}/transfer", json={"with_transaction_id": into["id"]})
        assert [t["transfer_with"] for t in pair.json()] == [into["id"], out["id"]]
        again = client.post(f"/cashflow/transactions/{out['id']}/transfer", json={"with_transaction_id": into["id"]})
        assert again.status_code == 409

        assert client.delete(f"/cashflow/transactions/{into['id']}/transfer").status_code == 204
        assert _get_tx(client, out["id"])["transfer_with"] is None

        wrong = _tx(client, savings, "150.00")
        assert client.post(f"/cashflow/transactions/{out['id']}/transfer", json={"with_transaction_id": wrong["id"]}).status_code == 422

    def test_editing_an_amount_breaks_the_pair(self, accounts):
        client, checking, savings = accounts
        out = _tx(client, checking, "-500.00")
        into = _tx(client, savings, "500.00")

        client.patch(f"/cashflow/transactions/{into['id']}", json={"amount": "450.00"})

        assert _get_tx(client, out["id"])["transfer_with"] is None

    def test_transfers_never_count_as_spending(self, accounts):
        client, checking, savings = accounts
        categories = {c["key"]: c["id"] for c in client.get("/cashflow/categories").json()}
        envelope = client.post(
            "/envelopes", json={"name": "Épargne", "target_amount": "1000", "category_ids": [categories["savings"]]}
        ).json()
        out = _tx(client, checking, "-500.00", "VIR VERS LIVRET A", category_id=categories["savings.savings_transfers"])
        _tx(client, savings, "500.00", "VIR DEPUIS COMPTE")

        found = next(e for e in client.get("/envelopes").json() if e["id"] == envelope["id"])
        assert Decimal(found["spent_this_month"]) == Decimal("0.00")
        inbox = client.get("/cashflow/transactions", params={"uncategorized": True}).json()
        assert inbox == []  # the credit side has no category but is a transfer: not in the inbox
        assert all(p["transaction_count"] == 0 for p in client.get("/cashflow/payees").json())
        assert _get_tx(client, out["id"])["transfer_with"] is not None

    def test_deleting_one_side_removes_the_pair(self, accounts):
        client, checking, savings = accounts
        out = _tx(client, checking, "-80.00")
        into = _tx(client, savings, "80.00")

        client.delete(f"/cashflow/transactions/{out['id']}")

        assert _get_tx(client, into["id"])["transfer_with"] is None


def test_migration_backfills_payees_and_pairs_existing_transfers(tmp_path):
    engine = sa.create_engine(f"sqlite:///{(tmp_path / 'm.db').as_posix()}")

    def migrate(action, revision):
        with engine.begin() as connection:
            config = Config(str(ALEMBIC_INI))
            config.attributes["connection"] = connection
            action(config, revision)

    migrate(command.upgrade, "5e59ce437993")
    ts = "'2026-01-01 00:00:00'"
    with engine.begin() as conn:
        conn.execute(sa.text(f"INSERT INTO users (id, username, created_at) VALUES (9, 'u', {ts})"))
        for account_id in (1, 2):
            conn.execute(sa.text(
                "INSERT INTO accounts (id, name, type, currency, is_emergency_fund, created_at, updated_at, user_id) "
                f"VALUES ({account_id}, 'A{account_id}', 'CHECKING', 'EUR', 0, {ts}, {ts}, 9)"
            ))
        for tx_id, account_id, amount, label in (
            (1, 1, "-500.00", "VIR VERS LIVRET"),
            (2, 2, "500.00", "VIR DEPUIS COMPTE"),
            (3, 1, "-42.00", "CB CARREFOUR MARKET 12/03"),
            (4, 1, "-18.00", "CB CARREFOUR MARKET 14/03"),
        ):
            conn.execute(sa.text(
                "INSERT INTO transactions (id, account_id, date, amount, label, label_clean, created_at, user_id) "
                f"VALUES ({tx_id}, {account_id}, '2026-03-03', {amount}, '{label}', '{label}', {ts}, 9)"
            ))

    migrate(command.upgrade, "048da2d218d3")

    with engine.connect() as conn:
        payee_of = dict(conn.execute(sa.text("SELECT id, payee_id FROM transactions")).all())
        names = dict(conn.execute(sa.text("SELECT id, name FROM payees")).all())
        pairs = conn.execute(sa.text("SELECT source_id, target_id FROM links WHERE kind = 'transfer'")).all()
    assert names[payee_of[3]] == "CARREFOUR MARKET" and payee_of[3] == payee_of[4]
    assert pairs == [(1, 2)]
    engine.dispose()


class TestOneTransaction:
    def test_reads_one_transaction_with_its_links_and_only_its_owners(self, api):
        alice = api.act_as(api.create_user("alice"))
        checking, savings = _account(alice, "Compte courant"), _account(alice, "Livret A", "regulated_savings")
        out = _tx(alice, checking, "-500.00", "VIR VERS LIVRET A", day=TODAY - timedelta(days=1))
        into = _tx(alice, savings, "500.00", "VIR DEPUIS COMPTE", day=TODAY)

        response = alice.get(f"/cashflow/transactions/{out['id']}")

        assert response.status_code == 200
        assert (response.json()["date"], response.json()["transfer_with"]) == (out["date"], into["id"])
        assert alice.get("/cashflow/transactions/999999").status_code == 404
        bob = api.act_as(api.create_user("bob"))
        assert bob.get(f"/cashflow/transactions/{out['id']}").status_code == 404
