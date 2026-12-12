"""What the Insights app adds to Pulse (see app/platform/pulse.py)."""

from datetime import date

from sqlalchemy.orm import Session

from app.modules.insights import checks
from app.modules.insights.models import InsightsSettings
from app.modules.insights.service import NEAR_CEILING, ceilings
from app.modules.insights.wrappers import wrapper_statuses
from app.modules.wealth.services.holdings import Holdings, holdings_for
from app.platform.pulse import PulseItem, PulseLevel, register_pulse_provider

APP_ID = "insights"


def insights_pulse(db: Session, user_id: int, on: date) -> list[PulseItem]:
    """Pulse is always yours: Insights' items over what you own."""
    return insights_items(db, holdings_for(db, user_id), on)


def insights_items(db: Session, holdings: Holdings, on: date, household: bool = False) -> list[PulseItem]:
    """The practice checks, warnings first: one holding over a third of your assets, a tax wrapper
    at or near its ceiling; an emergency fund over 12 months of spending, a mortgage costing more
    than your investments return, investments over 2 points a year behind the chosen benchmark, and
    a wrapper you said you're eligible for left unused.
    Percentages go as percents (36.40 for 36.4%), so they keep their precision as Pulse params.

    `household` (#205): over a household's holdings, only the checks that make sense for several
    people's money together. Tax wrappers and their ceilings are per person, and the emergency fund
    compares with spending, which is each person's own Cash flow."""
    items = []
    for h in checks.concentrations(db, holdings):
        items.append(PulseItem(
            f"holding_concentration:{(h.symbol or h.name).upper()}", "holding_concentration", PulseLevel.WARNING,
            {"name": h.name, "symbol": h.symbol, "account_id": h.account_id, "value": h.value, "total_assets": h.total_assets,
             "share": h.share * 100},
        ))
    for c in [] if household else ceilings(db, holdings):
        if c.ratio < NEAR_CEILING:
            continue
        kind = "ceiling_reached" if c.left == 0 else "ceiling_near"
        items.append(PulseItem(
            f"{kind}:{c.account.id}", kind, PulseLevel.WARNING,
            {"account_id": c.account.id, "account_name": c.account.name, "account_type": c.account.type.value,
             "used": c.used, "ceiling": c.ceiling, "left": c.left, "currency": c.account.currency.value},
        ))
    fund = None if household else checks.emergency_fund_too_large(db, holdings, on)
    if fund is not None:
        items.append(PulseItem(
            "emergency_fund_large", "emergency_fund_large", PulseLevel.HINT,
            {"months": fund.months, "balance": fund.balance, "monthly_spending": fund.monthly_spending,
             "accounts": ", ".join(fund.accounts)},
        ))
    for m in checks.mortgages_above_return(db, holdings, on):
        items.append(PulseItem(
            f"mortgage_above_return:{m.liability.id}", "mortgage_above_return", PulseLevel.HINT,
            {"liability_id": m.liability.id, "liability_name": m.liability.name, "rate": m.rate * 100, "yours": m.yours * 100,
             "since": m.since},
        ))
    behind = checks.behind_benchmark(db, holdings, on)
    if behind is not None:
        items.append(PulseItem(
            "benchmark_behind", "benchmark_behind", PulseLevel.HINT,
            {"benchmark_kind": behind.benchmark.kind.value, "benchmark": behind.benchmark.label, "yours": behind.yours * 100,
             "theirs": behind.theirs * 100, "gap": behind.gap * 100, "since": behind.since},
        ))
    # A wrapper you said you're eligible for (today, only the LEP asks), not opened or left empty.
    settings = db.query(InsightsSettings).filter(InsightsSettings.user_id == holdings.user_id).first()
    for w in [] if household else wrapper_statuses(db, holdings, settings):
        if w.eligible and w.status != "opened" and not w.hidden:
            items.append(PulseItem(
                f"wrapper_unused:{w.wrapper.key}", "wrapper_unused", PulseLevel.HINT,
                {"wrapper": w.wrapper.key, "status": w.status, "ceiling": w.wrapper.ceiling},
            ))
    return items


def register_pulse() -> None:
    register_pulse_provider(APP_ID, insights_pulse)
