"""Importing broker positions files (#187): reading OFX and CSV, matching holdings, the review,
saving, undo, and what an import may not do."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from app.core.rate_limit import limiter
from app.modules.wealth.models import Asset, AssetClass, PositionImport
from app.modules.wealth.models import PositionCsvLayout as PositionCsvLayoutRow
from app.modules.wealth.schemas.position_import import PositionCsvLayout
from app.modules.wealth.services.position_import.csv import (
    detect_position_layout,
    read_positions_csv,
)
from app.modules.wealth.services.position_import.ofx import parse_positions_ofx
from app.modules.wealth.services.position_import.statement import (
    is_valid_isin,
    merge_duplicates,
)
from app.platform.file_import.csv import CsvError, decode_csv
from app.platform.file_import.ofx import OfxError

FIXTURES = Path(__file__).parent / "fixtures" / "positions"
OFX2 = "broker_ofx2.ofx"  # TotalEnergies 30 @ 55.20 (TTE.PA), MSCI World ETF 12.5 @ 98.40 (ISIN only), 1 bad ISIN
OFX1 = "broker_ofx1.ofx"  # BNP Paribas 40 + 10 (cash and margin) @ 61,30, and a short position
CSV_FR = "broker_fr.csv"  # cp1252, ";", "1 234,56"; TotalEnergies, MSCI World, Air Liquide, a "Total" line

TOTAL, WORLD, BNP, AIR_LIQUIDE = "FR0000120271", "IE00B4L5Y983", "FR0000131104", "FR0000120073"

FR_LAYOUT = PositionCsvLayout(
    delimiter=";", decimal_mark=",", skip_rows=2, has_header=True,
    name_column=0, isin_column=1, quantity_column=2, unit_cost_column=3, price_column=4,
)


def _bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


# --- Reading files -----------------------------------------------------------------------------


class TestIsin:
    @pytest.mark.parametrize("isin", [TOTAL, WORLD, BNP, AIR_LIQUIDE, "US0378331005"])
    def test_real_isins_are_valid(self, isin):
        assert is_valid_isin(isin)

    @pytest.mark.parametrize("isin", ["FR0000120272", "XX0000000000", "FR000012027", "fr0000120271", ""])
    def test_wrong_check_digit_or_shape_is_invalid(self, isin):
        assert not is_valid_isin(isin)


class TestOfx:
    def test_ofx2_positions_are_joined_to_their_securities(self):
        statement = parse_positions_ofx(_bytes(OFX2))
        assert (statement.format, statement.currency) == ("ofx2", "EUR")
        total, world = statement.positions
        assert (total.name, total.isin, total.symbol, total.quantity) == ("TotalEnergies SE", TOTAL, "TTE.PA", Decimal(30))
        assert (total.asset_class, total.unit_cost, total.price) == (AssetClass.STOCK, None, Decimal("55.20"))
        assert (world.isin, world.symbol, world.asset_class) == (WORLD, None, AssetClass.FUND)
        assert [r.reason for r in statement.rejected] == ["'XX0000000000' isn't a valid ISIN"]

    def test_ofx1_with_comma_decimals_and_a_short_position(self):
        statement = parse_positions_ofx(_bytes(OFX1))
        assert [p.quantity for p in statement.positions] == [Decimal(40), Decimal(10)]
        assert statement.positions[0].price == Decimal("61.30")
        assert [(r.index, r.reason) for r in statement.rejected] == [(3, "short positions aren't supported")]

    def test_same_security_in_two_sub_accounts_is_one_holding(self):
        (bnp,) = merge_duplicates(parse_positions_ofx(_bytes(OFX1)).positions)
        assert (bnp.name, bnp.symbol, bnp.quantity) == ("BNP Paribas", "BNP.PA", Decimal(50))

    def test_a_bank_statement_is_refused_with_a_hint(self):
        with pytest.raises(OfxError, match="bank statement, not investment positions"):
            parse_positions_ofx((Path(__file__).parent / "fixtures" / "ofx" / "bank_c_ofx2.ofx").read_bytes())


class TestCsv:
    def test_french_broker_export(self):
        statement = read_positions_csv(_bytes(CSV_FR), FR_LAYOUT)
        total, world, air = statement.positions
        assert (total.name, total.isin, total.quantity, total.unit_cost, total.price) == (
            "TotalEnergies SE", TOTAL, Decimal(30), Decimal("48.75"), Decimal("55.20"),
        )
        assert (world.quantity, world.unit_cost) == (Decimal("12.5"), Decimal("80.1234"))
        assert air.quantity == Decimal(1234)  # "1 234" with a no-break space
        assert [(r.index, r.reason) for r in statement.rejected] == [(7, "empty quantity")]

    def test_layout_is_guessed_from_the_header(self):
        draft = detect_position_layout(decode_csv(_bytes(CSV_FR)))
        assert (draft.delimiter, draft.decimal_mark, draft.skip_rows, draft.has_header) == (";", ",", 2, True)
        assert (draft.name_column, draft.isin_column, draft.quantity_column) == (0, 1, 2)
        assert (draft.unit_cost_column, draft.price_column) == (3, 4)

    def test_wrong_decimal_mark_reads_nothing(self):
        with pytest.raises(CsvError, match="No row could be read"):
            read_positions_csv(_bytes(CSV_FR), FR_LAYOUT.model_copy(update={"decimal_mark": "."}))

    def test_bad_isin_rejects_the_line(self):
        data = "Nom;ISIN;Qté;PRU\nTotal;FR0000120272;1;2\nBNP;FR0000131104;1;2\n".encode()
        layout = PositionCsvLayout(
            delimiter=";", decimal_mark=",", name_column=0, isin_column=1, quantity_column=2, unit_cost_column=3
        )
        statement = read_positions_csv(data, layout)
        assert [p.isin for p in statement.positions] == [BNP]
        assert statement.rejected[0].reason == "'FR0000120272' isn't a valid ISIN"

    def test_a_column_can_only_have_one_role(self):
        with pytest.raises(ValueError, match="one role"):
            PositionCsvLayout(delimiter=";", decimal_mark=",", name_column=0, quantity_column=1, unit_cost_column=1)


# --- Through the API ---------------------------------------------------------------------------


@pytest.fixture
def alice(api):
    user = api.create_user("alice")
    return api, user, api.act_as(user)


@pytest.fixture
def client(alice):
    return alice[2]


def _account(client, type_="pea", currency="EUR") -> int:
    response = client.post("/accounts", json={"name": "Compte titres", "type": type_, "currency": currency})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _asset(client, account: int, **fields) -> int:
    body = {"account_id": account, "asset_class": "stock", "quantity": "1", "unit_cost": "1"} | fields
    response = client.post("/assets", json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _send(client, account: int, name: str, *, step: str = "", layout=None, remove=(), data: bytes | None = None):
    form: dict = {}
    if layout is not None:
        form["csv_layout"] = layout.model_dump_json()
    if remove:
        form["remove_ids"] = [str(i) for i in remove]
    path = f"/accounts/{account}/position-imports" + (f"/{step}" if step else "")
    body = data if data is not None else _bytes(name)
    return client.post(path, data=form, files={"file": (name, body)})


def _preview(client, account: int, name: str, **kwargs) -> dict:
    response = _send(client, account, name, step="preview", **kwargs)
    assert response.status_code == 200, response.text
    return response.json()


def _confirm(client, account: int, name: str, **kwargs) -> dict:
    response = _send(client, account, name, **kwargs)
    assert response.status_code == 201, response.text
    return response.json()


def _holdings(client, account: int) -> list[dict]:
    """Everything about each holding, except the update time an import may touch."""
    rows = client.get("/assets", params={"account_id": account}).json()
    return sorted(({k: v for k, v in row.items() if k != "updated_at"} for row in rows), key=lambda r: r["id"])


def _by_isin(client, account: int) -> dict[str, dict]:
    return {row["isin"]: row for row in _holdings(client, account)}


class TestPreview:
    def test_preview_saves_nothing_and_shows_every_holding(self, client):
        account = _account(client)
        preview = _preview(client, account, CSV_FR, layout=FR_LAYOUT)
        assert (preview["added_count"], preview["changed_count"], preview["unchanged_count"]) == (3, 0, 0)
        assert preview["rejected"] == [{"reason": "Line 7: empty quantity"}]
        assert [h["status"] for h in preview["holdings"]] == ["added"] * 3
        assert _holdings(client, account) == []

    def test_changes_show_the_previous_values(self, client):
        account = _account(client)
        held = _asset(client, account, name="TotalEnergies", isin=TOTAL, quantity="20", unit_cost="45")
        holding = _preview(client, account, CSV_FR, layout=FR_LAYOUT)["holdings"][0]
        assert (holding["status"], holding["asset_id"], holding["matched_by"]) == ("changed", held, "isin")
        assert (holding["previous_quantity"], holding["quantity"]) == ("20.00000000", "30.00000000")
        assert (holding["previous_unit_cost"], holding["unit_cost"]) == ("45.0000", "48.7500")

    def test_csv_needs_a_layout(self, client):
        response = _send(client, _account(client), CSV_FR, step="preview")
        assert response.status_code == 422
        assert response.json()["detail"] == "This is a CSV file: choose how to read its columns first."

    def test_only_investment_accounts(self, client):
        response = _send(client, _account(client, "checking"), OFX2, step="preview")
        assert response.status_code == 422
        assert "PEA, brokerage, PER or crypto" in response.json()["detail"]

    def test_currency_must_match(self, client):
        response = _send(client, _account(client, currency="USD"), OFX2, step="preview")
        assert response.json()["detail"] == "The file is in EUR but the account is in USD."

    def test_isin_without_symbol_is_flagged_unpriced(self, client):
        holdings = _preview(client, _account(client), OFX2)["holdings"]
        assert {h["isin"]: h["unpriced"] for h in holdings} == {TOTAL: False, WORLD: True}


class TestMatching:
    def test_isin_then_symbol_then_exact_name(self, client):
        account = _account(client)
        by_symbol = _asset(client, account, name="Total (old name)", symbol="tte.pa")
        by_name = _asset(client, account, name="iShares Core MSCI World UCITS ETF")
        holdings = _preview(client, account, OFX2)["holdings"]
        assert [(h["asset_id"], h["matched_by"]) for h in holdings] == [(by_symbol, "symbol"), (by_name, "name")]

    def test_isin_wins_over_a_symbol_match(self, client):
        account = _account(client)
        _asset(client, account, name="Other line", symbol="TTE.PA")
        by_isin = _asset(client, account, name="TotalEnergies", isin=TOTAL)
        holding = _preview(client, account, OFX2)["holdings"][0]
        assert (holding["asset_id"], holding["matched_by"]) == (by_isin, "isin")

    def test_never_across_two_different_isins(self, client):
        account = _account(client)
        other = _asset(client, account, name="TotalEnergies SE", isin=BNP)
        preview = _preview(client, account, OFX2)
        assert preview["holdings"][0]["status"] == "added"
        assert [m["asset_id"] for m in preview["missing"]] == [other]

    def test_matching_fills_in_the_isin_and_symbol(self, client):
        account = _account(client)
        _asset(client, account, name="TotalEnergies SE")
        _confirm(client, account, OFX2)
        (total,) = [h for h in _holdings(client, account) if h["name"] == "TotalEnergies SE"]
        assert (total["isin"], total["symbol"]) == (TOTAL, "TTE.PA")


class TestSave:
    def test_french_csv_imports(self, client):
        account = _account(client)
        record = _confirm(client, account, CSV_FR, layout=FR_LAYOUT)
        assert (record["added_count"], record["rejected_count"], record["format"]) == (3, 1, "csv")
        world = _by_isin(client, account)[WORLD]
        assert (world["name"], world["quantity"], world["unit_cost"]) == ("iShares Core MSCI World", "12.50000000", "80.1234")
        assert (world["current_price"], world["price_updated_at"]) == ("98.40000000", None)

    def test_ofx_imports_with_cost_from_price_for_new_holdings(self, client):
        account = _account(client)
        preview = _preview(client, account, OFX2)
        assert [h["unit_cost_from_price"] for h in preview["holdings"]] == [True, True]
        _confirm(client, account, OFX2)
        total = _by_isin(client, account)[TOTAL]
        assert (total["quantity"], total["unit_cost"], total["asset_class"]) == ("30.00000000", "55.2000", "stock")

    def test_ofx_keeps_an_existing_unit_cost(self, client):
        account = _account(client)
        _asset(client, account, name="TotalEnergies", isin=TOTAL, quantity="30", unit_cost="41.5")
        holding = _preview(client, account, OFX2)["holdings"][0]
        assert (holding["status"], holding["unit_cost"], holding["unit_cost_from_price"]) == ("unchanged", "41.5000", False)

    def test_crypto_account_holdings_are_crypto(self, client):
        account = _account(client, "crypto")
        _confirm(client, account, OFX2)
        assert {h["asset_class"] for h in _holdings(client, account)} == {"crypto"}

    def test_same_file_twice_changes_nothing(self, client):
        account = _account(client)
        _confirm(client, account, CSV_FR, layout=FR_LAYOUT)
        before = _holdings(client, account)
        preview = _preview(client, account, CSV_FR, layout=FR_LAYOUT)
        assert (preview["added_count"], preview["changed_count"], preview["unchanged_count"]) == (0, 0, 3)
        assert preview["missing"] == []
        _confirm(client, account, CSV_FR, layout=FR_LAYOUT)
        assert _holdings(client, account) == before

    def test_same_ofx_twice_changes_nothing(self, client):
        account = _account(client)
        _confirm(client, account, OFX1)
        before = _holdings(client, account)
        assert _confirm(client, account, OFX1)["unchanged_count"] == 1
        assert _holdings(client, account) == before

    def test_a_fetched_market_price_is_kept(self, alice):
        api, _, client = alice
        account = _account(client)
        held = _asset(client, account, name="TotalEnergies", isin=TOTAL, symbol="TTE.PA")
        with api.session_factory() as db:
            asset = db.get(Asset, held)
            asset.current_price, asset.price_updated_at = Decimal("57.00"), datetime(2026, 12, 9, tzinfo=UTC).replace(tzinfo=None)
            db.commit()
        _confirm(client, account, OFX2)
        assert _by_isin(client, account)[TOTAL]["current_price"] == "57.00000000"

    def test_valuation_follows_the_holdings(self, client):
        account = _account(client)
        _confirm(client, account, OFX1)
        values = client.get("/valuations", params={"account_id": account}).json()
        assert [v["value"] for v in values] == ["3065.00"]  # 50 x 61.30


class TestMissingHoldings:
    def test_kept_unless_ticked(self, client):
        account = _account(client)
        sold = _asset(client, account, name="Sold line", isin=AIR_LIQUIDE)
        preview = _preview(client, account, OFX2)
        assert [(m["asset_id"], m["name"]) for m in preview["missing"]] == [(sold, "Sold line")]
        assert _confirm(client, account, OFX2)["removed_count"] == 0
        assert sold in [h["id"] for h in _holdings(client, account)]

    def test_removed_when_ticked(self, client):
        account = _account(client)
        sold = _asset(client, account, name="Sold line", isin=AIR_LIQUIDE)
        kept = _asset(client, account, name="Other line")
        assert _confirm(client, account, OFX2, remove=[sold])["removed_count"] == 1
        ids = [h["id"] for h in _holdings(client, account)]
        assert sold not in ids and kept in ids

    def test_a_holding_in_the_file_cant_be_removed(self, client):
        account = _account(client)
        held = _asset(client, account, name="TotalEnergies", isin=TOTAL)
        response = _send(client, account, OFX2, remove=[held])
        assert response.status_code == 422
        assert response.json()["detail"] == "Only holdings that aren't in the file can be removed."
        assert _holdings(client, account)[0]["quantity"] == "1.00000000"


class TestUndo:
    def test_restores_the_holdings_exactly(self, client):
        account = _account(client)
        _asset(client, account, name="TotalEnergies", isin=TOTAL, quantity="20", unit_cost="45")
        sold = _asset(client, account, name="Sold line", isin=AIR_LIQUIDE, quantity="7", unit_cost="120")
        before = _holdings(client, account)
        record = _confirm(client, account, OFX2, remove=[sold])
        assert _holdings(client, account) != before

        assert client.delete(f"/accounts/{account}/position-imports/{record['id']}").status_code == 204
        assert _holdings(client, account) == before
        history = client.get(f"/accounts/{account}/position-imports").json()
        assert (history[0]["undone_at"] is not None, history[0]["can_undo"]) == (True, False)

    def test_restores_edits_made_since(self, client):
        account = _account(client)
        held = _asset(client, account, name="TotalEnergies", isin=TOTAL, quantity="20", unit_cost="45")
        before = _holdings(client, account)
        record = _confirm(client, account, OFX2)
        client.put(f"/assets/{held}", json={"quantity": "99"})
        client.delete(f"/accounts/{account}/position-imports/{record['id']}")
        assert _holdings(client, account) == before

    def test_only_the_latest_import_first(self, client):
        account = _account(client)
        first = _confirm(client, account, OFX2)
        second = _confirm(client, account, OFX1)
        response = client.delete(f"/accounts/{account}/position-imports/{first['id']}")
        assert (response.status_code, response.json()["detail"]) == (409, "Undo this account's more recent import first.")
        assert client.delete(f"/accounts/{account}/position-imports/{second['id']}").status_code == 204
        assert client.delete(f"/accounts/{account}/position-imports/{first['id']}").status_code == 204
        assert _holdings(client, account) == []

    def test_not_twice_and_not_after_30_days(self, alice):
        api, _, client = alice
        account = _account(client)
        record = _confirm(client, account, OFX2)
        client.delete(f"/accounts/{account}/position-imports/{record['id']}")
        assert client.delete(f"/accounts/{account}/position-imports/{record['id']}").status_code == 409

        old = _confirm(client, account, OFX2)
        with api.session_factory() as db:
            db.get(PositionImport, old["id"]).imported_at = datetime(2026, 1, 1, tzinfo=UTC).replace(tzinfo=None)
            db.commit()
        response = client.delete(f"/accounts/{account}/position-imports/{old['id']}")
        assert (response.status_code, response.json()["detail"]) == (409, "Imports can only be undone within 30 days.")


class TestCsvLayout:
    def test_inspect_guesses_then_offers_the_layout_used_last(self, client):
        account = _account(client)
        inspection = _send(client, account, CSV_FR, step="inspect").json()
        assert (inspection["format"], inspection["saved_layout"]) == ("csv", None)
        assert inspection["detected"]["isin_column"] == 1
        assert inspection["rows"][2][:3] == ["Libellé", "Code ISIN", "Quantité"]

        _confirm(client, account, CSV_FR, layout=FR_LAYOUT)
        inspection = _send(client, account, CSV_FR, step="inspect").json()
        assert inspection["saved_layout"] == json.loads(FR_LAYOUT.model_dump_json())
        assert inspection["saved_layout_fits"] is True

    def test_inspect_splits_with_the_chosen_separator(self, client):
        account = _account(client)
        response = client.post(
            f"/accounts/{account}/position-imports/inspect",
            data={"delimiter": ","},
            files={"file": (CSV_FR, _bytes(CSV_FR))},
        )
        assert response.json()["rows"][3] == ["TotalEnergies SE;FR0000120271;30;48", "75;55", "20;1 656", "00"]

    def test_ofx_needs_no_layout(self, client):
        assert _send(client, _account(client), OFX2, step="inspect").json()["format"] == "ofx"


class TestAcrossAccounts:
    """The Import page lists every account's imports and layouts in one call."""

    def test_imports_of_every_account_newest_first(self, client):
        pea, brokerage = _account(client), _account(client, type_="brokerage")
        first = _confirm(client, pea, OFX2)
        second = _confirm(client, brokerage, CSV_FR, layout=FR_LAYOUT)

        listed = client.get("/position-imports").json()

        assert [(r["id"], r["account_id"]) for r in listed] == [(second["id"], brokerage), (first["id"], pea)]

    def test_layouts_of_every_account(self, client):
        pea, brokerage = _account(client), _account(client, type_="brokerage")
        _confirm(client, brokerage, CSV_FR, layout=FR_LAYOUT)
        _confirm(client, pea, OFX2)

        [saved] = client.get("/position-csv-layouts").json()

        assert (saved["account_id"], saved["layout"]) == (brokerage, json.loads(FR_LAYOUT.model_dump_json()))

    def test_a_layout_from_an_older_version_is_left_out(self, alice):
        api, _, client = alice
        _confirm(client, _account(client), CSV_FR, layout=FR_LAYOUT)
        with api.session_factory() as db:
            db.query(PositionCsvLayoutRow).update({"settings": {"delimiter": ";"}})
            db.commit()
        assert client.get("/position-csv-layouts").json() == []

    def test_only_your_own(self, alice):
        api, _, client = alice
        _confirm(client, _account(client), CSV_FR, layout=FR_LAYOUT)
        bob = api.act_as(api.create_user("bob"))
        assert bob.get("/position-imports").json() == []
        assert bob.get("/position-csv-layouts").json() == []


class TestLimits:
    def test_another_owner_sees_and_undoes_nothing(self, alice):
        api, _, client = alice
        account = _account(client)
        record = _confirm(client, account, OFX2)
        bob = api.act_as(api.create_user("bob"))
        assert _send(bob, account, OFX2, step="preview").status_code == 404
        assert bob.get(f"/accounts/{account}/position-imports").status_code == 404
        assert bob.delete(f"/accounts/{account}/position-imports/{record['id']}").status_code == 404

    def test_oversized_upload_is_refused(self, client):
        response = _send(client, _account(client), "huge.ofx", step="preview", data=b"OFXHEADER:100\n" + b" " * (6 << 20))
        assert response.status_code == 413

    def test_imports_are_rate_limited(self, client):
        account = _account(client)
        limiter.reset()
        limiter.enabled = True
        try:
            statuses = [_send(client, account, OFX2, step="preview").status_code for _ in range(31)]
        finally:
            limiter.enabled = False
            limiter.reset()
        assert statuses[:30] == [200] * 30
        assert statuses[30] == 429


class TestPulse:
    def test_isin_only_holding_is_unpriced(self, client):
        account = _account(client)
        _confirm(client, account, OFX2)
        items = {item["id"]: item for item in client.get("/pulse").json()["items"]}
        assert items[f"unpriced_holdings:{account}"]["params"]["count"] == 2  # neither has a market price yet
