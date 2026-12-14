"""The tables in "Export everything", with their documented columns, and the ones left out.

This is the single list: the export writes it, the README documents it, and a test checks that
every table holding a user's rows is either here or in LEFT_OUT.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from sqlalchemy import ColumnElement
from sqlalchemy.orm import aliased

from app.modules.budget.models import Envelope, MonthPlan
from app.modules.cashflow.models import (
    Category,
    Import,
    Payee,
    PayeeAlias,
    Recurring,
    Rule,
    Transaction,
    TransactionSplit,
)
from app.modules.wealth.models import (
    Account,
    Asset,
    InvestmentOperation,
    Liability,
    LiabilityBalance,
    OperationImport,
    PositionImport,
    Valuation,
    ValuationImport,
)
from app.platform.links import Link


@dataclass(frozen=True)
class Column:
    name: str
    doc: str
    source: ColumnElement
    # Turns a stored value into the one written, when it isn't a plain number, date or text.
    transform: Callable[[object], object] | None = None
    kind: str | None = None  # the README's type, when it isn't the source column's


@dataclass(frozen=True)
class ExportedTable:
    file: str
    model: type
    doc: str
    columns: tuple[Column, ...]
    joins: tuple[tuple[object, ColumnElement], ...] = field(default_factory=tuple)  # outer joins
    order_by: tuple[ColumnElement, ...] = field(default_factory=tuple)

    @property
    def table_name(self) -> str:
        return self.model.__tablename__


def _ids(value: object) -> str | None:
    return ";".join(str(i) for i in value) if value else None


def _c(name: str, doc: str, source, **extra) -> Column:
    return Column(name, doc, source, **extra)


_account = aliased(Account)
_category = aliased(Category)
_payee = aliased(Payee)
_liability = aliased(Liability)
_envelope = aliased(Envelope)

_ID = "This row's id, used by the other files to refer to it."
_CREATED = "When it was created (UTC)."

TABLES: tuple[ExportedTable, ...] = (
    ExportedTable(
        "accounts.csv", Account, "Your accounts, shared with your household or not.",
        (
            _c("id", _ID, Account.id),
            _c("name", "The account's name.", Account.name),
            _c("type", "checking, regulated_savings, pea, life_insurance, per, brokerage, crypto, real_estate, "
               "scpi or other.", Account.type),
            _c("currency", "Its currency (ISO 4217).", Account.currency),
            _c("institution", "The bank or broker.", Account.institution),
            _c("opened_at", "When it was opened.", Account.opened_at),
            _c("savings_kind", "For regulated savings: livret_a, ldds, lep or other.", Account.savings_kind),
            _c("is_emergency_fund", "Whether it counts towards your emergency fund.", Account.is_emergency_fund),
            _c("emergency_fund_target", "The emergency fund target set on it.", Account.emergency_fund_target),
            _c("shared", "Whether your household can see it.", Account.shared),
            _c("holdings_from_operations", "Whether its holdings are computed from its investment operations.",
               Account.holdings_from_operations),
            _c("notes", "Your notes.", Account.notes),
            _c("created_at", _CREATED, Account.created_at),
            _c("updated_at", "When it was last changed (UTC).", Account.updated_at),
        ),
        order_by=(Account.id,),
    ),
    ExportedTable(
        "valuations.csv", Valuation,
        "Each account's value over time. The latest entry of a day is the one that counts. The first four "
        "columns read as \"one row per value\" in Croesus's spreadsheet import.",
        (
            _c("date", "The day of the value.", Valuation.date),
            _c("account", "The account's name.", _account.name),
            _c("value", "The account's value that day, in its currency.", Valuation.value),
            _c("currency", "The account's currency.", _account.currency),
            _c("note", "\"Auto-calculated from holdings\" and \"Derived from transactions\" mark values Croesus "
               "computed; anything else is an entry.", Valuation.note),
            _c("fully_priced", "false when some holdings had no price when it was computed.", Valuation.fully_priced),
            _c("id", _ID, Valuation.id),
            _c("account_id", "The account (accounts.csv).", Valuation.account_id),
            _c("created_at", _CREATED, Valuation.created_at),
        ),
        joins=((_account, _account.id == Valuation.account_id),),
        order_by=(Valuation.date, Valuation.id),
    ),
    ExportedTable(
        "holdings.csv", Asset, "What each investment account holds.",
        (
            _c("id", _ID, Asset.id),
            _c("account_id", "The account (accounts.csv).", Asset.account_id),
            _c("account", "The account's name.", _account.name),
            _c("name", "The holding's name.", Asset.name),
            _c("symbol", "Its ticker symbol.", Asset.symbol),
            _c("isin", "Its ISIN.", Asset.isin),
            _c("asset_class", "stock, etf, crypto, fund or other.", Asset.asset_class),
            _c("quantity", "How many units are held.", Asset.quantity),
            _c("unit_cost", "The average cost of one unit, in the account's currency.", Asset.unit_cost),
            _c("current_price", "The last known price of one unit.", Asset.current_price),
            _c("price_updated_at", "When that price was fetched (UTC).", Asset.price_updated_at),
            _c("created_at", _CREATED, Asset.created_at),
            _c("updated_at", "When it was last changed (UTC).", Asset.updated_at),
        ),
        joins=((_account, _account.id == Asset.account_id),),
        order_by=(Asset.id,),
    ),
    ExportedTable(
        "investment_operations.csv", InvestmentOperation, "Buys, sells, dividends and other operations on "
        "investment accounts.",
        (
            _c("id", _ID, InvestmentOperation.id),
            _c("account_id", "The account (accounts.csv).", InvestmentOperation.account_id),
            _c("account", "The account's name.", _account.name),
            _c("date", "The day of the operation.", InvestmentOperation.date),
            _c("type", "buy, sell, dividend, interest, fee, tax, deposit, withdrawal or split.",
               InvestmentOperation.type),
            _c("holding_id", "The holding it applies to (holdings.csv).", InvestmentOperation.asset_id),
            _c("isin", "The security's ISIN.", InvestmentOperation.isin),
            _c("symbol", "The security's ticker symbol.", InvestmentOperation.symbol),
            _c("name", "The security's name.", InvestmentOperation.name),
            _c("quantity", "Units bought or sold.", InvestmentOperation.quantity),
            _c("price", "The price of one unit.", InvestmentOperation.price),
            _c("fees", "Fees paid.", InvestmentOperation.fees),
            _c("amount", "The cash amount, in the account's currency.", InvestmentOperation.amount),
            _c("split_ratio", "For a split: new units per old unit.", InvestmentOperation.split_ratio),
            _c("label", "The broker's text.", InvestmentOperation.label),
            _c("import_id", "The import it came from (operation_imports.csv).", InvestmentOperation.import_id),
            _c("created_at", _CREATED, InvestmentOperation.created_at),
        ),
        joins=((_account, _account.id == InvestmentOperation.account_id),),
        order_by=(InvestmentOperation.date, InvestmentOperation.id),
    ),
    ExportedTable(
        "loans.csv", Liability, "Your loans, shared with your household or not.",
        (
            _c("id", _ID, Liability.id),
            _c("name", "The loan's name.", Liability.name),
            _c("type", "mortgage, consumer_loan or other.", Liability.type),
            _c("currency", "Its currency (ISO 4217).", Liability.currency),
            _c("initial_amount", "The amount borrowed.", Liability.initial_amount),
            _c("remaining_amount", "What's left to repay.", Liability.remaining_amount),
            _c("monthly_payment", "The monthly payment.", Liability.monthly_payment),
            _c("interest_rate", "The yearly interest rate, in percent.", Liability.interest_rate),
            _c("start_date", "Its first day.", Liability.start_date),
            _c("end_date", "Its last day.", Liability.end_date),
            _c("shared", "Whether your household can see it.", Liability.shared),
            _c("linked_account_id", "The account it's paid from (accounts.csv).", Liability.linked_account_id),
            _c("created_at", _CREATED, Liability.created_at),
            _c("updated_at", "When it was last changed (UTC).", Liability.updated_at),
        ),
        order_by=(Liability.id,),
    ),
    ExportedTable(
        "loan_balances.csv", LiabilityBalance, "Each loan's remaining balance over time.",
        (
            _c("id", _ID, LiabilityBalance.id),
            _c("loan_id", "The loan (loans.csv).", LiabilityBalance.liability_id),
            _c("loan", "The loan's name.", _liability.name),
            _c("date", "The day of the balance.", LiabilityBalance.date),
            _c("amount", "What was left to repay that day.", LiabilityBalance.amount),
            _c("note", "Your note.", LiabilityBalance.note),
            _c("created_at", _CREATED, LiabilityBalance.created_at),
        ),
        joins=((_liability, _liability.id == LiabilityBalance.liability_id),),
        order_by=(LiabilityBalance.date, LiabilityBalance.id),
    ),
    ExportedTable(
        "transactions.csv", Transaction, "Bank transactions on your accounts.",
        (
            _c("id", _ID, Transaction.id),
            _c("account_id", "The account (accounts.csv).", Transaction.account_id),
            _c("account", "The account's name.", _account.name),
            _c("date", "The day of the transaction.", Transaction.date),
            _c("amount", "Signed, in the account's currency: negative is money out.", Transaction.amount),
            _c("label", "The bank's text.", Transaction.label),
            _c("label_clean", "The text, cleaned up.", Transaction.label_clean),
            _c("note", "Your note.", Transaction.note),
            _c("category_id", "Its category (categories.csv), when it isn't split.", Transaction.category_id),
            _c("category", "The category's name.", _category.name),
            _c("category_source", "How the category was set: manual or rule.", Transaction.category_source),
            _c("payee_id", "Its payee (payees.csv).", Transaction.payee_id),
            _c("payee", "The payee's name.", _payee.name),
            _c("import_id", "The import it came from (bank_imports.csv).", Transaction.import_id),
            _c("created_at", _CREATED, Transaction.created_at),
        ),
        joins=(
            (_account, _account.id == Transaction.account_id),
            (_category, _category.id == Transaction.category_id),
            (_payee, _payee.id == Transaction.payee_id),
        ),
        order_by=(Transaction.date, Transaction.id),
    ),
    ExportedTable(
        "transaction_splits.csv", TransactionSplit, "The parts of a transaction split across categories.",
        (
            _c("id", _ID, TransactionSplit.id),
            _c("transaction_id", "The transaction (transactions.csv).", TransactionSplit.transaction_id),
            _c("category_id", "The part's category (categories.csv).", TransactionSplit.category_id),
            _c("category", "The category's name.", _category.name),
            _c("amount", "The part's amount, signed like the transaction.", TransactionSplit.amount),
        ),
        joins=((_category, _category.id == TransactionSplit.category_id),),
        order_by=(TransactionSplit.id,),
    ),
    ExportedTable(
        "payees.csv", Payee, "Who you pay or get paid by.",
        (
            _c("id", _ID, Payee.id),
            _c("name", "The payee's name.", Payee.name),
            _c("key", "The normalized name used to match bank labels.", Payee.key),
            _c("created_at", _CREATED, Payee.created_at),
        ),
        order_by=(Payee.id,),
    ),
    ExportedTable(
        "payee_aliases.csv", PayeeAlias, "Other names that mean the same payee.",
        (
            _c("id", _ID, PayeeAlias.id),
            _c("key", "The normalized name.", PayeeAlias.key),
            _c("payee_id", "The payee it means (payees.csv).", PayeeAlias.payee_id),
        ),
        order_by=(PayeeAlias.id,),
    ),
    ExportedTable(
        "categories.csv", Category, "Your spending and income categories.",
        (
            _c("id", _ID, Category.id),
            _c("parent_id", "The parent category, for a subcategory.", Category.parent_id),
            _c("key", "A built-in category's fixed key.", Category.key),
            _c("name", "The category's name.", Category.name),
            _c("position", "Its place in the list.", Category.position),
            _c("created_at", _CREATED, Category.created_at),
        ),
        order_by=(Category.id,),
    ),
    ExportedTable(
        "rules.csv", Rule, "Rules applied to imported transactions, in order.",
        (
            _c("id", _ID, Rule.id),
            _c("position", "Its place in the order.", Rule.position),
            _c("label_operator", "How the label is matched: contains, starts_with or regex.", Rule.label_operator),
            _c("label_value", "The text matched.", Rule.label_value),
            _c("amount_min", "Matches from this amount.", Rule.amount_min),
            _c("amount_max", "Matches up to this amount.", Rule.amount_max),
            _c("account_id", "Only on this account (accounts.csv).", Rule.account_id),
            _c("category_id", "Sets this category (categories.csv).", Rule.category_id),
            _c("payee_id", "Sets this payee (payees.csv).", Rule.payee_id),
            _c("contribution_account_id", "Marks it as a contribution to this account.", Rule.contribution_account_id),
            _c("repayment_loan_id", "Marks it as a repayment of this loan (loans.csv).", Rule.repayment_liability_id),
            _c("enabled", "Whether it's applied.", Rule.enabled),
            _c("created_at", _CREATED, Rule.created_at),
        ),
        order_by=(Rule.position, Rule.id),
    ),
    ExportedTable(
        "recurring.csv", Recurring, "Recurring income and bills, found or confirmed.",
        (
            _c("id", _ID, Recurring.id),
            _c("account_id", "The account (accounts.csv).", Recurring.account_id),
            _c("account", "The account's name.", _account.name),
            _c("payee_id", "The payee (payees.csv).", Recurring.payee_id),
            _c("payee", "The payee's name.", _payee.name),
            _c("kind", "income or expense.", Recurring.kind),
            _c("status", "suggested, confirmed or dismissed.", Recurring.status),
            _c("interval", "weekly, monthly or yearly.", Recurring.interval),
            _c("anchor_day", "The day it's expected (of the week, from 0 for Monday, or of the month).",
               Recurring.anchor_day),
            _c("anchor_month", "For a yearly one: the month it's expected.", Recurring.anchor_month),
            _c("amount", "The expected amount, always positive.", Recurring.amount),
            _c("start_date", "Nothing is expected before this day.", Recurring.start_date),
            _c("created_at", _CREATED, Recurring.created_at),
        ),
        joins=((_account, _account.id == Recurring.account_id), (_payee, _payee.id == Recurring.payee_id)),
        order_by=(Recurring.id,),
    ),
    ExportedTable(
        "envelopes.csv", Envelope, "Your budget envelopes.",
        (
            _c("id", _ID, Envelope.id),
            _c("name", "The envelope's name.", Envelope.name),
            _c("target_amount", "Its target.", Envelope.target_amount),
            _c("current_amount", "What it holds.", Envelope.current_amount),
            _c("color", "Its colour in the app.", Envelope.color),
            _c("icon", "Its icon in the app.", Envelope.icon),
            _c("created_at", _CREATED, Envelope.created_at),
            _c("updated_at", "When it was last changed (UTC).", Envelope.updated_at),
        ),
        order_by=(Envelope.id,),
    ),
    ExportedTable(
        "envelope_month_plans.csv", MonthPlan, "What you planned to put in an envelope each month.",
        (
            _c("id", _ID, MonthPlan.id),
            _c("envelope_id", "The envelope (envelopes.csv).", MonthPlan.envelope_id),
            _c("envelope", "The envelope's name.", _envelope.name),
            _c("month", "The month's first day.", MonthPlan.month),
            _c("planned", "The amount planned.", MonthPlan.planned),
        ),
        joins=((_envelope, _envelope.id == MonthPlan.envelope_id),),
        order_by=(MonthPlan.month, MonthPlan.id),
    ),
    ExportedTable(
        "links.csv", Link, "Links between two items: transfer pairs, contributions, loan repayments.",
        (
            _c("id", _ID, Link.id),
            _c("source_type", "What it starts from: transaction or envelope.", Link.source_type),
            _c("source_id", "Its id, in that type's file.", Link.source_id),
            _c("target_type", "What it points to: account, liability (a loan), category or envelope.", Link.target_type),
            _c("target_id", "Its id, in that type's file.", Link.target_id),
            _c("kind", "What the link means, e.g. transfer or contribution.", Link.kind),
            _c("origin", "Who made it: rule, auto (Croesus) or user.", Link.origin),
            _c("created_at", _CREATED, Link.created_at),
        ),
        order_by=(Link.id,),
    ),
    ExportedTable(
        "bank_imports.csv", Import, "Bank statement imports.",
        (
            _c("id", _ID, Import.id),
            _c("account_id", "The account (accounts.csv).", Import.account_id),
            _c("file_name", "The file's name.", Import.file_name),
            _c("format", "csv or ofx.", Import.format),
            _c("new_count", "Transactions added.", Import.new_count),
            _c("duplicate_count", "Transactions already there.", Import.duplicate_count),
            _c("rejected_count", "Lines that couldn't be read.", Import.rejected_count),
            _c("removed_count", "Transactions removed by undo.", Import.removed_count),
            _c("balance", "The statement's balance, when it had one.", Import.balance),
            _c("balance_date", "The day of that balance.", Import.balance_date),
            _c("check_status", "How the balance compared with Croesus's.", Import.check_status),
            _c("check_difference", "The difference found.", Import.check_difference),
            _c("imported_at", "When it was imported (UTC).", Import.imported_at),
            _c("undone_at", "When it was undone (UTC).", Import.undone_at),
        ),
        order_by=(Import.id,),
    ),
    ExportedTable(
        "operation_imports.csv", OperationImport, "Broker operation imports.",
        (
            _c("id", _ID, OperationImport.id),
            _c("account_id", "The account (accounts.csv).", OperationImport.account_id),
            _c("file_name", "The file's name.", OperationImport.file_name),
            _c("format", "The file's format.", OperationImport.format),
            _c("new_count", "Operations added.", OperationImport.new_count),
            _c("duplicate_count", "Operations already there.", OperationImport.duplicate_count),
            _c("rejected_count", "Lines that couldn't be read.", OperationImport.rejected_count),
            _c("removed_count", "Operations removed by undo.", OperationImport.removed_count),
            _c("imported_at", "When it was imported (UTC).", OperationImport.imported_at),
            _c("undone_at", "When it was undone (UTC).", OperationImport.undone_at),
        ),
        order_by=(OperationImport.id,),
    ),
    ExportedTable(
        "position_imports.csv", PositionImport, "Broker position imports.",
        (
            _c("id", _ID, PositionImport.id),
            _c("account_id", "The account (accounts.csv).", PositionImport.account_id),
            _c("file_name", "The file's name.", PositionImport.file_name),
            _c("format", "The file's format.", PositionImport.format),
            _c("added_count", "Holdings added.", PositionImport.added_count),
            _c("changed_count", "Holdings changed.", PositionImport.changed_count),
            _c("removed_count", "Holdings removed.", PositionImport.removed_count),
            _c("unchanged_count", "Holdings unchanged.", PositionImport.unchanged_count),
            _c("rejected_count", "Lines that couldn't be read.", PositionImport.rejected_count),
            _c("imported_at", "When it was imported (UTC).", PositionImport.imported_at),
            _c("undone_at", "When it was undone (UTC).", PositionImport.undone_at),
        ),
        order_by=(PositionImport.id,),
    ),
    ExportedTable(
        "valuation_imports.csv", ValuationImport, "Valuation history imported from spreadsheets.",
        (
            _c("id", _ID, ValuationImport.id),
            _c("file_name", "The file's name.", ValuationImport.file_name),
            _c("format", "csv or xlsx.", ValuationImport.format),
            _c("account_ids", "The accounts it wrote to (accounts.csv), separated by ;.", ValuationImport.account_ids,
               transform=_ids, kind="text"),
            _c("added_count", "Values added.", ValuationImport.added_count),
            _c("changed_count", "Values changed.", ValuationImport.changed_count),
            _c("unchanged_count", "Values already there.", ValuationImport.unchanged_count),
            _c("skipped_count", "Values skipped.", ValuationImport.skipped_count),
            _c("rejected_count", "Values that couldn't be read.", ValuationImport.rejected_count),
            _c("imported_at", "When it was imported (UTC).", ValuationImport.imported_at),
            _c("undone_at", "When it was undone (UTC).", ValuationImport.undone_at),
        ),
        order_by=(ValuationImport.id,),
    ),
)

# Tables holding a user's rows that aren't exported, and why (the README lists them).
LEFT_OUT: dict[str, str] = {
    "household_members": "Sign-in and household: who's in your household (with your login and invites).",
    "assistant_settings": "The Assistant: its settings hold an encrypted API key.",
    "assistant_conversations": "The Assistant: generated text rather than your financial data.",
    "assistant_messages": "The Assistant: generated text rather than your financial data.",
    "assistant_recaps": "The Assistant: generated text rather than your financial data.",
    "assistant_activity": "The Assistant: a log of its requests.",
    "assistant_confirmations": "The Assistant: a count of the changes you confirmed.",
    "csv_layouts": "App setup: a saved bank file layout.",
    "operation_csv_layouts": "App setup: a saved broker file layout.",
    "position_csv_layouts": "App setup: a saved broker file layout.",
    "valuation_sheet_layouts": "App setup: a saved spreadsheet layout.",
    "dashboard_layouts": "App setup: your dashboard's widgets.",
    "app_preferences": "App setup: which apps are on.",
    "budget_settings": "App setup: a budget setting.",
    "cashflow_settings": "App setup: a cash flow setting.",
    "insights_settings": "App setup: Insights settings.",
    "kept_separate_payees": "App setup: payees you asked not to be offered to merge.",
    "notification_settings": "App setup: which notifications are on.",
    "notification_log": "Notifications: a log of what was sent, so nothing is sent twice.",
    "notification_outbox": "Notifications: what the desktop app has to show, kept for a few days.",
}
