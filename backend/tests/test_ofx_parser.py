"""OFX / QFX parsing against the synthetic bank fixtures (see tests/fixtures/ofx/README.md), plus
hostile and malformed input."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.modules.cashflow.services.ofx import (
    MAX_FILE_BYTES,
    MAX_TRANSACTIONS,
    OfxError,
    parse_ofx,
)

FIXTURES = Path(__file__).parent / "fixtures" / "ofx"
REAL_EXPORTS = sorted((FIXTURES / "real").glob("*.ofx")) + sorted((FIXTURES / "real").glob("*.qfx"))

OFX1_HEADER = b"OFXHEADER:100\nDATA:OFXSGML\nVERSION:102\nCHARSET:NONE\n\n"


def _fixture(name: str):
    return parse_ofx((FIXTURES / name).read_bytes())


def _ofx1(statements: str, header: bytes = OFX1_HEADER) -> bytes:
    return header + f"<OFX><BANKMSGSRSV1>{statements}</BANKMSGSRSV1></OFX>".encode()


def _stmt(transactions: str, currency: str = "EUR") -> str:
    return (
        f"<STMTTRNRS><STMTRS><CURDEF>{currency}<BANKTRANLIST>{transactions}</BANKTRANLIST>"
        "</STMTRS></STMTTRNRS>"
    )


def _trn(amount: str = "-1.00", posted: str = "20260101", name: str = "SHOP", fitid: str = "") -> str:
    fitid_tag = f"<FITID>{fitid}" if fitid else ""
    return f"<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>{posted}<TRNAMT>{amount}{fitid_tag}<NAME>{name}</STMTTRN>"


class TestFixtures:
    def test_ofx1_sgml_windows_1252(self):
        statement = _fixture("bank_a_ofx1_cp1252.ofx")

        assert statement.format == "ofx1"
        assert statement.currency == "EUR"
        assert [t.fitid for t in statement.transactions] == [
            "A20260301001",
            "A20260302001",
            "A20260303001",
            "A20260305001",
        ]
        first, second = statement.transactions[:2]
        assert first.date == date(2026, 3, 1)  # "20260301000000[+1:CET]"
        assert first.amount == Decimal("-42.50")
        assert first.label == "CB CAFÉ DU MARCHÉ FACTURE CARTE DU 28/02"  # NAME + MEMO
        assert second.label == "PRLV SEPA ÉLECTRICITÉ & GAZ ÉCHÉANCE N° 3"  # &amp; and accents
        assert statement.transactions[3].label == "CB BOULANGERIE"  # MEMO repeating NAME isn't doubled
        assert (statement.balance, statement.balance_date) == (Decimal("3105.30"), date(2026, 3, 5))
        assert statement.rejected == []

    def test_ofx1_closed_leaves_decimal_commas_no_fitid(self):
        statement = _fixture("bank_b_ofx1_no_fitid.ofx")

        assert [(t.fitid, t.date, t.amount, t.label) for t in statement.transactions] == [
            (None, date(2026, 3, 10), Decimal("-3.20"), "CB COFFEE SHOP"),
            (None, date(2026, 3, 10), Decimal("-3.20"), "CB COFFEE SHOP"),
            (None, date(2026, 3, 12), Decimal("150.00"), "VIR INTERNE EPARGNE"),
        ]
        assert statement.balance is None

    def test_ofx2_xml(self):
        statement = _fixture("bank_c_ofx2.ofx")

        assert statement.format == "ofx2"
        assert [t.label for t in statement.transactions] == ["CB SUPERMARCHÉ", "PRLV LOYER LOYER MARS 2026"]
        assert (statement.balance, statement.balance_date) == (Decimal("1986.00"), date(2026, 3, 20))

    def test_qfx_credit_card_statement(self):
        statement = _fixture("bank_d_card.qfx")

        assert [t.amount for t in statement.transactions] == [Decimal("-27.99"), Decimal("27.99")]
        assert statement.balance == Decimal("0.00")


@pytest.mark.parametrize("path", REAL_EXPORTS, ids=lambda p: p.name)
def test_real_exports_parse_cleanly(path):
    statement = parse_ofx(path.read_bytes())
    assert statement.transactions
    assert statement.rejected == []


class TestRejectedFiles:
    @pytest.mark.parametrize(
        ("data", "message"),
        [
            (b"", "empty"),
            (b"date;amount;label\n2026-01-01;-3.20;COFFEE\n", "doesn't look like an OFX"),
            (b"%PDF-1.7 not a statement", "doesn't look like an OFX"),
            (OFX1_HEADER + b"<OFX><BANKMSGSRSV1><STMTTRNRS>", "never closed"),
            (OFX1_HEADER + b"<OFX></STMTRS></OFX>", "closes nothing"),
            (OFX1_HEADER + b"<OFX><SIGNONMSGSRSV1></SIGNONMSGSRSV1></OFX>", "no bank or card statement"),
            (b"<?xml version='1.0'?><OFX><BANKMSGSRSV1>", "isn't valid XML"),
            (b"<?xml version='1.0'?><HTML></HTML>", "missing <OFX> root"),
        ],
    )
    def test_malformed_files_fail_with_a_clear_message(self, data, message):
        with pytest.raises(OfxError, match=message):
            parse_ofx(data)

    def test_xml_entity_expansion_is_refused(self):
        billion_laughs = (
            b"<?xml version='1.0'?>"
            b"<!DOCTYPE OFX [<!ENTITY a 'aaaaaaaaaa'><!ENTITY b '&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;'>"
            b"<!ENTITY c '&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;'>]>"
            b"<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><BANKTRANLIST><STMTTRN><NAME>&c;</NAME>"
            b"</STMTTRN></BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>"
        )
        with pytest.raises(OfxError, match="declarations or entities"):
            parse_ofx(billion_laughs)

    def test_xml_external_entity_is_refused(self):
        xxe = (
            b"<?xml version='1.0'?><!DOCTYPE OFX [<!ENTITY x SYSTEM 'file:///etc/passwd'>]>"
            b"<OFX><NAME>&x;</NAME></OFX>"
        )
        with pytest.raises(OfxError, match="declarations or entities"):
            parse_ofx(xxe)

    def test_sgml_declarations_and_unknown_entities_are_refused(self):
        with pytest.raises(OfxError, match="declarations"):
            parse_ofx(OFX1_HEADER + b"<!DOCTYPE OFX><OFX></OFX>")
        with pytest.raises(OfxError, match="unsupported entity"):
            parse_ofx(_ofx1(_stmt(_trn(name="A &nbsp; B"))))

    def test_oversized_file(self):
        with pytest.raises(OfxError, match="larger than 5 MB"):
            parse_ofx(OFX1_HEADER + b" " * MAX_FILE_BYTES)

    def test_too_many_transactions(self):
        rows = _trn() * (MAX_TRANSACTIONS + 1)
        data = _ofx1(_stmt(rows))
        assert len(data) <= MAX_FILE_BYTES  # rejected for the row count, not the size
        with pytest.raises(OfxError, match="more than 20,000 transactions"):
            parse_ofx(data)

    def test_several_accounts_in_one_file(self):
        with pytest.raises(OfxError, match="contains 2 accounts"):
            parse_ofx(_ofx1(_stmt(_trn()) + _stmt(_trn())))

    def test_unsupported_sgml_data_format(self):
        with pytest.raises(OfxError, match="unsupported data format"):
            parse_ofx(b"OFXHEADER:100\nDATA:OFXXML\n\n<OFX></OFX>")


def test_bad_rows_are_rejected_individually():
    statement = parse_ofx(
        _ofx1(
            _stmt(
                _trn(amount="-1.00", fitid="ok")
                + _trn(amount="12 EUR")
                + _trn(posted="2026-01-01")
                + _trn(posted="20261340")
                + _trn(name="")
            )
        )
    )

    assert [t.fitid for t in statement.transactions] == ["ok"]
    assert [(r.index, r.reason.split(" ")[0]) for r in statement.rejected] == [
        (2, "invalid"),
        (3, "invalid"),
        (4, "invalid"),
        (5, "missing"),
    ]
