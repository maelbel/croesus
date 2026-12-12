from dataclasses import asdict
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.household import SCOPE_DESCRIPTION, Scope
from app.core.users import User
from app.modules.insights import benchmark, service, wrappers
from app.modules.insights.models import BenchmarkKind, InsightsSettings
from app.modules.insights.pulse import APP_ID, insights_items
from app.modules.insights.schemas import (
    BenchmarkAccountRead,
    BenchmarkChoice,
    BenchmarkPointRead,
    BenchmarkRead,
    CeilingRead,
    CheckRead,
    InsightsRead,
    InvestmentRead,
    InvestmentsRead,
    OperationsSummaryRead,
    PerRules,
    ProjectionChoices,
    ProjectionRead,
    WrapperChoices,
    WrapperRead,
    WrappersRead,
)
from app.modules.wealth.models import AccountType
from app.modules.wealth.services.holdings import Holdings, holdings_for
from app.modules.wealth.services.price_history import (
    PriceHistoryUnavailableError,
    UnknownSymbolError,
    daily_closes,
)
from app.platform.pulse import LEVEL_ORDER, pulse_items

router = APIRouter(prefix="/insights", tags=["insights"])


def _operations_read(summary: service.OperationsSummary | None) -> OperationsSummaryRead | None:
    return OperationsSummaryRead(**asdict(summary)) if summary is not None else None


@router.get("", response_model=InsightsRead)
def get_insights(
    scope: Scope = Query(Scope.MINE, description=SCOPE_DESCRIPTION),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Contributions vs performance across investment accounts, and each tax wrapper against its
    deposit ceiling. In household scope, tax wrappers and their ceilings are null: they're per person."""
    household = scope == Scope.HOUSEHOLD
    holdings = holdings_for(db, user.id, scope)
    items = service.investments(db, holdings)
    value, paid_in, unconverted = service.investment_totals(db, items)
    investments = InvestmentsRead(
        currency=get_settings().reference_currency,
        value=value,
        paid_in=paid_in,
        market=value - paid_in,
        counted=sum(1 for i in items if i.paid_in is not None and i.value is not None and i.account.id not in unconverted),
        unconverted=unconverted,
        accounts=[
            InvestmentRead(
                account_id=i.account.id,
                account_name=i.account.name,
                account_type=i.account.type,
                currency=i.account.currency,
                value=i.value,
                paid_in=i.paid_in,
                market=i.value - i.paid_in if i.value is not None and i.paid_in is not None else None,
            )
            for i in items
        ],
        operations=_operations_read(service.operations_summary(db, holdings, datetime.now(UTC).date())),
    )
    ceilings = [
        CeilingRead(
            account_id=c.account.id,
            account_name=c.account.name,
            account_type=c.account.type,
            savings_kind=c.account.savings_kind,
            ceiling=c.ceiling,
            used=c.used,
            left=c.left,
            ratio=c.ratio.quantize(service.CENT / 100),
            basis=c.basis,
            balance=c.balance,
            opened_at=c.account.opened_at,
            five_years=service.five_years_after(c.account.opened_at) if c.account.type == AccountType.PEA else None,
        )
        for c in service.ceilings(db, holdings)
    ] if not household else None
    return InsightsRead(investments=investments, ceilings=ceilings, wrappers=None if household else _wrappers(db, user),
                        projection=_projection(db, user), checks=_household_checks(db, holdings) if household else _checks(db, user))


def _param(value):
    if isinstance(value, Decimal):
        return str(value.quantize(Decimal("0.01")))
    if isinstance(value, date):
        return value.isoformat()
    return value


# What Checks lists besides Insights' own items: other apps' observations about the same practices.
OTHER_CHECKS = {"accounts": {"stale_valuation"}, "envelopes": {"envelope_overspent"}}


def _checks(db: Session, user: User) -> list[CheckRead]:
    """Every visible app's practice checks, warnings first, as Pulse ranks them."""
    items = pulse_items(db, user.id, datetime.now(UTC).date(), {APP_ID, *OTHER_CHECKS})
    return [
        CheckRead(app=i.app, id=i.item.id, kind=i.item.kind, level=i.item.level.value,
                  params={k: _param(v) for k, v in i.item.params.items()})
        for i in items
        if i.app == APP_ID or i.item.kind in OTHER_CHECKS[i.app]
    ]


def _household_checks(db: Session, holdings: Holdings) -> list[CheckRead]:
    """The Insights checks that make sense over a household's money together, warnings first. Other
    apps' checks (stale valuations, overspent envelopes) stay each person's own, in Mine."""
    items = sorted(insights_items(db, holdings, datetime.now(UTC).date(), household=True), key=lambda i: LEVEL_ORDER[i.level])
    return [CheckRead(app=APP_ID, id=i.id, kind=i.kind, level=i.level.value, params={k: _param(v) for k, v in i.params.items()})
            for i in items]


def _wrappers(db: Session, user: User) -> WrappersRead:
    return WrappersRead(
        items=[
            WrapperRead(key=w.wrapper.key, status=w.status, ceiling=w.wrapper.ceiling, income_tested=w.wrapper.income_tested,
                        eligible=w.eligible, hidden=w.hidden)
            for w in wrappers.wrapper_statuses(db, holdings_for(db, user.id), _settings(db, user))
        ],
        per=PerRules(income_share=wrappers.PER_INCOME_SHARE, floor=wrappers.PER_FLOOR, cap=wrappers.PER_CAP, year=2026),
    )


@router.put("/wrappers", response_model=WrappersRead)
def set_wrapper_choices(choices: WrapperChoices, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Whether you're eligible for a LEP, and which wrappers are \"Not for me\"."""
    if choices.hidden is not None and not set(choices.hidden) <= wrappers.KEYS:
        raise HTTPException(422, f"Unknown wrappers: {sorted(set(choices.hidden) - wrappers.KEYS)}")
    settings = _settings(db, user)
    if settings is None:
        settings = InsightsSettings(user_id=user.id, benchmark_kind=BenchmarkKind.INDEX, hidden_wrappers=[])
        db.add(settings)
    if choices.lep_eligible is not None:
        settings.lep_eligible = choices.lep_eligible
    if choices.hidden is not None:
        settings.hidden_wrappers = sorted(set(choices.hidden))
    db.commit()
    return _wrappers(db, user)


def _settings(db: Session, user: User) -> InsightsSettings | None:
    return db.query(InsightsSettings).filter(InsightsSettings.user_id == user.id).first()


def _rate(value: float | None) -> Decimal | None:
    return Decimal(str(round(value, 4))) if value is not None else None


@router.get("/benchmark", response_model=BenchmarkRead)
def get_benchmark(
    account_id: int | None = None,
    scope: Scope = Query(Scope.MINE, description=SCOPE_DESCRIPTION),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Your investments' return next to the same money, paid in on the same days, in the chosen
    benchmark — overall, or for one account."""
    settings = _settings(db, user)
    result = benchmark.compare(db, holdings_for(db, user.id, scope), settings, account_id)
    chosen = result.benchmark
    yours, theirs = _rate(result.yours), _rate(result.theirs)
    return BenchmarkRead(
        choice=BenchmarkChoice(kind=chosen.kind, index=chosen.key, symbol=chosen.symbol if chosen.kind == BenchmarkKind.SYMBOL else None,
                               rate=chosen.rate),
        label=chosen.label,
        symbol=chosen.symbol,
        currency=result.currency,
        account_id=account_id if any(a.id == account_id for a in result.accounts) else None,
        accounts=[BenchmarkAccountRead(account_id=a.id, account_name=a.name, account_type=a.type) for a in result.accounts],
        since=result.since,
        yearly=result.yearly,
        yours=yours,
        benchmark_return=theirs,
        gap=yours - theirs if yours is not None and theirs is not None else None,
        value=result.value,
        paid_in=result.paid_in,
        opening=result.opening,
        benchmark_value=result.benchmark_value,
        available=result.available,
        points=[BenchmarkPointRead(date=p.day, value=p.value, paid_in=p.paid_in, benchmark=p.benchmark) for p in result.points],
    )


@router.put("/benchmark", response_model=BenchmarkChoice)
def set_benchmark(choice: BenchmarkChoice, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Chooses what Insights compares your investments with."""
    if choice.kind == BenchmarkKind.INDEX:
        if choice.index not in benchmark.INDEXES:
            raise HTTPException(422, f"Unknown index {choice.index!r}")
        stored_symbol, stored_rate = choice.index, None
    elif choice.kind == BenchmarkKind.SYMBOL:
        if not choice.symbol:
            raise HTTPException(422, "A symbol is needed")
        symbol = choice.symbol.upper()
        try:
            daily_closes(db, symbol, datetime.now(UTC).date())
        except UnknownSymbolError:
            raise HTTPException(422, f"Yahoo Finance doesn't know the symbol {symbol!r}") from None
        except PriceHistoryUnavailableError:
            pass  # Can't check now; it's shown as unavailable until Yahoo answers.
        stored_symbol, stored_rate = symbol, None
    else:
        if choice.rate is None:
            raise HTTPException(422, "A rate is needed")
        stored_symbol, stored_rate = None, choice.rate

    settings = _settings(db, user)
    if settings is None:
        settings = InsightsSettings(user_id=user.id, benchmark_kind=choice.kind)
        db.add(settings)
    settings.benchmark_kind = choice.kind
    settings.benchmark_symbol = stored_symbol
    settings.benchmark_rate = stored_rate
    db.commit()
    chosen = benchmark.benchmark_of(settings)
    return BenchmarkChoice(kind=chosen.kind, index=chosen.key,
                           symbol=chosen.symbol if chosen.kind == BenchmarkKind.SYMBOL else None, rate=chosen.rate)


DEFAULT_RETURN = Decimal("0.03")


def _projection(db: Session, user: User) -> ProjectionRead:
    settings = _settings(db, user)
    return ProjectionRead(
        target=settings.projection_target if settings else None,
        saving=settings.projection_saving if settings else None,
        rate=settings.projection_return if settings else None,
        default_rate=DEFAULT_RETURN,
    )


@router.put("/projection", response_model=ProjectionRead)
def set_projection_choices(choices: ProjectionChoices, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The net worth projection's target, monthly saving and yearly return. A field sent as null goes
    back to its default; a field not sent is kept."""
    settings = _settings(db, user)
    if settings is None:
        settings = InsightsSettings(user_id=user.id, benchmark_kind=BenchmarkKind.INDEX, hidden_wrappers=[])
        db.add(settings)
    sent = choices.model_fields_set
    if "target" in sent:
        settings.projection_target = choices.target
    if "saving" in sent:
        settings.projection_saving = choices.saving
    if "rate" in sent:
        settings.projection_return = choices.rate
    db.commit()
    return _projection(db, user)
