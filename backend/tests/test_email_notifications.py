"""E-mail notifications (#178, design Decisions 8 to 13): offered once SMTP is configured; nothing
goes to an address before it's confirmed with the code sent to it; subjects and previews never hold
an amount, in English or French; a failed send is retried; the address never reaches a log.

SMTP is a fake (smtplib.SMTP and SMTP_SSL replaced) that records what would be sent.
"""

# Runs take the instance's naive local time, as in test_notifications.py.
# ruff: noqa: DTZ001

import html
import re
import smtplib
from datetime import date, datetime, timedelta
from decimal import Decimal
from email.message import EmailMessage
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.formatting import Formats, Lang
from app.modules.wealth.models import Account, AccountType, Valuation
from app.platform import email_notifications as email
from app.platform import notifications
from app.platform.email_notifications import EmailSender, content
from app.platform.notifications import (
    Notification,
    NotificationKind,
    NotificationLog,
    NotificationSettings,
    default_settings,
    run_notifications,
)

NOW = datetime(2026, 11, 4, 9, 0)
ADDRESS = "alice@example.com"
AMOUNT = re.compile(r"\d[\d\s.,]*\s*(€|\$|£|EUR|USD|GBP)|(€|\$|£)\s*\d|\d+[.,]\d{2}\b")


def _config(**changes) -> Settings:
    values = {"smtp_host": "smtp.example.com", "smtp_from": "Croesus <croesus@example.com>",
              "smtp_username": "croesus", "smtp_password": "not-a-real-password", **changes}
    return Settings(_env_file=None, **values)


class FakeSMTP:
    """Stands in for smtplib.SMTP and SMTP_SSL; `server` records connections and messages."""

    server: SimpleNamespace

    def __init__(self, host, port, timeout=None, context=None) -> None:
        self.connection = SimpleNamespace(host=host, port=port, ssl=self.ssl, starttls=False, login=None)
        self.server.connections.append(self.connection)

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None

    def starttls(self, context=None) -> None:
        self.connection.starttls = True

    def login(self, user: str, password: str) -> None:
        self.connection.login = (user, password)

    def send_message(self, msg: EmailMessage) -> None:
        if self.server.fail:
            raise smtplib.SMTPServerDisconnected("down")
        self.server.sent.append(msg)


@pytest.fixture
def smtp(monkeypatch):
    server = SimpleNamespace(sent=[], connections=[], fail=False)
    plain = type("PlainSMTP", (FakeSMTP,), {"server": server, "ssl": False})
    secure = type("SecureSMTP", (FakeSMTP,), {"server": server, "ssl": True})
    monkeypatch.setattr(email.smtplib, "SMTP", plain)
    monkeypatch.setattr(email.smtplib, "SMTP_SSL", secure)
    return server


@pytest.fixture
def channel(monkeypatch, smtp):
    """The e-mail channel registered, as main.py does when SMTP is configured."""
    monkeypatch.setattr(notifications, "_senders", [EmailSender(_config())])
    return smtp


@pytest.fixture
def clock(monkeypatch):
    now = SimpleNamespace(value=NOW)
    monkeypatch.setattr(email, "utcnow", lambda: now.value)
    return now


@pytest.fixture
def env(api):
    alice = api.create_user("alice")
    return SimpleNamespace(api=api, alice=alice, client=api.act_as(alice), db=api.session_factory)


def _settings(env, user_id: int, **fields) -> None:
    with env.db() as db:
        row = db.query(NotificationSettings).filter_by(user_id=user_id).one_or_none() or default_settings(user_id)
        for name, value in fields.items():
            setattr(row, name, value)
        db.add(row)
        db.commit()


def _confirmed(env, user_id: int, address: str = ADDRESS, language: str = "en", **fields) -> None:
    _settings(env, user_id, email=address, email_confirmed_at=NOW, email_language=language, **fields)


def _run(env, now: datetime = NOW):
    with env.db() as db:
        return run_notifications(db, now)


def _stale_account(env, user_id: int) -> None:
    with env.db() as db:
        account = Account(user_id=user_id, name="Livret", type=AccountType.PEA)
        db.add(account)
        db.flush()
        db.add(Valuation(user_id=user_id, account_id=account.id, date=NOW.date() - timedelta(days=70),
                         value=Decimal("1234.56")))
        db.commit()


def _text(msg: EmailMessage) -> str:
    return msg.get_body(("plain",)).get_content()


def _html(msg: EmailMessage) -> str:
    return msg.get_body(("html",)).get_content()


def _code(msg: EmailMessage) -> str:
    return re.search(r"\b\d{6}\b", _text(msg)).group()


# --- Configuration ---


class TestConfiguration:
    def test_needs_a_host_and_a_sender_address(self):
        assert not Settings(_env_file=None).smtp_enabled
        assert not Settings(_env_file=None, smtp_host="smtp.example.com").smtp_enabled
        assert not Settings(_env_file=None, smtp_from="croesus@example.com").smtp_enabled
        assert _config().smtp_enabled
        # Empty values, as left in .env.example, mean "not set".
        assert not Settings(_env_file=None, smtp_host="", smtp_from="").smtp_enabled

    @pytest.mark.parametrize("value", ["croesus", "Croesus <croesus>", "not an address"])
    def test_the_sender_must_be_an_address(self, value):
        with pytest.raises(ValidationError):
            _config(smtp_from=value)

    def test_the_security_is_checked(self):
        with pytest.raises(ValidationError):
            _config(smtp_security="tls")

    def test_without_smtp_there_is_no_email(self, env, smtp):
        body = env.client.get("/notifications/settings").json()
        assert (body["email_available"], body["channels"]) == (False, [])
        assert env.client.put("/notifications/email", json={"email": ADDRESS}).status_code == 409
        assert smtp.sent == []


# --- The address and its code ---


class TestAddress:
    def test_a_new_address_gets_a_code_and_nothing_else(self, env, channel, clock):
        response = env.client.put("/notifications/email", json={"email": ADDRESS, "language": "en"})
        assert response.json() == {"code_sent": True}
        [msg] = channel.sent
        assert (msg["To"], msg["Subject"]) == (ADDRESS, "Your Croesus confirmation code")
        body = env.client.get("/notifications/settings").json()
        assert (body["email_available"], body["email"], body["email_confirmed"], body["channels"]) == (
            True, ADDRESS, False, [])

    def test_the_right_code_confirms_it(self, env, channel, clock):
        env.client.put("/notifications/email", json={"email": ADDRESS})
        assert env.client.post("/notifications/email/confirm", json={"code": _code(channel.sent[0])}).status_code == 204
        body = env.client.get("/notifications/settings").json()
        assert (body["email_confirmed"], body["channels"]) == (True, ["email"])

    def test_the_code_is_stored_hashed(self, env, channel, clock):
        env.client.put("/notifications/email", json={"email": ADDRESS})
        code = _code(channel.sent[0])
        with env.db() as db:
            stored = db.query(NotificationSettings).filter_by(user_id=env.alice.id).one().email_code_hash
        assert stored and code not in stored

    def test_wrong_codes_then_too_many(self, env, channel, clock):
        env.client.put("/notifications/email", json={"email": ADDRESS})
        right = _code(channel.sent[0])
        wrong = f"{(int(right) + 1) % 1_000_000:06d}"
        for _ in range(email.CODE_ATTEMPTS - 1):
            response = env.client.post("/notifications/email/confirm", json={"code": wrong})
            assert (response.status_code, response.json()["detail"]) == (422, "wrong_code")
        response = env.client.post("/notifications/email/confirm", json={"code": wrong})
        assert response.json()["detail"] == "too_many_attempts"
        # The code is gone: even the right one no longer works.
        response = env.client.post("/notifications/email/confirm", json={"code": right})
        assert response.json()["detail"] == "no_code"
        assert env.client.get("/notifications/settings").json()["email_confirmed"] is False

    def test_an_expired_code(self, env, channel, clock):
        env.client.put("/notifications/email", json={"email": ADDRESS})
        clock.value = NOW + email.CODE_VALID_FOR
        response = env.client.post("/notifications/email/confirm", json={"code": _code(channel.sent[0])})
        assert (response.status_code, response.json()["detail"]) == (422, "expired")

    @pytest.mark.parametrize("code", ["12345", "1234567", "abcdef", ""])
    def test_a_code_is_six_digits(self, env, channel, code):
        assert env.client.post("/notifications/email/confirm", json={"code": code}).status_code == 422

    def test_asking_again_too_soon(self, env, channel, clock):
        env.client.put("/notifications/email", json={"email": ADDRESS})
        assert env.client.put("/notifications/email", json={"email": ADDRESS}).status_code == 429
        assert env.client.put("/notifications/email", json={"email": "other@example.com"}).status_code == 429
        clock.value = NOW + email.CODE_RESEND_AFTER
        assert env.client.put("/notifications/email", json={"email": ADDRESS}).status_code == 200
        assert len(channel.sent) == 2

    def test_a_code_that_cant_be_sent_saves_nothing(self, env, channel, clock, caplog):
        _confirmed(env, env.alice.id)
        channel.fail = True
        response = env.client.put("/notifications/email", json={"email": "new@example.com"})
        assert response.status_code == 502
        body = env.client.get("/notifications/settings").json()
        assert (body["email"], body["email_confirmed"]) == (ADDRESS, True)
        assert "new@example.com" not in caplog.text

    def test_a_confirmed_address_only_changes_language(self, env, channel, clock):
        _confirmed(env, env.alice.id)
        response = env.client.put("/notifications/email", json={"email": ADDRESS, "language": "fr"})
        assert response.json() == {"code_sent": False}
        assert channel.sent == []
        body = env.client.get("/notifications/settings").json()
        assert (body["email_confirmed"], body["email_language"]) == (True, "fr")

    def test_a_new_address_needs_confirming_again(self, env, channel, clock):
        _confirmed(env, env.alice.id)
        env.client.put("/notifications/email", json={"email": "new@example.com"})
        body = env.client.get("/notifications/settings").json()
        assert (body["email"], body["email_confirmed"], body["channels"]) == ("new@example.com", False, [])

    def test_the_code_is_in_the_chosen_language(self, env, channel, clock):
        env.client.put("/notifications/email", json={"email": ADDRESS, "language": "fr"})
        assert channel.sent[0]["Subject"] == "Votre code de confirmation Croesus"

    @pytest.mark.parametrize("value", [
        "alice", "alice@example", "@example.com", "Alice <alice@example.com>", "alice @example.com",
        "alice@example.com, bob@example.com", "", "a" * 250 + "@example.com",
    ])
    def test_not_an_address(self, env, channel, value):
        assert env.client.put("/notifications/email", json={"email": value}).status_code == 422
        assert channel.sent == []

    def test_spaces_around_are_dropped(self, env, channel, clock):
        env.client.put("/notifications/email", json={"email": f"  {ADDRESS} "})
        assert env.client.get("/notifications/settings").json()["email"] == ADDRESS

    def test_removing_it(self, env, channel, clock):
        _confirmed(env, env.alice.id, stale_valuation_enabled=True)
        _stale_account(env, env.alice.id)
        assert env.client.delete("/notifications/email").status_code == 204
        body = env.client.get("/notifications/settings").json()
        assert (body["email"], body["email_confirmed"], body["channels"]) == (None, False, [])
        assert _run(env) == []
        assert channel.sent == []

    def test_removing_without_one(self, env, channel):
        assert env.client.delete("/notifications/email").status_code == 204

    def test_each_user_has_their_own(self, env, channel, clock):
        env.client.put("/notifications/email", json={"email": ADDRESS})
        code = _code(channel.sent[0])
        bob = env.api.create_user("bob")
        bob_client = env.api.act_as(bob)
        assert bob_client.get("/notifications/settings").json()["email"] is None
        assert bob_client.post("/notifications/email/confirm", json={"code": code}).json()["detail"] == "no_code"
        env.api.act_as(env.alice)
        assert env.client.get("/notifications/settings").json()["email_confirmed"] is False


# --- Sending ---


class TestSending:
    def test_nothing_goes_to_an_unconfirmed_address_until_it_is(self, env, channel):
        _stale_account(env, env.alice.id)
        _settings(env, env.alice.id, email=ADDRESS, stale_valuation_enabled=True)
        assert _run(env) == []
        with env.db() as db:
            assert db.query(NotificationLog).count() == 0
        _settings(env, env.alice.id, email_confirmed_at=NOW)
        assert len(_run(env, NOW + timedelta(hours=1))) == 1
        [msg] = channel.sent
        assert (msg["To"], msg["Subject"]) == (ADDRESS, "Livret hasn't been valued for 60 days")

    def test_once_per_notification(self, env, channel):
        _stale_account(env, env.alice.id)
        _confirmed(env, env.alice.id, stale_valuation_enabled=True)
        _run(env)
        _run(env, NOW + timedelta(hours=1))
        assert len(channel.sent) == 1

    def test_in_the_saved_language(self, env, channel):
        _stale_account(env, env.alice.id)
        _confirmed(env, env.alice.id, language="fr", stale_valuation_enabled=True)
        _run(env)
        assert channel.sent[0]["Subject"] == "Livret n'a pas été valorisé depuis 60 jours"

    def test_a_failed_send_is_retried_and_never_logs_the_address(self, env, channel, caplog):
        _stale_account(env, env.alice.id)
        _confirmed(env, env.alice.id, stale_valuation_enabled=True)
        channel.fail = True
        assert _run(env) == []
        assert ADDRESS not in caplog.text
        channel.fail = False
        assert len(_run(env, NOW + timedelta(hours=1))) == 1

    @pytest.mark.parametrize(("security", "ssl", "starttls"), [
        ("starttls", False, True), ("ssl", True, False), ("none", False, False),
    ])
    def test_the_connection_is_as_configured(self, smtp, security, ssl, starttls):
        config = _config(smtp_security=security, smtp_port=2525)
        email.deliver(config, email.message(content(email_test(), Lang.EN), config.smtp_from, ADDRESS))
        [connection] = smtp.connections
        assert (connection.host, connection.port, connection.ssl, connection.starttls) == (
            "smtp.example.com", 2525, ssl, starttls)
        assert connection.login == ("croesus", "not-a-real-password")

    def test_no_login_without_a_username(self, smtp):
        config = _config(smtp_username=None, smtp_password=None)
        email.deliver(config, email.message(content(email_test(), Lang.EN), config.smtp_from, ADDRESS))
        assert smtp.connections[0].login is None

    def test_send_a_test(self, env, channel):
        assert env.client.post("/notifications/test").status_code == 409  # no confirmed address yet
        _confirmed(env, env.alice.id)
        assert env.client.post("/notifications/test").json() == {"channels": ["email"]}
        [msg] = channel.sent
        assert msg["Subject"] == "Croesus notifications work"
        with env.db() as db:
            assert db.query(NotificationLog).count() == 0


def email_test() -> Notification:
    return notifications.TEST_NOTIFICATION


# --- Content: no amount in a subject or preview ---


WEEKLY = Notification("weekly_summary:2026-W45", NotificationKind.WEEKLY_SUMMARY, {
    "scope": "household", "currency": "EUR", "net_worth": Decimal("12345.67"),
    "week_change": Decimal("-234.50"), "month_change": Decimal("1000.00"),
    "moves": [
        {"account_id": 1, "account_name": "PEA", "owner": None, "change": Decimal("-300.25")},
        {"account_id": 2, "account_name": "Livret", "owner": "Bea", "change": Decimal("65.75")},
    ],
})
OVERSPENT = Notification("envelope_overspent:3:2026-11", NotificationKind.ENVELOPE_OVERSPENT, {
    "envelope_id": 3, "envelope_name": "Restaurants", "spent": Decimal("192.10"), "target": Decimal("150.00"),
    "currency": "EUR",
})
STALE = Notification("stale_valuation:4:2026-08-26:60", NotificationKind.STALE_VALUATION, {
    "account_id": 4, "account_name": "Livret", "last_date": date(2026, 8, 26), "days": 70, "threshold": 60,
})
AMOUNTS = {  # by kind: a Notification holds a dict, so it can't be a key
    NotificationKind.WEEKLY_SUMMARY: ["12345.67", "-234.50", "1000.00", "-300.25", "65.75"],
    NotificationKind.ENVELOPE_OVERSPENT: ["192.10", "150.00"],
    NotificationKind.STALE_VALUATION: [],
}


@pytest.mark.parametrize("lang", list(Lang))
@pytest.mark.parametrize("notification", [WEEKLY, OVERSPENT, STALE, email_test()], ids=lambda n: n.kind.value)
def test_subject_and_preview_hold_no_amount_and_the_body_does(notification, lang):
    mail = content(notification, lang)
    formats = Formats(lang)
    written = [formats.money(Decimal(a), "EUR", signed=True) for a in AMOUNTS.get(notification.kind, [])]
    written += [formats.money(Decimal(a), "EUR") for a in AMOUNTS.get(notification.kind, [])]
    for text in (mail.subject, mail.preheader):
        assert not AMOUNT.search(text), text
        assert not any(amount in text for amount in written), text
    msg = email.message(mail, "croesus@example.com", ADDRESS)
    body = _text(msg)
    # What a mail client shows as the preview: the plain text's first line, the HTML's hidden div.
    assert body.splitlines()[0] == mail.preheader
    assert f'opacity:0">{html.escape(mail.preheader)}</div>' in _html(msg)
    for amount in AMOUNTS.get(notification.kind, []):
        value = Decimal(amount)
        assert formats.money(value, "EUR") in body or formats.money(value, "EUR", signed=True) in body, amount


def test_the_weekly_summary_in_french():
    body = _text(email.message(content(WEEKLY, Lang.FR), "croesus@example.com", ADDRESS))
    # French puts a space before the colon.
    assert "Patrimoine net : 12 345,67 €" in body
    assert "Livret (Bea) : +65,75 €" in body
    assert "Votre foyer" in body


def test_the_weekly_summary_in_english():
    body = _text(email.message(content(WEEKLY, Lang.EN), "croesus@example.com", ADDRESS))
    assert "Net worth: €12,345.67" in body
    assert "Livret (Bea): +€65.75" in body
    assert "Your household" in body


def test_the_look_is_on_a_wrapper_not_on_body():
    # Many mail clients drop <body>'s styles: only a harmless reset stays there.
    page = _html(email.message(content(WEEKLY, Lang.EN), "croesus@example.com", ADDRESS))
    assert re.search(r"<body[^>]*>", page).group() == '<body style="margin:0;padding:0">'
    wrapper = re.search(r'<table role="presentation" width="100%"[^>]*><tr><td style="([^"]*)">', page)
    assert wrapper is not None
    assert all(rule in wrapper.group(1) for rule in ("padding:24px", "font-family:", "color:", "font-size:"))
    # The hidden preheader still comes first, before the wrapper.
    assert page.index('opacity:0">') < wrapper.start()


def test_names_are_escaped_in_html():
    named = Notification("x", NotificationKind.ENVELOPE_OVERSPENT, {**OVERSPENT.params, "envelope_name": "<b>Fun</b>"})
    page = _html(email.message(content(named, Lang.EN), "croesus@example.com", ADDRESS))
    assert "<b>Fun</b>" not in page
    assert "&lt;b&gt;Fun&lt;/b&gt;" in page


def test_the_headers():
    msg = email.message(content(STALE, Lang.EN), "Croesus <croesus@example.com>", ADDRESS)
    assert (msg["From"], msg["To"]) == ("Croesus <croesus@example.com>", ADDRESS)
    assert msg["Message-ID"].endswith("@example.com>")
    assert msg["Date"]
