from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.cashflow.models import LabelOperator


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    parent_id: int | None = None


class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    parent_id: int | None = None
    position: int | None = Field(default=None, ge=0)


class CategoryRead(BaseModel):
    """`key` identifies a default category for translation; `name` is set once the user names or
    renames it and then takes precedence."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    parent_id: int | None
    key: str | None
    name: str | None
    position: int


NO_ACTION = "A rule must set a category, a payee, a contribution or a repayment."


def has_action(rule) -> bool:
    return any(
        getattr(rule, field) is not None
        for field in ("category_id", "payee_id", "contribution_account_id", "repayment_liability_id")
    )


class RuleBase(BaseModel):
    label_operator: LabelOperator
    label_value: str = Field(min_length=1, max_length=200)
    amount_min: Decimal | None = Field(default=None, max_digits=14, decimal_places=2)
    amount_max: Decimal | None = Field(default=None, max_digits=14, decimal_places=2)
    account_id: int | None = None
    category_id: int | None = None
    payee_id: int | None = None
    contribution_account_id: int | None = None
    repayment_liability_id: int | None = None
    enabled: bool = True

    @model_validator(mode="after")
    def _check_rule(self) -> "RuleBase":
        if self.amount_min is not None and self.amount_max is not None and self.amount_min > self.amount_max:
            raise ValueError("The minimum amount is above the maximum.")
        if not has_action(self):
            raise ValueError(NO_ACTION)
        return self


class RuleCreate(RuleBase):
    pass


class RuleUpdate(BaseModel):
    label_operator: LabelOperator | None = None
    label_value: str | None = Field(default=None, min_length=1, max_length=200)
    amount_min: Decimal | None = Field(default=None, max_digits=14, decimal_places=2)
    amount_max: Decimal | None = Field(default=None, max_digits=14, decimal_places=2)
    account_id: int | None = None
    category_id: int | None = None
    payee_id: int | None = None
    contribution_account_id: int | None = None
    repayment_liability_id: int | None = None
    enabled: bool | None = None


class RuleRead(RuleBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    position: int
    created_at: datetime


class RuleOrder(BaseModel):
    """Every rule id of the user, in the new order."""

    rule_ids: list[int]


class RuleTest(BaseModel):
    label: str = Field(min_length=1, max_length=500)
    amount: Decimal | None = None
    account_id: int | None = None


class RulePreview(RuleBase):
    """A rule not saved yet, to see what it would do."""

    exclude_transaction_id: int | None = Field(
        default=None, description="Leave this transaction out of the count (the one the rule is made from)"
    )


class RulePreviewResult(BaseModel):
    changed: int = Field(description="Past transactions whose category it would change, as Apply rules would")


class RuleTestResult(BaseModel):
    """The rule that would set the category (`rule_id`), and the payee a rule would set."""

    rule_id: int | None
    category_id: int | None
    payee_id: int | None = None


class RuleMatches(BaseModel):
    rule_id: int
    matched: int = Field(description="Transactions this rule is the first match for, for something it sets")


class TransferPair(BaseModel):
    with_transaction_id: int


class ApplyResult(BaseModel):
    changed: int


class BulkCategorize(BaseModel):
    """Set (or clear, with null) the category of several transactions by hand."""

    transaction_ids: list[int] = Field(min_length=1, max_length=1000)
    category_id: int | None
