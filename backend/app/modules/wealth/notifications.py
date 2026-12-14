"""What the accounts app sends as notifications (see app/platform/notifications.py)."""

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.users import User, shown_name
from app.modules.wealth.models import Account
from app.modules.wealth.pulse import APP_ID, stale_valuations
from app.modules.wealth.services.holdings import holdings_for
from app.modules.wealth.services.networth import account_values_on, liabilities_on
from app.platform.notifications import (
    Notification,
    NotificationKind,
    NotificationSettings,
    register_notification_rule,
    summary_scope,
    week_key,
)

LARGEST_MOVES = 3


def stale_accounts(db: Session, settings: NotificationSettings, on: date) -> list[Notification]:
    """Accounts the user owns not valued for more than their threshold. Never an account shared with
    them: the reminder goes to its owner only. Sent again only after a new valuation goes stale, or
    for a new threshold."""
    threshold = settings.stale_valuation_days
    return [
        Notification(f"stale_valuation:{item.params['account_id']}:{item.params['last_date']}:{threshold}",
                     NotificationKind.STALE_VALUATION, {**item.params, "threshold": threshold})
        for item in stale_valuations(db, settings.user_id, on, timedelta(days=threshold))
        if item.kind == "stale_valuation"
    ]


def weekly_summary(db: Session, settings: NotificationSettings, on: date) -> list[Notification]:
    """Net worth today, its change over the week and since the 1st of the month, and the accounts
    that moved most this week, over what the user sees in the summary's scope (the same holdings as
    the dashboard). Nothing when there's nothing to sum up."""
    scope = summary_scope(db, settings)
    holdings = holdings_for(db, settings.user_id, scope)
    if not holdings.account_ids and not holdings.liability_ids:
        return []
    currency = get_settings().reference_currency
    week_ago, month_start = on - timedelta(days=7), on.replace(day=1)

    def net_worth(values: dict[int, Decimal], day: date) -> Decimal:
        return sum(values.values(), Decimal(0)) - liabilities_on(db, holdings, day, currency)

    now_values = account_values_on(db, holdings, on, currency)
    week_values = account_values_on(db, holdings, week_ago, currency)
    month_values = account_values_on(db, holdings, month_start, currency)
    total = net_worth(now_values, on)

    changes = {
        account_id: now_values.get(account_id, Decimal(0)) - week_values.get(account_id, Decimal(0))
        for account_id in now_values.keys() | week_values.keys()
    }
    largest = sorted((i for i, change in changes.items() if change), key=lambda i: (-abs(changes[i]), i))[:LARGEST_MOVES]
    accounts = {a.id: a for a in db.query(Account).filter(Account.id.in_(largest))}
    owners = {u.id: u for u in db.query(User).filter(User.id.in_({a.user_id for a in accounts.values()}))}
    moves = [
        {
            "account_id": account_id,
            "account_name": accounts[account_id].name,
            # Another member's shared account says whose it is, as on screen.
            "owner": None if accounts[account_id].user_id == settings.user_id else shown_name(owners[accounts[account_id].user_id]),
            "change": changes[account_id],
        }
        for account_id in largest
    ]
    return [Notification(
        f"weekly_summary:{week_key(on)}",
        NotificationKind.WEEKLY_SUMMARY,
        {
            "scope": scope.value,
            "currency": currency,
            "net_worth": total,
            "week_change": total - net_worth(week_values, week_ago),
            "month_change": total - net_worth(month_values, month_start),
            "moves": moves,
        },
    )]


def register_notifications() -> None:
    register_notification_rule(APP_ID, NotificationKind.WEEKLY_SUMMARY, weekly_summary)
    register_notification_rule(APP_ID, NotificationKind.STALE_VALUATION, stale_accounts)
