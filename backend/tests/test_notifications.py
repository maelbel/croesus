"""Notifications (#178): sent when switched on and their cause is there, once per channel, never
otherwise; no amount in a headline; a stale valuation reminder reaches the account's owner only.

Runs go through run_notifications with a fake sender and a fixed clock. Fixed clock: Wednesday
4 November 2026, 09:00; the weekly summary's default slot (Monday 08:00) has passed.
"""

# A run takes the instance's naive local time (the weekly slot is in it), so the clock here is naive.
# ruff: noqa: DTZ001

import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.core import household as households
from app.core.users import User
from app.modules.wealth.models import (
    Account,
    AccountType,
    Liability,
    LiabilityType,
    Valuation,
)
from app.platform import desktop_notifications as desktop
from app.platform import notifications
from app.platform.desktop_notifications import (
    DesktopSender,
    NotificationOutbox,
    desktop_params,
)
from app.platform.notifications import (
    Headline,
    Notification,
    NotificationKind,
    NotificationLog,
    NotificationSettings,
    default_settings,
    run_notifications,
)

NOW = datetime(2026, 11, 4, 9, 0)
TODAY = NOW.date()


class FakeSender:
    def __init__(self, channel: str = "fake", fail: bool = False, available: bool = True) -> None:
        self.channel = channel
        self.fail = fail
        self.available = available
        self.sent: list[tuple[int, Notification, Headline]] = []

    def available_for(self, db, user: User) -> bool:
        return self.available

    def send(self, db, user: User, notification: Notification, headline: Headline) -> None:
        if self.fail:
            raise ConnectionError("channel down")
        self.sent.append((user.id, notification, headline))

    def keys(self, user_id: int | None = None) -> list[str]:
        return [n.key for uid, n, _ in self.sent if user_id is None or uid == user_id]


@pytest.fixture
def sender():
    return FakeSender()


@pytest.fixture
def env(api):
    alice = api.create_user("alice")
    return SimpleNamespace(api=api, alice=alice, client=api.act_as(alice), db=api.session_factory)


def _switch_on(env, user_id: int, **fields) -> None:
    with env.db() as db:
        settings = db.query(NotificationSettings).filter_by(user_id=user_id).one_or_none() or default_settings(user_id)
        for name, value in fields.items():
            setattr(settings, name, value)
        db.add(settings)
        db.commit()


def _run(env, sender, now: datetime = NOW, senders=None):
    with env.db() as db:
        return run_notifications(db, now, [sender] if senders is None else senders)


def _account(env, user_id: int, name: str, values: dict[date, str], shared: bool = False) -> int:
    with env.db() as db:
        account = Account(user_id=user_id, name=name, type=AccountType.PEA, shared=shared)
        db.add(account)
        db.flush()
        for day, value in values.items():
            db.add(Valuation(user_id=user_id, account_id=account.id, date=day, value=Decimal(value)))
        db.commit()
        return account.id


def _household(env, *users: User) -> None:
    with env.db() as db:
        invite = households.create_invite(db, db.get(User, users[0].id)).invite
        households.redeem_invite(db, invite, db.get(User, users[1].id))
        db.commit()


def _days_ago(days: int) -> date:
    return TODAY - timedelta(days=days)


# --- Nothing is sent unless switched on ---


class TestNothingUnlessSwitchedOn:
    @pytest.fixture
    def everything_due(self, env):
        """Data for all three kinds: an old valuation, and an overspent envelope."""
        _account(env, env.alice.id, "Livret", {_days_ago(200): "100"})
        client = env.client
        categories = {c["key"]: c["id"] for c in client.get("/cashflow/categories").json()}
        account = client.post("/accounts", json={"name": "Courant", "type": "checking"}).json()["id"]
        client.post("/envelopes", json={"name": "Restaurants", "target_amount": "150.00",
                                        "category_ids": [categories["food.restaurants"]]})
        client.post("/cashflow/transactions", json={"account_id": account, "date": "2026-11-02", "amount": "-192.10",
                                                    "label": "CB", "category_id": categories["food.restaurants"]})

    def test_no_settings_row_sends_nothing(self, env, sender, everything_due):
        assert _run(env, sender) == []
        assert sender.sent == []

    def test_settings_left_off_send_nothing(self, env, sender, everything_due):
        _switch_on(env, env.alice.id)  # a row, every switch at its default
        assert _run(env, sender) == []

    def test_defaults_are_all_off(self, env):
        body = env.client.get("/notifications/settings").json()
        assert body == {
            "weekly_summary_enabled": False, "weekly_summary_day": 0, "weekly_summary_hour": 8,
            "weekly_summary_scope": "mine", "envelope_overspent_enabled": False,
            "stale_valuation_enabled": False, "stale_valuation_days": 60, "channels": [],
            "email_available": False, "email": None, "email_confirmed": False, "email_language": "en",
        }

    def test_each_switch_sends_only_its_own_kind(self, env, sender, everything_due):
        _switch_on(env, env.alice.id, envelope_overspent_enabled=True)
        _run(env, sender)
        assert {n.kind for _, n, _ in sender.sent} == {NotificationKind.ENVELOPE_OVERSPENT}

    def test_no_sender_sends_and_logs_nothing(self, env, everything_due):
        _switch_on(env, env.alice.id, stale_valuation_enabled=True)
        with env.db() as db:
            assert run_notifications(db, NOW, []) == []
            assert db.query(NotificationLog).count() == 0


# --- Overspent envelope ---


class TestEnvelopeOverspent:
    @pytest.fixture
    def food(self, env):
        client = env.client
        categories = {c["key"]: c["id"] for c in client.get("/cashflow/categories").json()}
        account = client.post("/accounts", json={"name": "Courant", "type": "checking"}).json()["id"]
        envelope = client.post("/envelopes", json={"name": "Restaurants", "target_amount": "150.00",
                                                   "category_ids": [categories["food.restaurants"]]}).json()["id"]
        _switch_on(env, env.alice.id, envelope_overspent_enabled=True)

        def spend(amount: str, day: str = "2026-11-02") -> None:
            response = client.post("/cashflow/transactions", json={
                "account_id": account, "date": day, "amount": amount, "label": "CB",
                "category_id": categories["food.restaurants"]})
            assert response.status_code == 201, response.text

        return SimpleNamespace(envelope=envelope, spend=spend)

    def test_sent_when_overspent(self, env, sender, food):
        food.spend("-192.10")
        _run(env, sender)
        assert sender.keys() == [f"envelope_overspent:{food.envelope}:2026-11"]
        _, notification, headline = sender.sent[0]
        assert notification.params["over"] == Decimal("42.10")
        assert headline.title == "An envelope is overspent: Restaurants"

    def test_not_sent_with_room_left(self, env, sender, food):
        food.spend("-140.00")
        assert _run(env, sender) == []

    def test_once_a_month(self, env, sender, food):
        food.spend("-192.10")
        _run(env, sender)
        food.spend("-20.00")
        _run(env, sender, NOW + timedelta(hours=1))
        assert len(sender.sent) == 1

    def test_again_next_month_if_overspent_again(self, env, sender, food):
        food.spend("-192.10")
        _run(env, sender)
        food.spend("-200.00", "2026-12-02")
        _run(env, sender, datetime(2026, 12, 3, 9, 0))
        assert sender.keys() == [f"envelope_overspent:{food.envelope}:2026-11", f"envelope_overspent:{food.envelope}:2026-12"]

    def test_not_sent_when_the_app_is_hidden(self, env, sender, food):
        food.spend("-192.10")
        assert env.client.patch("/apps/envelopes", json={"enabled": False}).status_code == 200
        assert _run(env, sender) == []


# --- Stale valuation ---


class TestStaleValuation:
    @pytest.mark.parametrize("threshold", [30, 60, 90])
    def test_threshold_boundary(self, env, sender, threshold):
        exactly = _account(env, env.alice.id, "Exactly", {_days_ago(threshold): "100"})
        past = _account(env, env.alice.id, "Past", {_days_ago(threshold + 1): "100"})
        _switch_on(env, env.alice.id, stale_valuation_enabled=True, stale_valuation_days=threshold)
        _run(env, sender)
        assert sender.keys() == [f"stale_valuation:{past}:{_days_ago(threshold + 1)}:{threshold}"]
        assert exactly not in [n.params["account_id"] for _, n, _ in sender.sent]
        assert sender.sent[0][2].title == f"Past hasn't been valued for {threshold} days"

    def test_once_until_valued_again(self, env, sender):
        account = _account(env, env.alice.id, "Livret", {_days_ago(70): "100"})
        _switch_on(env, env.alice.id, stale_valuation_enabled=True)
        _run(env, sender)
        _run(env, sender, NOW + timedelta(days=1))
        assert len(sender.sent) == 1

        # A new valuation clears it...
        with env.db() as db:
            db.add(Valuation(user_id=env.alice.id, account_id=account, date=TODAY, value=Decimal(110)))
            db.commit()
        _run(env, sender, NOW + timedelta(days=2))
        assert len(sender.sent) == 1
        # ...and once that one goes stale, it's sent again.
        _run(env, sender, NOW + timedelta(days=61))
        assert sender.keys()[-1] == f"stale_valuation:{account}:{TODAY}:60"

    def test_a_shared_accounts_reminder_reaches_its_owner_only(self, env, sender):
        bea = env.api.create_user("bea")
        _household(env, env.alice, bea)
        shared = _account(env, bea.id, "Bea PEA", {_days_ago(100): "300"}, shared=True)
        for user in (env.alice, bea):
            _switch_on(env, user.id, stale_valuation_enabled=True, weekly_summary_scope="household")
        _run(env, sender)
        assert sender.keys(bea.id) == [f"stale_valuation:{shared}:{_days_ago(100)}:60"]
        assert sender.keys(env.alice.id) == []


# --- Weekly summary ---


class TestWeeklySummary:
    @pytest.fixture
    def accounts(self, env):
        ids = SimpleNamespace(
            pea=_account(env, env.alice.id, "PEA", {date(2026, 10, 20): "1000", date(2026, 11, 3): "1300"}),
            livret=_account(env, env.alice.id, "Livret", {date(2026, 10, 1): "500", date(2026, 11, 2): "450"}),
            flat=_account(env, env.alice.id, "Flat", {date(2026, 10, 1): "2000"}),
            house=_account(env, env.alice.id, "House", {date(2026, 10, 1): "5000", date(2026, 11, 1): "5010"}),
        )
        with env.db() as db:
            db.add(Liability(user_id=env.alice.id, name="Loan", type=LiabilityType.MORTGAGE, initial_amount=Decimal(800),
                             remaining_amount=Decimal(800), start_date=date(2025, 1, 1)))
            db.commit()
        _switch_on(env, env.alice.id, weekly_summary_enabled=True)
        return ids

    def test_figures(self, env, sender, accounts):
        _run(env, sender)
        [(_, notification, headline)] = sender.sent
        assert notification.key == "weekly_summary:2026-W45"
        params = notification.params
        # Today: 1300 + 450 + 2000 + 5010 − 800. A week ago (28 Oct): 1000 + 500 + 2000 + 5000 − 800.
        # The 1st: 1000 + 500 + 2000 + 5010 − 800 (the house was valued on the 1st itself).
        assert params["net_worth"] == Decimal(7960)
        assert params["week_change"] == Decimal(260)
        assert params["month_change"] == Decimal(250)
        # The flat didn't move, so it isn't listed; owner is None for your own accounts.
        assert [(m["account_name"], m["change"], m["owner"]) for m in params["moves"]] == [
            ("PEA", Decimal(300), None), ("Livret", Decimal(-50), None), ("House", Decimal(10), None),
        ]
        assert headline == Headline("Your weekly summary", "How your net worth moved this week.")

    def test_not_before_the_chosen_slot(self, env, sender, accounts):
        _switch_on(env, env.alice.id, weekly_summary_day=3, weekly_summary_hour=18)  # Thursday 18:00
        assert _run(env, sender) == []
        assert _run(env, sender, datetime(2026, 11, 5, 17, 59)) == []
        assert len(_run(env, sender, datetime(2026, 11, 5, 18, 0))) == 1

    def test_once_a_week(self, env, sender, accounts):
        _run(env, sender)
        _run(env, sender, NOW + timedelta(hours=1))
        _run(env, sender, datetime(2026, 11, 8, 23, 0))  # Sunday, same week
        assert len(sender.sent) == 1
        _run(env, sender, datetime(2026, 11, 9, 8, 0))  # the next Monday's slot
        assert sender.keys() == ["weekly_summary:2026-W45", "weekly_summary:2026-W46"]

    def test_a_missed_slot_is_sent_at_the_next_run(self, env, sender, accounts):
        # Monday 08:00 passed with the app closed; the next run, on Wednesday, sends it.
        assert [s.key for s in _run(env, sender, datetime(2026, 11, 4, 14, 0))] == ["weekly_summary:2026-W45"]

    def test_nothing_to_sum_up(self, env, sender):
        _switch_on(env, env.alice.id, weekly_summary_enabled=True)
        assert _run(env, sender) == []

    def test_household_scope(self, env, sender):
        bea = env.api.create_user("bea")
        with env.db() as db:
            db.get(User, bea.id).display_name = "Bea"
            db.commit()
        _household(env, env.alice, bea)
        _account(env, env.alice.id, "Mine", {date(2026, 10, 1): "1000"})
        _account(env, bea.id, "Bea shared", {date(2026, 10, 1): "300", date(2026, 11, 3): "400"}, shared=True)
        _account(env, bea.id, "Bea private", {date(2026, 10, 1): "5000"})

        _switch_on(env, env.alice.id, weekly_summary_enabled=True)
        _run(env, sender)
        assert sender.sent[-1][1].params["net_worth"] == Decimal(1000)

        _switch_on(env, env.alice.id, weekly_summary_scope="household")
        _run(env, sender, datetime(2026, 11, 9, 9, 0))
        params = sender.sent[-1][1].params
        assert (params["scope"], params["net_worth"]) == ("household", Decimal(1400))
        assert params["moves"] == [{"account_id": params["moves"][0]["account_id"], "account_name": "Bea shared",
                                    "owner": "Bea", "change": Decimal(100)}]

    def test_household_scope_falls_back_to_mine_after_leaving(self, env, sender):
        bea = env.api.create_user("bea")
        _household(env, env.alice, bea)
        _account(env, env.alice.id, "Alice shared", {date(2026, 10, 1): "1000"}, shared=True)
        _account(env, bea.id, "Bea", {date(2026, 10, 1): "300"})
        _switch_on(env, bea.id, weekly_summary_enabled=True, weekly_summary_scope="household")
        with env.db() as db:
            households.remove_member(db, db.get(User, bea.id), bea.id)  # Bea leaves

        _run(env, sender)
        assert (sender.sent[0][1].params["scope"], sender.sent[0][1].params["net_worth"]) == ("mine", Decimal(300))
        assert env.api.act_as(bea).get("/notifications/settings").json()["weekly_summary_scope"] == "mine"


# --- Sending ---


class TestSending:
    def test_a_failed_send_is_not_logged_and_is_retried(self, env):
        _account(env, env.alice.id, "Livret", {_days_ago(70): "100"})
        _switch_on(env, env.alice.id, stale_valuation_enabled=True)
        down = FakeSender(fail=True)
        assert _run(env, down) == []
        with env.db() as db:
            assert db.query(NotificationLog).count() == 0
        down.fail = False
        assert len(_run(env, down, NOW + timedelta(hours=1))) == 1

    def test_each_channel_gets_it_once(self, env):
        _account(env, env.alice.id, "Livret", {_days_ago(70): "100"})
        _switch_on(env, env.alice.id, stale_valuation_enabled=True)
        mail, desktop = FakeSender("email"), FakeSender("desktop")
        _run(env, None, senders=[mail, desktop])
        _run(env, None, NOW + timedelta(hours=1), senders=[mail, desktop])
        assert (len(mail.sent), len(desktop.sent)) == (1, 1)

    def test_a_channel_that_cant_reach_the_user_sends_and_logs_nothing_until_it_can(self, env):
        _account(env, env.alice.id, "Livret", {_days_ago(70): "100"})
        _switch_on(env, env.alice.id, stale_valuation_enabled=True)
        mail = FakeSender("email", available=False)
        assert _run(env, mail) == []
        with env.db() as db:
            assert db.query(NotificationLog).count() == 0
        mail.available = True
        assert len(_run(env, mail, NOW + timedelta(hours=1))) == 1

    def test_old_log_rows_are_pruned(self, env, sender):
        with env.db() as db:
            db.add(NotificationLog(user_id=env.alice.id, kind="stale_valuation", key="old", channel="fake",
                                   sent_at=NOW - timedelta(days=400)))
            db.add(NotificationLog(user_id=env.alice.id, kind="stale_valuation", key="recent", channel="fake",
                                   sent_at=NOW - timedelta(days=10)))
            db.commit()
        _run(env, sender)
        with env.db() as db:
            assert [row.key for row in db.query(NotificationLog)] == ["recent"]


# --- No amounts in a headline ---


AMOUNT = re.compile(r"\d[\d\s.,]*\s*(€|\$|£|EUR|USD|GBP)|(€|\$|£)\s*\d|\d+[.,]\d{2}\b")


def _amounts(params: dict) -> set[str]:
    found = set()
    for value in params.values():
        if isinstance(value, Decimal):
            found |= {str(value), str(value.quantize(Decimal("0.01"))), f"{value:,.2f}"}
        elif isinstance(value, list):
            for item in value:
                found |= _amounts(item)
    return {a for a in found if a not in ("0", "0.00")}


def test_no_headline_holds_an_amount(env, sender):
    # One of each kind, from real data.
    _account(env, env.alice.id, "Livret", {_days_ago(70): "1234.56"})
    _account(env, env.alice.id, "PEA", {date(2026, 10, 1): "9876.54", date(2026, 11, 3): "10432.10"})
    client = env.client
    categories = {c["key"]: c["id"] for c in client.get("/cashflow/categories").json()}
    account = client.post("/accounts", json={"name": "Courant", "type": "checking"}).json()["id"]
    client.post("/envelopes", json={"name": "Restaurants", "target_amount": "150.00",
                                    "category_ids": [categories["food.restaurants"]]})
    client.post("/cashflow/transactions", json={"account_id": account, "date": "2026-11-02", "amount": "-192.10",
                                                "label": "CB", "category_id": categories["food.restaurants"]})
    _switch_on(env, env.alice.id, weekly_summary_enabled=True, envelope_overspent_enabled=True,
               stale_valuation_enabled=True)

    _run(env, sender)

    assert {n.kind for _, n, _ in sender.sent} == set(NotificationKind) - {NotificationKind.TEST}
    for _, notification, headline in sender.sent:
        amounts = _amounts(notification.params)
        if notification.kind != NotificationKind.STALE_VALUATION:  # it carries no amount at all
            assert amounts, notification.kind
        for text in (headline.title, headline.preview):
            assert not AMOUNT.search(text), text
            assert not any(amount in text for amount in amounts), text


# --- Settings API ---


class TestSettingsApi:
    def test_saves_and_reads_back(self, env):
        body = {"weekly_summary_enabled": True, "weekly_summary_day": 4, "weekly_summary_hour": 19,
                "weekly_summary_scope": "mine", "envelope_overspent_enabled": False,
                "stale_valuation_enabled": True, "stale_valuation_days": 90}
        read = {**body, "channels": [], "email_available": False, "email": None, "email_confirmed": False,
                "email_language": "en"}
        assert env.client.put("/notifications/settings", json=body).json() == read
        assert env.client.get("/notifications/settings").json() == read

    @pytest.mark.parametrize("change", [
        {"weekly_summary_day": 7}, {"weekly_summary_hour": 24}, {"weekly_summary_hour": -1},
        {"stale_valuation_days": 45}, {"weekly_summary_scope": "everyone"},
    ])
    def test_rejects_invalid_values(self, env, change):
        assert env.client.put("/notifications/settings", json=change).status_code == 422

    def test_household_scope_needs_a_household(self, env):
        response = env.client.put("/notifications/settings", json={"weekly_summary_scope": "household"})
        assert response.status_code == 422
        bea = env.api.create_user("bea")
        _household(env, env.alice, bea)
        assert env.client.put("/notifications/settings", json={"weekly_summary_scope": "household"}).status_code == 200

    def test_channels_lists_the_senders_that_can_reach_you(self, env, monkeypatch):
        monkeypatch.setattr(notifications, "_senders", [FakeSender("email"), FakeSender("sms", available=False)])
        assert env.client.get("/notifications/settings").json()["channels"] == ["email"]
        # Read-only: a PUT carrying it changes nothing.
        body = env.client.put("/notifications/settings", json={"channels": ["desktop"]}).json()
        assert body["channels"] == ["email"]

    def test_each_user_has_their_own(self, env):
        env.client.put("/notifications/settings", json={"stale_valuation_enabled": True})
        bob = env.api.create_user("bob")
        bob_client = env.api.act_as(bob)
        assert bob_client.get("/notifications/settings").json()["stale_valuation_enabled"] is False
        bob_client.put("/notifications/settings", json={"weekly_summary_enabled": True})
        env.api.act_as(env.alice)
        body = env.client.get("/notifications/settings").json()
        assert (body["stale_valuation_enabled"], body["weekly_summary_enabled"]) == (True, False)


# --- The desktop channel ---


@pytest.fixture
def desktop_channel(monkeypatch):
    """The desktop app's channel, as desktop_main registers it."""
    monkeypatch.setattr(notifications, "_senders", [DesktopSender()])
    return DesktopSender()


def _outbox(env, user_id: int | None = None) -> list[NotificationOutbox]:
    with env.db() as db:
        query = db.query(NotificationOutbox)
        if user_id is not None:
            query = query.filter_by(user_id=user_id)
        return query.order_by(NotificationOutbox.id).all()


class TestDesktopChannel:
    def test_a_notification_waits_in_the_outbox_once(self, env, desktop_channel):
        account = _account(env, env.alice.id, "Livret", {_days_ago(70): "100"})
        _switch_on(env, env.alice.id, stale_valuation_enabled=True)
        assert [s.channel for s in _run(env, None, senders=[desktop_channel])] == ["desktop"]
        _run(env, None, NOW + timedelta(hours=1), senders=[desktop_channel])
        [item] = _outbox(env)
        assert (item.kind, item.params, item.shown_at) == (
            "stale_valuation", {"account_id": account, "account_name": "Livret", "threshold": 60}, None)

    def test_the_outbox_never_holds_an_amount(self, env, desktop_channel):
        _account(env, env.alice.id, "Livret", {_days_ago(70): "1234.56"})
        _account(env, env.alice.id, "PEA", {date(2026, 10, 1): "9876.54", date(2026, 11, 3): "10432.10"})
        client = env.client
        categories = {c["key"]: c["id"] for c in client.get("/cashflow/categories").json()}
        account = client.post("/accounts", json={"name": "Courant", "type": "checking"}).json()["id"]
        client.post("/envelopes", json={"name": "Restaurants", "target_amount": "150.00",
                                        "category_ids": [categories["food.restaurants"]]})
        client.post("/cashflow/transactions", json={"account_id": account, "date": "2026-11-02", "amount": "-192.10",
                                                    "label": "CB", "category_id": categories["food.restaurants"]})
        _switch_on(env, env.alice.id, weekly_summary_enabled=True, envelope_overspent_enabled=True,
                   stale_valuation_enabled=True)
        spy = FakeSender()
        _run(env, None, senders=[spy, desktop_channel])

        items = _outbox(env)
        assert {i.kind for i in items} == {"weekly_summary", "envelope_overspent", "stale_valuation"}
        amounts = set().union(*(_amounts(n.params) for _, n, _ in spy.sent))
        for item in items:
            text = repr(item.params)
            assert not any(amount in text for amount in amounts), item.kind
            assert not any(isinstance(v, (Decimal, float)) for v in item.params.values()), item.kind

    def test_the_weekly_summary_says_direction_and_percent(self):
        def summary(net_worth, week, month):
            return desktop_params(Notification("k", NotificationKind.WEEKLY_SUMMARY, {
                "scope": "mine", "currency": "EUR", "net_worth": Decimal(net_worth), "week_change": Decimal(week),
                "month_change": Decimal(month), "moves": []}))

        assert summary(7960, 260, 250) == {"scope": "mine", "week_direction": "up", "week_percent": "3.4",
                                           "month_direction": "up", "month_percent": "3.2"}
        down = summary(900, -100, 0)
        assert (down["week_direction"], down["week_percent"]) == ("down", "-10.0")
        assert (down["month_direction"], down["month_percent"]) == ("flat", "0.0")
        # From zero or below, a percentage means nothing: the direction alone.
        assert summary(50, 100, 0)["week_percent"] is None

    def test_the_settings_list_the_channel(self, env, desktop_channel):
        assert env.client.get("/notifications/settings").json()["channels"] == ["desktop"]


class TestOutboxApi:
    @pytest.fixture
    def items(self, env):
        bob = env.api.create_user("bob")
        with env.db() as db:
            rows = [NotificationOutbox(user_id=uid, kind="test", params={}, created_at=desktop.utcnow())
                    for uid in (env.alice.id, env.alice.id, bob.id)]
            db.add_all(rows)
            db.commit()
            return SimpleNamespace(bob=bob, alice_ids=[rows[0].id, rows[1].id], bob_id=rows[2].id)

    def test_lists_only_your_items_not_shown(self, env, items):
        assert [i["id"] for i in env.client.get("/notifications/outbox").json()] == items.alice_ids

    def test_shown_items_are_not_listed_again(self, env, items):
        assert env.client.post("/notifications/outbox/shown", json={"ids": items.alice_ids[:1]}).status_code == 204
        assert [i["id"] for i in env.client.get("/notifications/outbox").json()] == items.alice_ids[1:]

    def test_another_users_items_cant_be_marked(self, env, items):
        env.client.post("/notifications/outbox/shown", json={"ids": [items.bob_id]})
        assert [i["id"] for i in env.api.act_as(items.bob).get("/notifications/outbox").json()] == [items.bob_id]

    def test_old_items_go(self, env, items, monkeypatch):
        env.client.post("/notifications/outbox/shown", json={"ids": items.alice_ids[:1]})
        later = desktop.utcnow() + timedelta(days=8)
        monkeypatch.setattr(desktop, "utcnow", lambda: later)
        assert env.client.get("/notifications/outbox").json() == []  # unshown for over 7 days
        assert len(_outbox(env, env.alice.id)) == 1  # shown 8 days ago: kept for 30
        monkeypatch.setattr(desktop, "utcnow", lambda: later + timedelta(days=30))
        env.client.get("/notifications/outbox")
        assert _outbox(env, env.alice.id) == []


class TestSendATest:
    def test_needs_a_channel(self, env):
        assert env.client.post("/notifications/test").status_code == 409

    def test_queues_a_sample_and_is_never_logged(self, env, desktop_channel):
        for _ in range(2):
            assert env.client.post("/notifications/test").json() == {"channels": ["desktop"]}
        assert [(i["kind"], i["params"]) for i in env.client.get("/notifications/outbox").json()] == [
            ("test", {}), ("test", {})]
        with env.db() as db:
            assert db.query(NotificationLog).count() == 0
