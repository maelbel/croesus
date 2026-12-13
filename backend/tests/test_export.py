"""Getting your data out (#175): the CSV export holds every table and only your own rows, its text
can't run as a formula, its valuations read back into the spreadsheet import, and the PDF report.

Every figure and name here is synthetic.
"""

import csv
import io
import json
import zipfile
from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from pypdf import PdfReader
from reportlab.pdfbase.ttfonts import TTFontFile

from app.core import household as households
from app.core.database import Base
from app.core.rate_limit import limiter
from app.core.users import User
from app.modules.budget.models import Envelope, MonthPlan
from app.modules.cashflow.models import (
    Category,
    Import,
    Payee,
    PayeeAlias,
    Recurring,
    RecurringInterval,
    RecurringKind,
    RecurringStatus,
    Rule,
    Transaction,
    TransactionSplit,
)
from app.modules.cashflow.models.rule import LabelOperator
from app.modules.export.csv_export import README
from app.modules.export.report.figures import HistoryPoint, month_ends
from app.modules.export.report.pdf import _FONTS
from app.modules.export.report.text import STRINGS, Lang, Words
from app.modules.export.tables import LEFT_OUT, TABLES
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
    OperationImport,
    OperationType,
    PositionImport,
    Valuation,
    ValuationImport,
)
from app.modules.wealth.models.valuation import LEDGER_VALUATION_NOTE
from app.modules.wealth.services import fx
from app.platform.links import Link, LinkOrigin

TODAY = datetime.now(UTC).date()


def _fill(db, user_id: int, tag: str) -> dict[str, set[int]]:
    """One row in every exported table, each name holding `tag`. Returns the ids by file."""
    account = Account(user_id=user_id, name=f"{tag} Savings", type=AccountType.REGULATED_SAVINGS,
                      currency=Currency.EUR, institution=f"{tag} Bank", shared=True)
    loan = Liability(user_id=user_id, name=f"{tag} Mortgage", type=LiabilityType.MORTGAGE, currency=Currency.EUR,
                     initial_amount=Decimal(1000), remaining_amount=Decimal(800), shared=True)
    category = Category(user_id=user_id, name=f"{tag} Food")
    payee = Payee(user_id=user_id, name=f"{tag} Grocer", key=f"{tag.lower()} grocer")
    envelope = Envelope(user_id=user_id, name=f"{tag} Holidays")
    db.add_all([account, loan, category, payee, envelope])
    db.flush()
    bank_import = Import(user_id=user_id, account_id=account.id, file_name=f"{tag}.csv", format="csv", new_count=1,
                         duplicate_count=0, rejected_count=0)
    operation_import = OperationImport(user_id=user_id, account_id=account.id, file_name=f"{tag}-ops.csv",
                                       format="csv", new_count=1, duplicate_count=0, rejected_count=0)
    asset = Asset(user_id=user_id, account_id=account.id, name=f"{tag} World ETF", asset_class=AssetClass.ETF,
                  quantity=Decimal(3), unit_cost=Decimal(100))
    db.add_all([bank_import, operation_import, asset])
    db.flush()
    transaction = Transaction(user_id=user_id, account_id=account.id, date=date(2026, 1, 5), amount=Decimal("-42.10"),
                              label=f"{tag} CARD", label_clean=f"{tag} card", category_id=category.id,
                              payee_id=payee.id, import_id=bank_import.id)
    db.add(transaction)
    db.flush()
    rows = [
        Valuation(user_id=user_id, account_id=account.id, date=date(2026, 1, 31), value=Decimal("1000.00")),
        InvestmentOperation(user_id=user_id, account_id=account.id, date=date(2026, 1, 6), type=OperationType.BUY,
                            asset_id=asset.id, name=f"{tag} World ETF", amount=Decimal(-300), dedup_key=f"{tag}-1",
                            import_id=operation_import.id),
        LiabilityBalance(user_id=user_id, liability_id=loan.id, date=date(2026, 1, 1), amount=Decimal(800)),
        TransactionSplit(user_id=user_id, transaction_id=transaction.id, category_id=category.id,
                         amount=Decimal("-42.10")),
        PayeeAlias(user_id=user_id, key=f"{tag.lower()} grocer ltd", payee_id=payee.id),
        Rule(user_id=user_id, label_operator=LabelOperator.CONTAINS, label_value=f"{tag} CARD",
             category_id=category.id),
        Recurring(user_id=user_id, account_id=account.id, payee_id=payee.id, kind=RecurringKind.EXPENSE,
                  status=RecurringStatus.CONFIRMED, interval=RecurringInterval.MONTHLY, anchor_day=5,
                  amount=Decimal("42.10"), start_date=date(2026, 1, 1)),
        MonthPlan(user_id=user_id, envelope_id=envelope.id, month=date(2026, 1, 1), planned=Decimal(50)),
        Link(user_id=user_id, source_type="transaction", source_id=transaction.id, target_type="account",
             target_id=account.id, kind="contribution", origin=LinkOrigin.USER),
        PositionImport(user_id=user_id, account_id=account.id, file_name=f"{tag}-positions.csv", format="csv",
                       added_count=1, changed_count=0, removed_count=0, unchanged_count=0, rejected_count=0,
                       before={}),
        ValuationImport(user_id=user_id, file_name=f"{tag}-history.csv", format="csv", account_ids=[account.id],
                        added_count=1, changed_count=0, unchanged_count=0, skipped_count=0, rejected_count=0,
                        before={}),
    ]
    db.add_all(rows)
    db.commit()
    ids: dict[str, set[int]] = {}
    for row in [account, loan, category, payee, envelope, bank_import, operation_import, asset, transaction, *rows]:
        table = next(t for t in TABLES if isinstance(row, t.model))
        ids.setdefault(table.file, set()).add(row.id)
    return ids


def _files(response) -> dict[str, list[dict[str, str]]]:
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    return {
        name: list(csv.DictReader(io.StringIO(archive.read(name).decode("utf-8-sig"))))
        for name in archive.namelist() if name.endswith(".csv")
    }


@pytest.fixture
def you(api):
    user = api.create_user("you")
    return SimpleNamespace(api=api, user=user, client=api.act_as(user))


# --- Export everything


class TestEveryTable:
    def test_every_table_holding_a_users_rows_is_exported_or_left_out(self):
        owned = {t.name for t in Base.metadata.sorted_tables if "user_id" in t.c and t.name != "users"}
        exported = {table.table_name for table in TABLES}
        assert not exported & LEFT_OUT.keys()
        assert owned == exported | LEFT_OUT.keys()

    def test_the_zip_holds_a_file_per_table_and_a_readme(self, you):
        response = you.client.get("/export/data.zip")
        assert response.status_code == 200
        names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
        assert sorted(names) == sorted([README, *(table.file for table in TABLES)])

    def test_each_file_has_its_documented_columns(self, you):
        archive = zipfile.ZipFile(io.BytesIO(you.client.get("/export/data.zip").content))
        readme = archive.read(README).decode()
        for table in TABLES:
            header = archive.read(table.file).decode("utf-8-sig").splitlines()[0]
            assert header == ",".join(column.name for column in table.columns)
            assert f"### {table.file}" in readme
            for column in table.columns:
                assert f"| `{column.name}` |" in readme
        for name in LEFT_OUT:
            assert f"`{name}`" in readme

    def test_every_table_comes_out_filled(self, you):
        with you.api.session_factory() as db:
            ids = _fill(db, you.user.id, "Mine")
        files = _files(you.client.get("/export/data.zip"))
        for table in TABLES:
            assert {int(row["id"]) for row in files[table.file]} == ids[table.file], table.file


class TestOnlyYourRows:
    def test_another_users_rows_are_never_in_it(self, you):
        other = you.api.create_user("someone")
        with you.api.session_factory() as db:
            mine = _fill(db, you.user.id, "Mine")
            _fill(db, other.id, "Theirs")
        response = you.client.get("/export/data.zip")
        archive = zipfile.ZipFile(io.BytesIO(response.content))
        for name in archive.namelist():
            assert "Theirs" not in archive.read(name).decode("utf-8-sig"), name
        files = _files(response)
        for table in TABLES:
            assert {int(row["id"]) for row in files[table.file]} == mine[table.file], table.file

    @pytest.fixture
    def home(self, h):
        alex, bea = h.user("alex", "Alex"), h.user("bea", "Bea")
        with h.db() as db:
            invite = households.create_invite(db, db.get(User, alex.id)).invite
            households.redeem_invite(db, invite, db.get(User, bea.id))
            _fill(db, alex.id, "Alex")
            _fill(db, bea.id, "Bea")  # Bea's account and loan are shared with the household
        return SimpleNamespace(h=h, alex=alex, bea=bea)

    def test_a_members_export_holds_none_of_another_members_shared_items(self, home):
        # Alex reads Bea's shared account in the Household view...
        listed = home.h.http.get("/accounts", params={"scope": "household"}, headers=home.alex.headers).json()
        assert "Bea Savings" in [a["name"] for a in listed]
        # ...but it, its valuations and holdings, and her shared loan aren't Alex's to export.
        response = home.h.http.get("/export/data.zip", headers=home.alex.headers)
        files = _files(response)
        archive = zipfile.ZipFile(io.BytesIO(response.content))
        assert all("Bea" not in archive.read(name).decode("utf-8-sig") for name in archive.namelist())
        assert [a["name"] for a in files["accounts.csv"]] == ["Alex Savings"]
        assert files["accounts.csv"][0]["shared"] == "true"
        assert [loan["name"] for loan in files["loans.csv"]] == ["Alex Mortgage"]
        assert [v["account"] for v in files["valuations.csv"]] == ["Alex Savings"]
        assert [holding["name"] for holding in files["holdings.csv"]] == ["Alex World ETF"]

    def test_it_needs_a_login(self, home):
        assert home.h.http.get("/export/data.zip").status_code == 401
        assert home.h.http.get("/export/report.pdf").status_code == 401


class TestFormat:
    @pytest.fixture
    def exported(self, you):
        with you.api.session_factory() as db:
            account = Account(user_id=you.user.id, name='=HYPERLINK("http://evil.example","click")',
                              type=AccountType.CHECKING, currency=Currency.EUR, notes="@home", shared=False)
            payee = Payee(user_id=you.user.id, name="-Fees", key="fees")
            db.add_all([account, payee])
            db.flush()
            db.add_all([
                Transaction(user_id=you.user.id, account_id=account.id, date=date(2026, 3, 1), amount=Decimal("-12.50"),
                            label="+33 612 call", label_clean="\tTabbed", note="Groceries, weekly", payee_id=payee.id),
                Valuation(user_id=you.user.id, account_id=account.id, date=date(2026, 3, 1), value=Decimal("1234.5"),
                          created_at=datetime(2026, 3, 2, 9, 30, 15, 123456, tzinfo=UTC).replace(tzinfo=None)),
            ])
            db.commit()
        return you.client.get("/export/data.zip")

    def test_text_that_starts_like_a_formula_is_exported_safely(self, exported):
        files = _files(exported)
        account = files["accounts.csv"][0]
        assert account["name"] == '\'=HYPERLINK("http://evil.example","click")'
        assert account["notes"] == "'@home"
        transaction = files["transactions.csv"][0]
        assert (transaction["label"], transaction["label_clean"], transaction["payee"]) == (
            "'+33 612 call", "'\tTabbed", "'-Fees")
        assert transaction["account"] == account["name"]
        # A negative amount is a number, not text: it keeps its sign and gets no quote.
        assert transaction["amount"] == "-12.50"
        assert transaction["note"] == "Groceries, weekly"

    def test_utf8_with_a_bom_crlf_dot_decimals_iso_dates(self, exported):
        raw = zipfile.ZipFile(io.BytesIO(exported.content)).read("valuations.csv")
        assert raw.startswith(b"\xef\xbb\xbf")
        lines = raw.decode("utf-8-sig").split("\r\n")
        assert lines[0].startswith("date,account,value,currency,")
        row = next(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        assert (row["date"], row["value"], row["fully_priced"], row["created_at"], row["note"]) == (
            "2026-03-01", "1234.50", "true", "2026-03-02T09:30:15Z", "")

    def test_the_download_headers(self, exported):
        assert exported.headers["content-type"] == "application/zip"
        assert exported.headers["content-disposition"] == f'attachment; filename="croesus-export-{TODAY}.zip"'
        assert exported.headers["cache-control"] == "no-store"


class TestReadBackBySpreadsheetImport:
    def test_valuations_csv_is_guessed_and_reads_back_unchanged(self, you):
        with you.api.session_factory() as db:
            ids = {}
            for name, value in (("Livret A", "1000.00"), ("PEA, Bourse", "25000.55")):
                account = Account(user_id=you.user.id, name=name, type=AccountType.REGULATED_SAVINGS,
                                  currency=Currency.EUR)
                db.add(account)
                db.flush()
                ids[name] = account.id
                db.add_all([
                    Valuation(user_id=you.user.id, account_id=account.id, date=date(2025, 12, 31), value=Decimal(value)),
                    Valuation(user_id=you.user.id, account_id=account.id, date=date(2026, 1, 31),
                              value=Decimal(value) + 10),
                ])
            # A value Croesus calculated comes back as itself, and stays calculated.
            db.add(Valuation(user_id=you.user.id, account_id=ids["Livret A"], date=date(2026, 2, 10),
                             value=Decimal("990.00"), note=LEDGER_VALUATION_NOTE))
            db.commit()
        archive = zipfile.ZipFile(io.BytesIO(you.client.get("/export/data.zip").content))
        valuations = archive.read("valuations.csv")

        inspected = you.client.post("/valuation-imports/inspect", files={"file": ("valuations.csv", valuations)})
        detected = inspected.json()["detected"]
        assert detected == detected | {
            "shape": "rows", "delimiter": ",", "decimal_mark": ".", "date_format": "yyyy-mm-dd", "has_header": True,
            "skip_rows": 0, "date_column": 0, "account_column": 1, "value_column": 2, "currency_column": 3,
        }
        layout = {key: value for key, value in detected.items() if value is not None} | {"accounts": ids}
        preview = you.client.post("/valuation-imports/preview", data={"layout": json.dumps(layout)},
                                  files={"file": ("valuations.csv", valuations)}).json()
        assert preview["unmapped"] == []
        assert (preview["unchanged_count"], preview["added_count"], preview["changed_count"],
                preview["rejected_count"]) == (5, 0, 0, 0)


def test_the_export_is_rate_limited(you):
    limiter.enabled = True
    limiter.reset()
    try:
        codes = [you.client.get("/export/report.pdf").status_code for _ in range(11)]
    finally:
        limiter.enabled = False
    assert codes[:10] == [200] * 10
    assert codes[-1] == 429


# --- The PDF report


def _pdf(client, **params) -> tuple[list[str], object]:
    response = client.get("/export/report.pdf", params=params)
    assert response.status_code == 200, response.text
    return _pages(response.content), response


def _pages(content: bytes) -> list[str]:
    """Each page's text, a no-break space read as a space."""
    return [page.extract_text().replace("\xa0", " ") for page in PdfReader(io.BytesIO(content)).pages]


@pytest.fixture
def wealthy(you):
    """Two accounts with a year and a half of history, and a loan."""
    with you.api.session_factory() as db:
        db.get(User, you.user.id).display_name = "Alex Martin"
        savings = Account(user_id=you.user.id, name="Livret A", type=AccountType.REGULATED_SAVINGS,
                          currency=Currency.EUR, institution="Caisse")
        pea = Account(user_id=you.user.id, name="PEA", type=AccountType.PEA, currency=Currency.EUR)
        db.add_all([savings, pea])
        db.flush()
        for month, (saved, invested) in enumerate([(1000, 2000), (1500, 2500), (2000, 3500)]):
            day = date(2025 + (month * 9 + 5) // 12, (month * 9 + 5) % 12 + 1, 1)
            db.add_all([
                Valuation(user_id=you.user.id, account_id=savings.id, date=day, value=Decimal(saved)),
                Valuation(user_id=you.user.id, account_id=pea.id, date=day, value=Decimal(invested)),
            ])
        db.commit()
    return you


def _add_loan(you, currency=Currency.EUR):
    with you.api.session_factory() as db:
        loan = Liability(user_id=you.user.id, name="Car loan", type=LiabilityType.CONSUMER_LOAN, currency=currency,
                         initial_amount=Decimal(3000), remaining_amount=Decimal(1200), monthly_payment=Decimal(150),
                         interest_rate=Decimal("3.25"), start_date=date(2024, 1, 1), end_date=date(2027, 6, 1))
        db.add(loan)
        db.flush()
        db.add_all([LiabilityBalance(user_id=you.user.id, liability_id=loan.id, date=date(2025, 6, 1),
                                     amount=Decimal(2000)),
                    LiabilityBalance(user_id=you.user.id, liability_id=loan.id, date=date(2026, 6, 1),
                                     amount=Decimal(1200))])
        db.commit()


class TestReport:
    def test_mine_cover_totals_and_three_pages_without_loans(self, wealthy):
        pages, response = _pdf(wealthy.client)
        assert len(pages) == 3
        assert "Net worth report" in pages[0]
        assert "Alex Martin" in pages[0]
        assert "Household" not in pages[0]
        assert "€5,500.00" in pages[0]  # net worth: 2,000 + 3,500
        assert "Breakdown by account type" in pages[1]
        assert "Livret A" in pages[1] and "PEA" in pages[1]
        assert "History" in pages[2]
        assert "Page 1 of 3" in pages[0]
        assert response.headers["content-disposition"] == f'attachment; filename="croesus-net-worth-{TODAY}.pdf"'
        assert response.headers["cache-control"] == "no-store"

    def test_the_totals_are_the_dashboards(self, wealthy):
        _add_loan(wealthy)
        dashboard = wealthy.client.get("/dashboard/net-worth").json()
        pages, _ = _pdf(wealthy.client)
        words = Words(Lang.EN)
        for key in ("net_worth", "total_assets", "total_liabilities"):
            assert words.money(Decimal(str(dashboard[key])), "EUR") in pages[0], key

    def test_a_loans_page_with_loans(self, wealthy):
        _add_loan(wealthy)
        pages, _ = _pdf(wealthy.client)
        assert len(pages) == 4
        assert "Car loan" in pages[3] and "Consumer loan" in pages[3] and "3.25%" in pages[3]
        assert "Remaining balance over time" in pages[3]

    def test_in_french(self, wealthy):
        _add_loan(wealthy)
        pages, _ = _pdf(wealthy.client, lang="fr")
        assert "Bilan patrimonial" in pages[0]
        assert "4 300,00 €" in pages[0]  # 5,500 - 1,200
        assert "Épargne réglementée" in pages[1]
        assert "Page 1 sur 4" in pages[0]
        assert "3,25 %" in pages[3]

    def test_without_charts_each_chart_is_a_table(self, wealthy):
        _add_loan(wealthy)
        with_charts, _ = _pdf(wealthy.client)
        without, _ = _pdf(wealthy.client, charts="false")
        assert "Last 12 months" in without[2] and "Last 12 months" not in with_charts[2]
        assert "Remaining balance over time" not in without[3]
        assert "Share" in without[1]

    def test_a_partial_total_is_flagged(self, wealthy, monkeypatch):
        monkeypatch.setattr(fx, "_fetch_rates_from", lambda *_: (_ for _ in ()).throw(ConnectionError("offline")))
        with wealthy.api.session_factory() as db:
            account = Account(user_id=wealthy.user.id, name="Zurich savings", type=AccountType.OTHER,
                              currency=Currency.CHF)
            db.add(account)
            db.flush()
            db.add(Valuation(user_id=wealthy.user.id, account_id=account.id, date=date(2026, 1, 1), value=Decimal(900)))
            db.commit()
        pages, _ = _pdf(wealthy.client)
        assert "Left out of the totals, no exchange rate: Zurich savings (CHF)." in pages[0].replace("\n", " ")
        assert "€5,500.00" in pages[0]

    def test_an_empty_report(self, you):
        pages, _ = _pdf(you.client, charts="false")
        assert len(pages) == 3
        assert "No values recorded yet." in pages[2]

    def test_household_without_one_is_mine(self, wealthy):
        pages, response = _pdf(wealthy.client, scope="household")
        assert "Household" not in pages[0]
        assert response.headers["content-disposition"] == f'attachment; filename="croesus-net-worth-{TODAY}.pdf"'

    def test_household_says_so_on_its_cover_and_counts_shared_items(self, h):
        alex, bea = h.user("alex", "Alex"), h.user("bea", "Bea")
        with h.db() as db:
            invite = households.create_invite(db, db.get(User, alex.id)).invite
            households.redeem_invite(db, invite, db.get(User, bea.id))
            membership = households.membership_of(db, alex.id)
            db.get(households.Household, membership.household_id).name = "Martin"
            for owner, name, value, shared in ((alex.id, "Alex savings", 1000, False),
                                               (bea.id, "Bea brokerage", 4000, True),
                                               (bea.id, "Bea private", 9000, False)):
                account = Account(user_id=owner, name=name, type=AccountType.BROKERAGE, currency=Currency.EUR,
                                  shared=shared)
                db.add(account)
                db.flush()
                db.add(Valuation(user_id=owner, account_id=account.id, date=date(2026, 1, 1), value=Decimal(value)))
            db.commit()
        response = h.http.get("/export/report.pdf", params={"scope": "household"}, headers=alex.headers)
        pages = _pages(response.content)
        assert "Household “Martin” — Alex, Bea" in pages[0]
        assert "Includes what each member shares with the household." in pages[0]
        assert "€5,000.00" in pages[0]
        assert "Bea brokerage" in pages[1] and "Bea private" not in pages[1]
        assert "Owner" in pages[1]
        assert response.headers["content-disposition"] == (
            f'attachment; filename="croesus-net-worth-household-{TODAY}.pdf"')

        mine = h.http.get("/export/report.pdf", headers=alex.headers)
        mine_pages = _pages(mine.content)
        assert "Bea brokerage" not in mine_pages[1]
        assert "€1,000.00" in mine_pages[0]


class TestWords:
    def test_every_character_is_in_the_embedded_font(self):
        font = TTFontFile(str(_FONTS / "Manrope-Regular.ttf")).charToGlyph
        words = Words(Lang.FR)
        samples = [words.money(Decimal("-1234.5"), "EUR"), words.percent(Decimal("0.071"), signed=True),
                   words.date(date(2026, 8, 1)), words.month(date(2026, 2, 1))]
        text = "".join([*samples, *(s for strings in STRINGS.values() for s in strings.values()), "—"])
        assert {ch for ch in text if ord(ch) not in font} == set()

    @pytest.mark.parametrize(("lang", "expected"), [
        (Lang.EN, ("€1,234.50", "-$12.00", "CHF\xa01,000.00", "+7.1%", "1 August 2026")),
        (Lang.FR, ("1\xa0234,50\xa0€", "-12,00\xa0$", "1\xa0000,00\xa0CHF", "+7,1\xa0%", "1er août 2026")),
    ])
    def test_formats(self, lang, expected):
        words = Words(lang)
        assert (words.money(Decimal("1234.5"), "EUR"), words.money(Decimal(-12), "USD"),
                words.money(Decimal(1000), "CHF"), words.percent(Decimal("0.071"), signed=True),
                words.date(date(2026, 8, 1))) == expected


def test_month_ends_carry_the_latest_point_forward():
    def point(day, value):
        return HistoryPoint(day, Decimal(value), Decimal(0), Decimal(value))

    points = [point(date(2026, 1, 10), 100), point(date(2026, 1, 20), 110), point(date(2026, 3, 5), 130)]
    ends = month_ends(points, date(2026, 4, 12))
    assert [(p.date, p.net_worth) for p in ends] == [
        (date(2026, 1, 31), 110), (date(2026, 2, 28), 110), (date(2026, 3, 31), 130), (date(2026, 4, 12), 130),
    ]
    assert month_ends([], date(2026, 4, 12)) == []
