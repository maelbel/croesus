"""Shared accounts and loans, and the household scope (#205).

Alex and Bea share a household; Carl is on the same instance, outside it. Bea has a shared and a
private account and loan; Alex has a private account of his own.
"""

import inspect
import io
import re
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pypdf import PdfReader

from app.core import household as households
from app.core.household import Scope
from app.modules.cashflow.models import Import, Transaction
from app.modules.wealth.models import (
    Account,
    AccountType,
    Asset,
    AssetClass,
    Currency,
    InvestmentOperation,
    Liability,
    LiabilityBalance,
    LiabilityType,
    OperationType,
    Valuation,
)
from app.modules.wealth.services import networth

DAY = date(2026, 1, 1)


def _account(db, owner_id, name, value, shared=False, type_=AccountType.PEA, currency=Currency.EUR) -> int:
    account = Account(user_id=owner_id, name=name, type=type_, currency=currency, shared=shared)
    db.add(account)
    db.flush()
    db.add(Valuation(user_id=owner_id, account_id=account.id, date=DAY, value=Decimal(value)))
    db.add(Asset(user_id=owner_id, account_id=account.id, name=f"{name} fund", asset_class=AssetClass.ETF,
                 quantity=Decimal(1), unit_cost=Decimal(1)))
    db.add(InvestmentOperation(user_id=owner_id, account_id=account.id, date=DAY, type=OperationType.DEPOSIT,
                               amount=Decimal(value), dedup_key=f"{name}-deposit"))
    return account.id


def _loan(db, owner_id, name, remaining, shared=False) -> int:
    loan = Liability(user_id=owner_id, name=name, type=LiabilityType.MORTGAGE, currency=Currency.EUR, shared=shared,
                     initial_amount=Decimal(remaining), remaining_amount=Decimal(remaining), start_date=date(2025, 1, 1))
    db.add(loan)
    db.flush()
    db.add(LiabilityBalance(user_id=owner_id, liability_id=loan.id, date=DAY, amount=Decimal(remaining)))
    return loan.id


@pytest.fixture
def home(h):
    alex, bea, carl = h.user("alex", "Alex"), h.user("bea", "Bea"), h.user("carl", "Carl")
    with h.db() as db:
        invite = households.create_invite(db, db.get(households.User, alex.id)).invite
        households.redeem_invite(db, invite, db.get(households.User, bea.id))
        ids = SimpleNamespace(
            alex_private=_account(db, alex.id, "Alex PEA", "1000"),
            bea_shared=_account(db, bea.id, "Bea PEA", "300", shared=True),
            bea_private=_account(db, bea.id, "Bea secret", "5000"),
            bea_loan=_loan(db, bea.id, "Bea mortgage", "200", shared=True),
            bea_private_loan=_loan(db, bea.id, "Bea private loan", "7000"),
        )
        db.add(Import(user_id=bea.id, account_id=ids.bea_shared, file_name="bea.ofx", format="ofx",
                      new_count=1, duplicate_count=0, rejected_count=0))
        db.add(Transaction(user_id=bea.id, account_id=ids.bea_shared, date=DAY, amount=Decimal(-5),
                           label="Coffee", dedup_key="coffee"))
        db.commit()
    return SimpleNamespace(h=h, alex=alex, bea=bea, carl=carl, ids=ids)


def _get(home, who, path, **params):
    return home.h.http.get(path, params=params, headers=who.headers)


def _names(response) -> list[str]:
    assert response.status_code == 200, response.text
    return sorted(item["name"] for item in response.json())


class TestPrivateStaysPrivate:
    def test_lists_show_others_shared_items_only_in_household_scope(self, home):
        assert _names(_get(home, home.alex, "/accounts")) == ["Alex PEA"]
        assert _names(_get(home, home.alex, "/accounts", scope="household")) == ["Alex PEA", "Bea PEA"]
        assert _names(_get(home, home.alex, "/liabilities", scope="household")) == ["Bea mortgage"]
        assert _names(_get(home, home.alex, "/assets", scope="household")) == ["Alex PEA fund", "Bea PEA fund"]
        values = _get(home, home.alex, "/valuations", scope="household").json()
        assert sorted(v["account_id"] for v in values) == sorted([home.ids.alex_private, home.ids.bea_shared])

    def test_a_shared_item_says_who_owns_it_and_is_read_only(self, home):
        shared = next(a for a in _get(home, home.alex, "/accounts", scope="household").json() if a["name"] == "Bea PEA")
        assert (shared["shared"], shared["owner"], shared["read_only"]) == (True, {"id": home.bea.id, "name": "Bea"}, True)
        mine = _get(home, home.bea, "/accounts").json()
        assert all(a["owner"] is None and not a["read_only"] for a in mine)

    @pytest.mark.parametrize("path", [
        "/accounts/{bea_private}",
        "/liabilities/{bea_private_loan}/balances",
        "/accounts/{bea_private}/operations",
        "/accounts/{bea_private}/income-costs",
    ])
    def test_a_private_item_is_not_found_by_id(self, home, path):
        assert _get(home, home.alex, path.format(**vars(home.ids))).status_code == 404

    @pytest.mark.parametrize("path", [
        "/accounts/{bea_shared}",
        "/liabilities/{bea_loan}/balances",
        "/accounts/{bea_shared}/operations",
        "/accounts/{bea_shared}/income-costs",
    ])
    def test_a_shared_item_opens_by_id(self, home, path):
        assert _get(home, home.alex, path.format(**vars(home.ids))).status_code == 200

    def test_someone_outside_the_household_sees_nothing(self, home):
        assert _names(_get(home, home.carl, "/accounts", scope="household")) == []
        assert _get(home, home.carl, f"/accounts/{home.ids.bea_shared}").status_code == 404
        assert _get(home, home.carl, "/dashboard/net-worth", scope="household").json()["total_assets"] == 0

    def test_a_shared_accounts_imports_and_transactions_stay_its_owners(self, home):
        shared = home.ids.bea_shared
        assert _get(home, home.alex, f"/accounts/{shared}/operation-imports").status_code == 404
        assert _get(home, home.alex, "/cashflow/imports").json() == []
        assert _get(home, home.alex, "/cashflow/transactions").json() == []


class TestReadOnly:
    def test_another_members_shared_items_cant_be_changed(self, home):
        http, alex, ids = home.h.http, home.alex, home.ids
        with home.h.db() as db:
            valuation = db.query(Valuation).filter(Valuation.account_id == ids.bea_shared).one().id
            asset = db.query(Asset).filter(Asset.account_id == ids.bea_shared).one().id
        attempts = [
            http.patch(f"/accounts/{ids.bea_shared}", json={"name": "Mine now"}, headers=alex.headers),
            http.delete(f"/accounts/{ids.bea_shared}", headers=alex.headers),
            http.patch(f"/liabilities/{ids.bea_loan}", json={"name": "Mine now"}, headers=alex.headers),
            http.delete(f"/liabilities/{ids.bea_loan}", headers=alex.headers),
            http.post("/valuations", json={"account_id": ids.bea_shared, "date": "2026-02-01", "value": "1"}, headers=alex.headers),
            http.patch(f"/valuations/{valuation}", json={"value": "1"}, headers=alex.headers),
            http.delete(f"/valuations/{valuation}", headers=alex.headers),
            http.post("/assets", json={"account_id": ids.bea_shared, "name": "X", "asset_class": "etf", "quantity": "1",
                                       "unit_cost": "1"}, headers=alex.headers),
            http.delete(f"/assets/{asset}", headers=alex.headers),
            http.post(f"/liabilities/{ids.bea_loan}/balances", json={"date": "2026-02-01", "amount": "1"}, headers=alex.headers),
            http.post(f"/accounts/{ids.bea_shared}/derived-holdings", headers=alex.headers),
        ]
        assert [r.status_code for r in attempts] == [404] * len(attempts)
        assert _names(_get(home, home.bea, "/accounts")) == ["Bea PEA", "Bea secret"]


class TestTotals:
    def test_mine_is_what_you_own_household_adds_what_others_share(self, home):
        mine = _get(home, home.alex, "/dashboard/net-worth", currency="EUR").json()
        household = _get(home, home.alex, "/dashboard/net-worth", currency="EUR", scope="household").json()
        assert (mine["total_assets"], mine["total_liabilities"]) == (1000, 0)
        assert (household["total_assets"], household["total_liabilities"], household["net_worth"]) == (1300, 200, 1100)
        history = _get(home, home.alex, "/dashboard/net-worth/history", currency="EUR", scope="household").json()
        assert history[-1]["net_worth"] == 1100

    def test_others_accounts_are_converted_into_the_viewers_currency(self, home, monkeypatch):
        with home.h.db() as db:
            _account(db, home.bea.id, "Bea dollars", "100", shared=True, currency=Currency.USD)
            db.commit()
        monkeypatch.setattr(networth.fx, "get_rate", lambda db, base, quote, *a, **k: Decimal("0.5") if base != quote else Decimal(1))

        household = _get(home, home.alex, "/dashboard/net-worth", currency="EUR", scope="household").json()

        assert household["total_assets"] == 1350

    def test_without_a_household_household_scope_is_mine(self, home):
        assert _get(home, home.carl, "/accounts", scope="household").json() == _get(home, home.carl, "/accounts").json()


class TestRemoval:
    def test_removing_a_member_stops_sharing_both_ways_and_rejoining_restores_it(self, home):
        with home.h.db() as db:
            alex_shared = _account(db, home.alex.id, "Alex shared", "10", shared=True)
            db.commit()
        http = home.h.http
        assert http.delete(f"/household/members/{home.bea.id}", headers=home.alex.headers).status_code == 204

        assert _names(_get(home, home.alex, "/accounts", scope="household")) == ["Alex PEA", "Alex shared"]
        assert "Alex shared" not in _names(_get(home, home.bea, "/accounts", scope="household"))
        assert _get(home, home.alex, f"/accounts/{home.ids.bea_shared}").status_code == 404
        assert _get(home, home.bea, f"/accounts/{alex_shared}").status_code == 404

        token = http.post("/household/invites", headers=home.alex.headers).json()["token"]
        http.post("/household/join/existing", json={"token": token}, headers=home.bea.headers)
        assert "Bea PEA" in _names(_get(home, home.alex, "/accounts", scope="household"))


class TestInsights:
    def test_household_scope_adds_shared_investments_with_their_owners_contributions(self, home):
        mine = _get(home, home.alex, "/insights").json()
        household = _get(home, home.alex, "/insights", scope="household").json()

        assert [a["account_name"] for a in mine["investments"]["accounts"]] == ["Alex PEA"]
        by_name = {a["account_name"]: a for a in household["investments"]["accounts"]}
        assert sorted(by_name) == ["Alex PEA", "Bea PEA"]
        assert by_name["Bea PEA"]["paid_in"] == "300.00"  # Bea's own deposit, read from her ledger

    def test_per_person_sections_are_null_in_household_scope(self, home):
        household = _get(home, home.alex, "/insights", scope="household").json()
        mine = _get(home, home.alex, "/insights").json()
        assert (household["ceilings"], household["wrappers"]) == (None, None)
        assert mine["ceilings"] is not None and mine["wrappers"] is not None
        assert all(c["app"] == "insights" for c in household["checks"])
        assert not {c["kind"] for c in household["checks"]} & {"ceiling_near", "ceiling_reached", "emergency_fund_large",
                                                              "wrapper_unused"}

    def test_benchmark_compares_the_households_investments(self, home):
        accounts = _get(home, home.alex, "/insights/benchmark", scope="household").json()["accounts"]
        assert sorted(a["account_name"] for a in accounts) == ["Alex PEA", "Bea PEA"]


class TestReport:
    """The PDF net worth report (#175): Household adds what the others share, never their private items."""

    @staticmethod
    def _text(home, who, **params) -> str:
        response = _get(home, who, "/export/report.pdf", **params)
        assert response.status_code == 200
        return " ".join(page.extract_text() for page in PdfReader(io.BytesIO(response.content)).pages)

    def test_household_adds_shared_accounts_and_loans_only(self, home):
        household = self._text(home, home.alex, scope="household")
        assert "Bea PEA" in household and "Bea mortgage" in household
        assert "Bea secret" not in household and "Bea private loan" not in household
        mine = self._text(home, home.alex)
        assert "Alex PEA" in mine and "Bea" not in mine

    def test_someone_outside_the_household_gets_their_own(self, home):
        assert "Bea" not in self._text(home, home.carl, scope="household")


# Every read route that lets another member's shared data through (#205), each covered above. A new
# route using readable()/get_readable_or_404() fails here until it gets a test in this module.
COVERED_READABLE_ROUTES = {
    ("GET", "/accounts"), ("GET", "/accounts/{item_id}"),
    ("GET", "/liabilities"), ("GET", "/liabilities/{liability_id}/balances"),
    ("GET", "/valuations"),
    ("GET", "/assets"),
    ("GET", "/accounts/{account_id}/operations"), ("GET", "/accounts/{account_id}/income-costs"),
    ("GET", "/dashboard/net-worth"), ("GET", "/dashboard/net-worth/history"),
    ("GET", "/insights"), ("GET", "/insights/benchmark"),
    ("GET", "/export/report.pdf"),
}


def _reads_shared_data(endpoint) -> bool:
    """Whether a route can return another member's shared data: a CRUD route made with shared_via,
    or a route that calls readable()/get_readable_or_404() or takes a household scope."""
    free = endpoint.__code__.co_freevars
    if "shared_via" in free:
        return endpoint.__closure__[free.index("shared_via")].cell_contents is not None
    if any(param.annotation is Scope for param in inspect.signature(endpoint).parameters.values()):
        return True
    return re.search(r"(?<![\w])readable\(|get_readable_or_404\(|read_only=True", inspect.getsource(endpoint)) is not None


def test_every_route_reading_shared_data_is_covered():
    from fastapi.routing import APIRoute

    from app.main import app

    def api_routes(routes, prefix=""):
        # FastAPI wraps each included router; its routes are on the original router.
        for route in routes:
            if isinstance(route, APIRoute):
                yield prefix + route.path, route
            elif hasattr(route, "original_router"):
                yield from api_routes(route.original_router.routes, prefix + route.include_context.prefix)

    found = {
        (method, path)
        for path, route in api_routes(app.routes)
        if _reads_shared_data(route.endpoint)
        for method in route.methods
    }
    assert found == COVERED_READABLE_ROUTES, (found - COVERED_READABLE_ROUTES, COVERED_READABLE_ROUTES - found)
