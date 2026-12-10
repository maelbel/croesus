"""A positions file against the account's holdings: preview, then confirm, then undo.

Both preview and confirm run plan_positions() on the uploaded bytes, so the review shows exactly
what confirming saves, and the file never has to be kept between the two requests.

Each position is matched with a holding by ISIN, then symbol, then exact name, each holding at
most once, never across two different ISINs. A matched holding takes the file's quantity and unit
cost (it keeps its own unit cost when the file has none, as OFX doesn't); an unmatched position is
added. Holdings that aren't in the file are only listed: confirm removes those the user ticked.

The file's price fills a holding's price only while it has no market price (price_updated_at,
which only the price job sets, is empty), so fetched prices always win.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.modules.wealth.models import (
    Account,
    AccountType,
    Asset,
    AssetClass,
    PositionCsvLayout,
    PositionImport,
)
from app.modules.wealth.schemas.position_import import (
    PositionCsvLayout as PositionCsvLayoutSettings,
)
from app.modules.wealth.services.holdings_valuation import (
    sync_account_valuation_from_holdings,
)
from app.modules.wealth.services.position_import.csv import read_positions_csv
from app.modules.wealth.services.position_import.ofx import parse_positions_ofx
from app.modules.wealth.services.position_import.statement import (
    ParsedPosition,
    PositionStatement,
    merge_duplicates,
)
from app.platform.file_import.errors import ImportFileError
from app.platform.file_import.ofx import is_ofx_file

POSITION_ACCOUNT_TYPES = frozenset({AccountType.PEA, AccountType.BROKERAGE, AccountType.PER, AccountType.CRYPTO})
UNDO_WINDOW = timedelta(days=30)


@dataclass(frozen=True)
class PlannedHolding:
    status: str  # "added" | "changed" | "unchanged"
    position: ParsedPosition
    asset: Asset | None  # the holding it updates; None when added
    matched_by: str | None  # "isin" | "symbol" | "name"
    asset_class: AssetClass
    quantity: Decimal
    unit_cost: Decimal

    @property
    def unit_cost_from_price(self) -> bool:
        return self.asset is None and self.position.unit_cost is None

    @property
    def previous_quantity(self) -> Decimal | None:
        return self.asset.quantity if self.asset is not None else None

    @property
    def previous_unit_cost(self) -> Decimal | None:
        return self.asset.unit_cost if self.asset is not None else None

    @property
    def isin(self) -> str | None:
        return self.position.isin or (self.asset.isin if self.asset is not None else None)

    @property
    def symbol(self) -> str | None:
        return (self.asset.symbol if self.asset is not None else None) or self.position.symbol

    @property
    def unpriced(self) -> bool:
        """An ISIN alone gives the price job nothing to fetch."""
        return bool(self.isin) and not self.symbol


@dataclass
class PositionPlan:
    statement: PositionStatement
    holdings: list[PlannedHolding] = field(default_factory=list)
    missing: list[Asset] = field(default_factory=list)

    def count(self, status: str) -> int:
        return sum(holding.status == status for holding in self.holdings)


# --- Reading the file --------------------------------------------------------------------------


def parse_position_file(data: bytes, file_name: str, layout: PositionCsvLayoutSettings | None) -> PositionStatement:
    if is_ofx_file(data, file_name):
        return parse_positions_ofx(data)
    if layout is None:
        raise ImportFileError("This is a CSV file: choose how to read its columns first.")
    return read_positions_csv(data, layout)


# --- Planning ----------------------------------------------------------------------------------


class _Holdings:
    """The account's holdings, looked up by ISIN, symbol and name, each matched at most once."""

    def __init__(self, assets: list[Asset]) -> None:
        self.assets = assets
        self.taken: set[int] = set()

    def match(self, position: ParsedPosition) -> tuple[Asset, str] | tuple[None, None]:
        rules = (
            ("isin", position.isin, lambda asset: asset.isin),
            ("symbol", position.symbol, lambda asset: (asset.symbol or "").upper() or None),
            ("name", position.name, lambda asset: asset.name),
        )
        for how, wanted, key in rules:
            if wanted is None:
                continue
            for asset in self.assets:
                if asset.id in self.taken or key(asset) != wanted:
                    continue
                if position.isin and asset.isin and asset.isin != position.isin:
                    continue  # same ticker or name, different security
                self.taken.add(asset.id)
                return asset, how
        return None, None

    def unmatched(self) -> list[Asset]:
        return [asset for asset in self.assets if asset.id not in self.taken]


def _new_asset_class(account: Account, position: ParsedPosition) -> AssetClass:
    if account.type == AccountType.CRYPTO:
        return AssetClass.CRYPTO
    return position.asset_class or AssetClass.OTHER


def _plan_holding(account: Account, holdings: _Holdings, position: ParsedPosition) -> PlannedHolding:
    asset, matched_by = holdings.match(position)
    if asset is None:
        return PlannedHolding(
            status="added",
            position=position,
            asset=None,
            matched_by=None,
            asset_class=_new_asset_class(account, position),
            quantity=position.quantity,
            unit_cost=position.cost_or_price,
        )
    unit_cost = position.unit_cost if position.unit_cost is not None else asset.unit_cost
    changed = position.quantity != asset.quantity or unit_cost != asset.unit_cost
    return PlannedHolding(
        status="changed" if changed else "unchanged",
        position=position,
        asset=asset,
        matched_by=matched_by,
        asset_class=asset.asset_class,
        quantity=position.quantity,
        unit_cost=unit_cost,
    )


def plan_positions(
    db: Session, account: Account, data: bytes, file_name: str = "", layout: PositionCsvLayoutSettings | None = None
) -> PositionPlan:
    """Read the file and compare it with the account's holdings; writes nothing. Raises
    ImportFileError for a file that can't be imported at all."""
    statement = parse_position_file(data, file_name, layout)
    if statement.currency and statement.currency.upper() != account.currency.value:
        raise ImportFileError(
            f"The file is in {statement.currency.upper()} but the account is in {account.currency.value}."
        )
    holdings = _Holdings(db.query(Asset).filter(Asset.account_id == account.id).order_by(Asset.id).all())
    plan = PositionPlan(statement=statement)
    plan.holdings = [_plan_holding(account, holdings, position) for position in merge_duplicates(statement.positions)]
    plan.missing = holdings.unmatched()
    return plan


# --- Saving and undoing ------------------------------------------------------------------------

_SNAPSHOT_DECIMALS = ("quantity", "unit_cost", "current_price")
_SNAPSHOT_DATETIMES = ("price_updated_at", "created_at", "updated_at")
_SNAPSHOT_TEXT = ("name", "symbol", "isin")


def _snapshot(asset: Asset) -> dict:
    saved: dict = {"id": asset.id, "asset_class": asset.asset_class.value}
    saved |= {name: getattr(asset, name) for name in _SNAPSHOT_TEXT}
    saved |= {name: _text(getattr(asset, name)) for name in (*_SNAPSHOT_DECIMALS, *_SNAPSHOT_DATETIMES)}
    return saved


def _text(value: Decimal | datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat() if isinstance(value, datetime) else str(value)


def _restore(db: Session, record: PositionImport, saved: dict) -> None:
    """Put a holding back as `saved` describes it, under its own id unless that id is now another
    holding's."""
    asset = db.get(Asset, saved["id"])
    if asset is None:
        asset = Asset(id=saved["id"], user_id=record.user_id, account_id=record.account_id)
        db.add(asset)
    elif asset.account_id != record.account_id:
        asset = Asset(user_id=record.user_id, account_id=record.account_id)
        db.add(asset)
    asset.asset_class = AssetClass(saved["asset_class"])
    for name in _SNAPSHOT_TEXT:
        setattr(asset, name, saved[name])
    for name in _SNAPSHOT_DECIMALS:
        setattr(asset, name, Decimal(saved[name]) if saved[name] is not None else None)
    for name in _SNAPSHOT_DATETIMES:
        setattr(asset, name, datetime.fromisoformat(saved[name]) if saved[name] is not None else None)


def _apply(holding: PlannedHolding, asset: Asset) -> None:
    position = holding.position
    asset.quantity = holding.quantity
    asset.unit_cost = holding.unit_cost
    if not asset.isin and position.isin:
        asset.isin = position.isin
    if not asset.symbol and position.symbol:
        asset.symbol = position.symbol
    if position.price is not None and asset.price_updated_at is None and asset.current_price != position.price:
        asset.current_price = position.price


def commit_positions(
    db: Session,
    account: Account,
    plan: PositionPlan,
    file_name: str,
    remove_ids: set[int],
    layout: PositionCsvLayoutSettings | None = None,
) -> PositionImport:
    """Apply the plan, removing the missing holdings in `remove_ids`, and keep what the holdings
    were for undo. Raises ImportFileError if `remove_ids` names a holding that is in the file."""
    missing = {asset.id: asset for asset in plan.missing}
    if not remove_ids <= missing.keys():
        raise ImportFileError("Only holdings that aren't in the file can be removed.")
    removed = [missing[asset_id] for asset_id in sorted(remove_ids)]
    matched = [holding for holding in plan.holdings if holding.asset is not None]
    before = [_snapshot(asset) for asset in (*(h.asset for h in matched), *removed)]

    for holding in matched:
        _apply(holding, holding.asset)
    added = [
        Asset(
            user_id=account.user_id,
            account_id=account.id,
            name=holding.position.name,
            symbol=holding.position.symbol,
            isin=holding.position.isin,
            asset_class=holding.asset_class,
            quantity=holding.quantity,
            unit_cost=holding.unit_cost,
            current_price=holding.position.price,
        )
        for holding in plan.holdings
        if holding.asset is None
    ]
    db.add_all(added)
    for asset in removed:
        db.delete(asset)
    db.flush()

    if plan.statement.format == "csv" and layout is not None:
        save_position_layout(db, account, layout)
    record = PositionImport(
        user_id=account.user_id,
        account_id=account.id,
        file_name=file_name,
        format=plan.statement.format,
        added_count=len(added),
        changed_count=plan.count("changed"),
        removed_count=len(removed),
        unchanged_count=plan.count("unchanged"),
        rejected_count=len(plan.statement.rejected),
        before={"added_ids": [asset.id for asset in added], "assets": before},
    )
    db.add(record)
    db.flush()
    sync_account_valuation_from_holdings(db, account.id)
    return record


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def can_undo(record: PositionImport, now: datetime | None = None) -> bool:
    return record.undone_at is None and (now or _now()) - record.imported_at <= UNDO_WINDOW


def has_later_import(db: Session, record: PositionImport) -> bool:
    """Whether a later import of the same account is still in place: undoing this one first would
    overwrite what that one did."""
    return (
        db.query(PositionImport.id)
        .filter(
            PositionImport.account_id == record.account_id,
            PositionImport.id > record.id,
            PositionImport.undone_at.is_(None),
        )
        .first()
        is not None
    )


def undo_positions(db: Session, record: PositionImport) -> None:
    """Put the account's holdings back as they were before the import: the holdings it added go,
    and those it changed or removed get their values back, edited since or not."""
    for asset_id in record.before["added_ids"]:
        asset = db.get(Asset, asset_id)
        if asset is not None and asset.account_id == record.account_id:
            db.delete(asset)
    db.flush()
    for saved in record.before["assets"]:
        _restore(db, record, saved)
    record.undone_at = _now()
    db.flush()
    sync_account_valuation_from_holdings(db, record.account_id)


# --- Remembered CSV layouts --------------------------------------------------------------------


def save_position_layout(db: Session, account: Account, layout: PositionCsvLayoutSettings) -> PositionCsvLayout:
    saved = db.query(PositionCsvLayout).filter(PositionCsvLayout.account_id == account.id).one_or_none()
    if saved is None:
        saved = PositionCsvLayout(user_id=account.user_id, account_id=account.id, settings=layout.model_dump())
        db.add(saved)
    else:
        saved.settings = layout.model_dump()
    db.flush()
    return saved


def saved_position_layout(db: Session, account: Account) -> PositionCsvLayoutSettings | None:
    saved = db.query(PositionCsvLayout).filter(PositionCsvLayout.account_id == account.id).one_or_none()
    if saved is None:
        return None
    try:
        return PositionCsvLayoutSettings.model_validate(saved.settings)
    except ValueError:
        return None  # saved by an older version with different rules: start over
