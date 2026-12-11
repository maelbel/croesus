"""What the operations ledger feeds (#188, PR b): contributions from one place, PRU and realized
gains, income and costs, and Insights' summary."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import count

import pytest

from app.modules.wealth.models import InvestmentOperation, OperationType
from app.modules.wealth.services.operation_ledger import (
    income_costs,
    one_year_before,
    realized_gains,
)

TODAY = datetime.now(UTC).date()
B, S, SPLIT = OperationType.BUY, OperationType.SELL, OperationType.SPLIT
_ids = count(1)


def _op(type_, day, amount="0", quantity=None, fees="0", isin="FR0000120271", ratio=None, **extra) -> InvestmentOperation:
    return InvestmentOperation(
        id=next(_ids), account_id=1, user_id=1, date=day, type=type_, isin=isin, amount=Decimal(amount),
        quantity=Decimal(quantity) if quantity is not None else None, fees=Decimal(fees),
        split_ratio=Decimal(ratio) if ratio is not None else None, dedup_key=f"k{next(_ids)}", **extra,
    )


# --- PRU and realized gains --------------------------------------------------------------------


class TestRealizedGains:
    def test_matches_a_hand_calculation_with_fees_and_a_split(self):
        operations = [
            _op(B, date(2026, 1, 5), "-1005.00", "10", "5.00"),  # PRU 100.50
            _op(B, date(2026, 2, 5), "-1205.00", "10", "5.00"),  # PRU (1005 + 1205) / 20 = 110.50
            first := _op(S, date(2026, 3, 5), "646.00", "5", "4.00"),  # 646 − 5 × 110.50 = 93.50
            _op(SPLIT, date(2026, 4, 1), ratio="2"),  # 30 held at 55.25
            last := _op(S, date(2026, 5, 5), "2090.00", "30", "10.00"),  # 2090 − 30 × 55.25 = 432.50
        ]
        gains = realized_gains(list(reversed(operations)))  # any order in, date order applied
        assert (gains[first.id], gains[last.id]) == (Decimal("93.50"), Decimal("432.50"))

    def test_a_sale_the_ledger_cant_price(self):
        sale = _op(S, date(2026, 1, 5), "500.00", "5")  # nothing bought before it in the ledger
        later = _op(B, date(2026, 2, 1), "-100.00", "1")
        assert realized_gains([sale, later]) == {sale.id: None}

    def test_securities_are_kept_apart(self):
        operations = [
            _op(B, date(2026, 1, 5), "-100.00", "1", isin="FR0000120271"),
            _op(B, date(2026, 1, 5), "-900.00", "1", isin="IE00B4L5Y983"),
            sale := _op(S, date(2026, 2, 5), "150.00", "1", isin="FR0000120271"),
        ]
        assert realized_gains(operations)[sale.id] == Decimal("50.00")

    @pytest.mark.parametrize(("day", "expected"), [(date(2026, 12, 10), date(2025, 12, 10)), (date(2028, 2, 29), date(2027, 2, 28))])
    def test_one_year_before(self, day, expected):
        assert one_year_before(day) == expected


# --- Through the API ---------------------------------------------------------------------------


@pytest.fixture
def alice(api):
    user = api.create_user("alice")
    return api, user, api.act_as(user)


def _account(client, type_="pea", name="PEA") -> int:
    response = client.post("/accounts", json={"name": name, "type": type_})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _transfer(client, checking: int, pea: int, amount: str, day: date) -> int:
    response = client.post(
        "/cashflow/transactions",
        json={"account_id": checking, "date": day.isoformat(), "amount": f"-{amount}", "label": "VIR PEA"},
    )
    transaction = response.json()["id"]
    assert client.post(f"/cashflow/transactions/{transaction}/contribution", json={"account_id": pea}).status_code == 200
    return transaction


def _operations(api, user, account: int, *rows: tuple) -> None:
    """Rows of (type, day, amount, quantity, fees), saved as a broker history would."""
    with api.session_factory() as db:
        for type_, day, amount, *rest in rows:
            quantity = rest[0] if rest else None
            fees = rest[1] if len(rest) > 1 else "0"
            db.add(InvestmentOperation(
                user_id=user.id, account_id=account, date=day, type=type_, amount=Decimal(amount),
                quantity=Decimal(quantity) if quantity else None, fees=Decimal(fees),
                isin="FR0000120271" if type_ in (B, S) else None, dedup_key=f"{type_.value}:{day}:{amount}",
            ))
        db.commit()


def _contributions(client, account: int) -> dict:
    response = client.get(f"/cashflow/accounts/{account}/contributions")
    assert response.status_code == 200, response.text
    return response.json()


class TestContributions:
    def test_transfers_only_as_before(self, alice):
        _, _, client = alice
        checking, pea = _account(client, "checking", "Compte"), _account(client)
        _transfer(client, checking, pea, "1000.00", date(2026, 1, 5))
        body = _contributions(client, pea)
        assert (body["total"], body["deposited"], body["ledger_start"], body["operations"]) == ("1000.00", "1000.00", None, [])
        assert len(body["transactions"]) == 1

    def test_a_broker_history_counts_instead_of_transfers_from_its_start(self, alice):
        api, user, client = alice
        checking, pea = _account(client, "checking", "Compte"), _account(client)
        _transfer(client, checking, pea, "1000.00", date(2025, 6, 1))  # before the history: counted
        _transfer(client, checking, pea, "500.00", date(2026, 2, 1))  # the same money as the deposit below
        _operations(api, user, pea,
                    (B, date(2026, 1, 10), "-900.00", "9"),
                    (OperationType.DEPOSIT, date(2026, 2, 1), "500.00"),
                    (OperationType.WITHDRAWAL, date(2026, 3, 1), "-200.00"))
        body = _contributions(client, pea)
        assert body["ledger_start"] == "2026-01-10"
        assert (body["total"], body["deposited"]) == ("1300.00", "1500.00")  # 1000 + 500 − 200; deposits only
        assert [o["type"] for o in body["operations"]] == ["withdrawal", "deposit"]
        assert len(body["transactions"]) == 2  # every linked transfer is still listed

    def test_insights_and_the_pea_ceiling_read_the_same_flows(self, alice):
        api, user, client = alice
        checking, pea = _account(client, "checking", "Compte"), _account(client)
        _transfer(client, checking, pea, "1000.00", date(2025, 6, 1))
        _operations(api, user, pea,
                    (OperationType.DEPOSIT, date(2026, 2, 1), "500.00"),
                    (OperationType.WITHDRAWAL, date(2026, 3, 1), "-200.00"))
        client.post("/valuations", json={"account_id": pea, "date": TODAY.isoformat(), "value": "1400.00"})
        insights = client.get("/insights").json()
        (account,) = insights["investments"]["accounts"]
        assert (account["paid_in"], account["market"]) == ("1300.00", "100.00")
        (ceiling,) = insights["ceilings"]
        assert Decimal(ceiling["used"]) == Decimal("1500.00")

    def test_the_benchmark_flows_include_the_history(self, alice, monkeypatch):
        from app.modules.insights import benchmark
        from app.modules.wealth.services.price_history import Closes

        api, user, client = alice
        pea = _account(client)
        start = TODAY - timedelta(days=800)
        _operations(api, user, pea, (OperationType.DEPOSIT, start, "1000.00"))
        client.post("/valuations", json={"account_id": pea, "date": TODAY.isoformat(), "value": "1210.00"})
        fixed = Closes("EUR", [start - timedelta(days=1), TODAY], [Decimal(100), Decimal(110)])
        monkeypatch.setattr(benchmark, "closes_in", lambda db, symbol, s, currency, today=None: fixed)
        body = client.get("/insights/benchmark").json()
        assert (body["since"], body["points"][0]["paid_in"]) == (start.isoformat(), "1000.00")


class TestIncomeCosts:
    def test_over_12_months_and_since_the_first_operation(self, alice):
        api, user, client = alice
        pea = _account(client)
        old = TODAY - timedelta(days=500)
        recent = TODAY - timedelta(days=30)
        _operations(api, user, pea,
                    (B, old, "-1005.00", "10", "5.00"),
                    (OperationType.DIVIDEND, old + timedelta(days=10), "40.00"),
                    (S, recent, "646.00", "5", "4.00"),
                    (OperationType.DIVIDEND, recent, "23.70"),
                    (OperationType.INTEREST, recent, "1.50"),
                    (OperationType.FEE, recent, "-12.00"),
                    (OperationType.TAX, recent, "-4.08"))
        response = client.get(f"/accounts/{pea}/income-costs")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["first_operation"] == old.isoformat()
        assert body["last_12_months"] == {
            "dividends": "23.70", "interest": "1.50", "fees": "16.00", "taxes": "4.08",
            "realized_gains": "143.50", "unpriced_sales": 0,  # 646 − 5 × 100.50
        }
        assert (body["since_start"]["dividends"], body["since_start"]["fees"]) == ("63.70", "21.00")

    def test_an_account_without_operations(self, alice):
        _, _, client = alice
        body = client.get(f"/accounts/{_account(client)}/income-costs").json()
        assert body["first_operation"] is None
        assert body["since_start"]["realized_gains"] == "0.00"

    def test_insights_summary(self, alice):
        api, user, client = alice
        pea = _account(client)
        assert client.get("/insights").json()["investments"]["operations"] is None
        _operations(api, user, pea,
                    (B, date(2026, 1, 5), "-1005.00", "10", "5.00"),
                    (OperationType.DIVIDEND, date(2026, 3, 1), "23.70"),
                    (S, date(2026, 4, 1), "646.00", "5", "4.00"))
        summary = client.get("/insights").json()["investments"]["operations"]
        assert summary == {
            "since": "2026-01-05", "income": "23.70", "realized_gains": "143.50", "fees": "9.00",
            "accounts": [pea], "unconverted": [],
        }

    def test_another_owner_sees_nothing(self, alice):
        api, _, client = alice
        pea = _account(client)
        bob = api.act_as(api.create_user("bob"))
        assert bob.get(f"/accounts/{pea}/income-costs").status_code == 404


def test_income_costs_service_on_an_empty_account(db_session):
    assert income_costs(db_session, 999, TODAY).first_operation is None
