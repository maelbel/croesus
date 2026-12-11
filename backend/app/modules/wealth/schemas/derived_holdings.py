from pydantic import BaseModel, Field

from app.modules.wealth.schemas.position_import import HoldingChange, MissingHolding


class DerivedHoldingsPreview(BaseModel):
    """The holdings the operations ledger gives, against the account's current ones. Nothing is
    saved until derived mode is turned on."""

    enabled: bool = Field(description="Whether the account's holdings are already computed from its operations")
    operation_count: int
    added_count: int
    changed_count: int
    unchanged_count: int
    removed_count: int = Field(description="Holdings the ledger doesn't hold: turning it on removes them")
    holdings: list[HoldingChange]
    missing: list[MissingHolding]
    incomplete: list[str] = Field(
        description="Securities sold beyond what the ledger saw bought: it starts after their first buys, "
        "so their quantity may be wrong"
    )


class DerivedHoldingsApplied(BaseModel):
    added_count: int
    changed_count: int
    removed_count: int
