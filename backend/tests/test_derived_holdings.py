"""Holdings computed from the operations ledger (#188, PR c): the review, turning it on and off,
recomputing on import and undo, and holdings that can't be changed by hand meanwhile."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.modules.wealth.models import Asset, InvestmentOperation, OperationType

FIXTURES = Path(__file__).parent / "fixtures" / "operations"
OFX2 = "broker_history_ofx2.ofx"
TOTAL, WORLD = "FR0000120271", "IE00B4L5Y983"
B, S, SPLIT = OperationType.BUY, OperationType.SELL, OperationType.SPLIT


@pytest.fixture
def alice(api):
    user = api.create_user("alice")
    return api, user, api.act_as(user)


def _account(client, type_="pea") -> int:
    response = client.post("/accounts", json={"name": "PEA", "type": type_})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _holding(client, account: int, name="TotalEnergies", isin=TOTAL, quantity="5", unit_cost="50", **extra) -> int:
    body = {"account_id": account, "name": name, "isin": isin, "asset_class": "stock", "quantity": quantity,
            "unit_cost": unit_cost, **extra}
    response = client.post("/assets", json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _import(client, account: int, name: str = OFX2):
    files = {"file": (name, (FIXTURES / name).read_bytes())}
    return client.post(f"/accounts/{account}/operation-imports", files=files)


def _ledger(api, user, account: int, *rows: tuple) -> None:
    """Rows of (type, day, amount, quantity, isin, extra fields), saved as a broker history would."""
    with api.session_factory() as db:
        for index, (type_, day, amount, quantity, isin, *extra) in enumerate(rows):
            db.add(InvestmentOperation(
                user_id=user.id, account_id=account, date=day, type=type_, amount=Decimal(amount),
                quantity=Decimal(quantity) if quantity else None, isin=isin,
                **({"dedup_key": f"k{index}"} | (extra[0] if extra else {})),
            ))
        db.commit()


def _holdings(client, account: int) -> dict[str, dict]:
    return {h["isin"]: h for h in client.get("/assets", params={"account_id": account}).json()}


def _preview(client, account: int) -> dict:
    response = client.get(f"/accounts/{account}/derived-holdings")
    assert response.status_code == 200, response.text
    return response.json()


def _enable(client, account: int) -> dict:
    response = client.post(f"/accounts/{account}/derived-holdings")
    assert response.status_code == 200, response.text
    return response.json()


class TestPlan:
    def test_quantities_and_pru_match_a_hand_calculation_with_fees_and_a_split(self, alice):
        _, _, client = alice
        account = _account(client)
        assert _import(client, account).status_code == 201
        body = _preview(client, account)
        assert (body["enabled"], body["added_count"], body["removed_count"], body["incomplete"]) == (False, 2, 0, [])
        total, world = sorted(body["holdings"], key=lambda h: h["isin"])
        # 30 bought for 1656.95 (fees in), 10 sold, then split 2:1 → 40 at 1656.95 / 30 / 2
        assert (total["quantity"], total["unit_cost"], total["price"]) == ("40.00000000", "27.6158", "30.00000000")
        assert (total["name"], total["symbol"], total["unpriced"]) == ("TotalEnergies SE", "TTE.PA", False)
        # 10 for 901.00 then 1 reinvested for 98.40 → (901 + 98.40) / 11
        assert (world["quantity"], world["unit_cost"], world["unpriced"]) == ("11.00000000", "90.8545", True)

    def test_the_preview_writes_nothing(self, alice):
        _, _, client = alice
        account = _account(client)
        _holding(client, account, quantity="5", unit_cost="50")
        _holding(client, account, name="Old", isin="US0378331005")
        assert _import(client, account).status_code == 201
        before = _holdings(client, account)
        body = _preview(client, account)
        assert (body["added_count"], body["changed_count"], body["removed_count"]) == (1, 1, 1)
        assert [m["name"] for m in body["missing"]] == ["Old"]
        changed = next(h for h in body["holdings"] if h["status"] == "changed")
        assert (changed["previous_quantity"], changed["quantity"]) == ("5.00000000", "40.00000000")
        assert _holdings(client, account) == before

    def test_a_ledger_that_starts_mid_way(self, alice):
        api, user, client = alice
        account = _account(client)
        _ledger(api, user, account,
                (B, date(2026, 1, 5), "-100.00", "1", TOTAL, {"name": "Total"}),
                (S, date(2026, 2, 5), "500.00", "5", TOTAL))  # sold more than the ledger saw bought
        body = _preview(client, account)
        assert (body["holdings"], body["incomplete"]) == ([], ["Total"])

    def test_a_security_sold_out_is_not_a_holding(self, alice):
        api, user, client = alice
        account = _account(client)
        _ledger(api, user, account,
                (B, date(2026, 1, 5), "-100.00", "2", TOTAL),
                (S, date(2026, 2, 5), "120.00", "2", TOTAL))
        assert _preview(client, account)["holdings"] == []

    def test_operations_saved_before_their_holding_count_with_it(self, alice):
        api, user, client = alice
        account = _account(client)
        _ledger(api, user, account, (B, date(2026, 1, 5), "-100.00", "1", TOTAL))  # no holding yet: unmatched
        asset = _holding(client, account)
        _ledger(api, user, account, (B, date(2026, 2, 5), "-300.00", "3", TOTAL, {"dedup_key": "k9"}))
        with api.session_factory() as db:  # the second one matched the holding, as an import would
            db.query(InvestmentOperation).filter(InvestmentOperation.dedup_key == "k9").update({"asset_id": asset})
            db.commit()
        (holding,) = _preview(client, account)["holdings"]
        assert (holding["asset_id"], holding["quantity"], holding["unit_cost"]) == (asset, "4.00000000", "100.0000")


class TestEnableDisable:
    def test_turning_it_on_applies_the_review(self, alice):
        api, _, client = alice
        account = _account(client)
        _holding(client, account, quantity="5", unit_cost="50", symbol="TTE.PA")
        _holding(client, account, name="Old", isin="US0378331005")
        assert _import(client, account).status_code == 201
        assert _enable(client, account) == {"added_count": 1, "changed_count": 1, "removed_count": 1}
        holdings = _holdings(client, account)
        assert set(holdings) == {TOTAL, WORLD}
        assert (holdings[TOTAL]["quantity"], holdings[TOTAL]["unit_cost"]) == ("40.00000000", "27.6158")
        assert holdings[TOTAL]["symbol"] == "TTE.PA"
        assert client.get(f"/accounts/{account}").json()["holdings_from_operations"] is True
        with api.session_factory() as db:  # every operation on a security now points to its holding
            ids = {h["id"] for h in holdings.values()}
            traded = db.query(InvestmentOperation).filter(InvestmentOperation.isin.isnot(None)).all()
            assert {o.asset_id for o in traded} == ids

    def test_it_needs_operations_and_happens_once(self, alice):
        _, _, client = alice
        account = _account(client)
        assert client.post(f"/accounts/{account}/derived-holdings").status_code == 409
        assert _import(client, account).status_code == 201
        _enable(client, account)
        assert client.post(f"/accounts/{account}/derived-holdings").status_code == 409

    def test_turning_it_off_keeps_the_holdings(self, alice):
        _, _, client = alice
        account = _account(client)
        assert _import(client, account).status_code == 201
        _enable(client, account)
        before = _holdings(client, account)
        assert client.delete(f"/accounts/{account}/derived-holdings").status_code == 204
        assert _holdings(client, account) == before
        assert client.get(f"/accounts/{account}").json()["holdings_from_operations"] is False
        assert _holding(client, account, name="Manual", isin="US0378331005")  # editable again

    def test_an_account_update_cant_turn_it_on(self, alice):
        _, _, client = alice
        account = _account(client)
        client.patch(f"/accounts/{account}", json={"holdings_from_operations": True})
        assert client.get(f"/accounts/{account}").json()["holdings_from_operations"] is False

    def test_manual_holdings_stay_manual(self, alice):
        _, _, client = alice
        account = _account(client)
        asset = _holding(client, account, quantity="5", unit_cost="50")
        assert _import(client, account).status_code == 201
        holding = _holdings(client, account)[TOTAL]
        assert (holding["id"], holding["quantity"]) == (asset, "5.00000000")

    def test_another_users_account(self, alice, api):
        _, _, client = alice
        account = _account(client)
        bob = api.act_as(api.create_user("bob"))
        assert bob.get(f"/accounts/{account}/derived-holdings").status_code == 404
        assert bob.post(f"/accounts/{account}/derived-holdings").status_code == 404
        assert bob.delete(f"/accounts/{account}/derived-holdings").status_code == 404

    def test_only_broker_accounts(self, alice):
        _, _, client = alice
        assert client.get(f"/accounts/{_account(client, 'checking')}/derived-holdings").status_code == 422


class TestWhileOn:
    @pytest.fixture
    def derived(self, alice):
        api, user, client = alice
        account = _account(client)
        _ledger(api, user, account, (B, date(2026, 1, 5), "-1005.00", "10", TOTAL, {"name": "Total"}))
        _enable(client, account)
        return api, client, account

    def test_an_import_and_its_undo_recompute_the_holdings(self, derived):
        _, client, account = derived
        response = _import(client, account)
        assert response.status_code == 201, response.text
        holdings = _holdings(client, account)
        assert (holdings[TOTAL]["quantity"], holdings[WORLD]["quantity"]) == ("60.00000000", "11.00000000")
        assert client.delete(f"/accounts/{account}/operation-imports/{response.json()['id']}").status_code == 204
        holdings = _holdings(client, account)
        assert set(holdings) == {TOTAL}
        assert (holdings[TOTAL]["quantity"], holdings[TOTAL]["unit_cost"]) == ("10.00000000", "100.5000")

    def test_the_account_value_follows(self, derived):
        _, client, account = derived
        assert _import(client, account).status_code == 201
        values = client.get("/valuations", params={"account_id": account}).json()
        assert values  # the holdings' value is synced, as after any holdings change

    def test_quantity_unit_cost_and_holdings_are_locked(self, derived):
        _, client, account = derived
        (holding,) = _holdings(client, account).values()
        path = f"/assets/{holding['id']}"
        assert client.patch(path, json={"quantity": "3"}).status_code == 409
        assert client.patch(path, json={"unit_cost": "1"}).status_code == 409
        assert client.delete(path).status_code == 409
        new = {"account_id": account, "name": "X", "asset_class": "stock", "quantity": "1", "unit_cost": "1"}
        assert client.post("/assets", json=new).status_code == 409

    def test_name_symbol_and_class_stay_editable(self, derived):
        _, client, account = derived
        (holding,) = _holdings(client, account).values()
        edit = {"name": "TotalEnergies", "symbol": "TTE.PA", "asset_class": "stock",
                "quantity": holding["quantity"], "unit_cost": holding["unit_cost"]}  # the form sends them unchanged
        response = client.patch(f"/assets/{holding['id']}", json=edit)
        assert response.status_code == 200, response.text
        assert response.json()["symbol"] == "TTE.PA"

    def test_positions_imports_are_refused(self, derived):
        _, client, account = derived
        files = {"file": ("positions.ofx", b"<OFX></OFX>")}
        for step in ("/inspect", "/preview", ""):
            response = client.post(f"/accounts/{account}/position-imports{step}", files=files)
            assert response.status_code == 409, step
        assert client.get(f"/accounts/{account}/position-imports").status_code == 200

    def test_a_holding_edited_by_hand_is_set_back_on_the_next_recompute(self, derived):
        api, client, account = derived
        with api.session_factory() as db:  # e.g. changed while the mode was off, then turned on again
            db.query(Asset).filter(Asset.account_id == account).update({"quantity": Decimal(1)})
            db.commit()
        assert _import(client, account).status_code == 201
        assert _holdings(client, account)[TOTAL]["quantity"] == "60.00000000"
