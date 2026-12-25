from sqlalchemy.orm import Session

from app.core.money import from_minor
from app.core.timeutil import to_vienna, vienna_bounds
from app.models.transaction import TransactionType
from app.models.user import User
from app.repositories.aggregate import AggregateRepository
from app.repositories.reminder_log import ReminderLogRepository
from app.schemas.card import CardCurrency
from app.schemas.data import ExportFormat
from app.schemas.dashboard import CategoryPoint
from app.schemas.period import CurrencyRange, RequiredRange, TagReportRange
from app.schemas.report import TagReportOut, TopItem, TopOut
from app.schemas.tag import TagFilter
from app.schemas.transaction import TransactionFilter, TransactionOut
from app.services.audit import AuditEvent, AuditService
from app.services.currency import CurrencyService
from app.services.totals import Convert, converted_total
from app.services.email import Attachment, EmailService
from app.services.insight_text import describe
from app.services.insights import InsightsService
from app.services.export import DATE_FORMAT, MEDIA_TYPES, ExportFile, safe_cell
from app.services.pdf import PdfSection, render_sections
from app.services.tag import TagService
from app.services.transaction import TransactionService

TOP_LIMIT = 5
REPORT_TITLE = "Expense report"
EMAIL_SUBJECT = "Your expense report"
EMAIL_BODY = "Your expense report is attached."
SUMMARY_HEADERS = ("Metric", "Amount")
CATEGORY_HEADERS = ("Type", "Category", "Amount")
TRANSACTION_HEADERS = ("Date", "Category", "Amount", "Currency", "Card", "Comments")
INSIGHTS_KIND = "insights"
INSIGHTS_HEADING = "Insights"
INSIGHT_HEADERS = ("Insight",)
SUMMARY_WIDTHS = (3, 3)
INSIGHT_WIDTHS = (1,)
CATEGORY_WIDTHS = (2, 4, 3)
TRANSACTION_WIDTHS = (3, 3, 2, 1, 3, 6)
PDF_MEDIA_TYPE = MEDIA_TYPES[ExportFormat.PDF]


def _money(minor: int, currency: str) -> str:
    return f"{from_minor(minor):.2f} {currency}"


def _income_expenses(entries, convert: Convert) -> tuple[int, int]:
    return converted_total(entries, TransactionType.INCOME, convert), converted_total(entries, TransactionType.EXPENSE, convert)


def _summary_rows(income: int, expenses: int, target: str) -> list[tuple[str, ...]]:
    return [("Income", _money(income, target)), ("Expenses", _money(expenses, target)), ("Net", _money(income - expenses, target))]


def _transaction_row(item: TransactionOut) -> tuple[str, ...]:
    return (
        item.occurred_at.strftime(DATE_FORMAT),
        safe_cell(item.category),
        f"{item.amount:.2f}",
        item.currency,
        safe_cell(item.card_label),
        safe_cell(item.comments or ""),
    )


class ReportService:
    def __init__(self, session: Session, user: User, transactions: TransactionService, currency: CurrencyService, emails: EmailService):
        self.session = session
        self.user = user
        self.transactions = transactions
        self.currency = currency
        self.emails = emails
        self.aggregates = AggregateRepository(session, user.id)
        self.log = ReminderLogRepository(session, user.id)
        self.insights = InsightsService(session, user, currency)
        self.tags = TagService(session, user.id)
        self.audit = AuditService(session)

    def top(self, query: CurrencyRange) -> TopOut:
        target = query.currency.value if query.currency else self.user.preferred_currency
        convert = self.currency.converter(target)
        bounds = vienna_bounds(query.date_from, query.date_to)
        return TopOut(
            currency=target,
            expenses=self._top(TransactionType.EXPENSE, bounds, convert, query),
            earnings=self._top(TransactionType.INCOME, bounds, convert, query),
        )

    def tag_report(self, query: TagReportRange) -> TagReportOut:
        tag = self.tags.require(query.tag).name
        target = self.user.preferred_currency
        convert = self.currency.converter(target)
        scope = TagFilter(tags=tag)
        bounds = vienna_bounds(query.date_from, query.date_to)
        income, expenses = _income_expenses(self.aggregates.totals(*bounds, scope), convert)
        categories = self._category_totals(bounds, convert, scope)
        listing = TransactionFilter(date_from=query.date_from, date_to=query.date_to, tags=tag)
        return TagReportOut(
            tag=tag,
            currency=target,
            income=from_minor(income),
            expense=from_minor(expenses),
            net=from_minor(income - expenses),
            categories=[CategoryPoint(category=category, type=kind, amount=from_minor(minor)) for kind, category, minor in categories],
            transactions=self.transactions.list_filtered(listing),
        )

    def pdf(self, period: RequiredRange, ip: str | None) -> ExportFile:
        file = self._render(period)
        self.audit.record(AuditEvent.EXPORT, ip, self.user.id)
        self.session.commit()
        return file

    def email(self, period: RequiredRange, ip: str | None) -> None:
        file = self._render(period)
        self.emails.enqueue(self.user.email, EMAIL_SUBJECT, EMAIL_BODY, Attachment(file.filename, file.content))
        self.audit.record(AuditEvent.REPORT_EMAIL, ip, self.user.id)
        self.session.commit()

    def email_monthly(self, period: RequiredRange) -> None:
        if self.log.exists(INSIGHTS_KIND, period.date_from):
            return
        insights = self.insights.build(period.date_from)
        lines = [describe(item, insights.currency) for item in insights.items]
        file = self._render(period, lines)
        body = "\n".join([EMAIL_BODY, "", f"{INSIGHTS_HEADING}:", *(f"- {line}" for line in lines)]) if lines else EMAIL_BODY
        self.emails.enqueue(self.user.email, EMAIL_SUBJECT, body, Attachment(file.filename, file.content))
        self.log.record(INSIGHTS_KIND, period.date_from)
        self.audit.record(AuditEvent.REPORT_EMAIL, None, self.user.id)
        self.session.commit()

    def _top(self, kind: TransactionType, bounds, convert: Convert, tags: TagFilter) -> list[TopItem]:
        candidates = []
        for code in CardCurrency:
            for transaction, card in self.aggregates.top(kind.value, code.value, *bounds, TOP_LIMIT, tags):
                candidates.append(
                    TopItem(
                        id=transaction.id,
                        occurred_at=to_vienna(transaction.occurred_at),
                        category=transaction.category,
                        card_label=card.label,
                        amount=from_minor(transaction.amount),
                        currency=code,
                        converted_amount=from_minor(convert(transaction.amount, code.value)),
                    )
                )
        candidates.sort(key=lambda item: (item.converted_amount, item.id), reverse=True)
        return candidates[:TOP_LIMIT]

    def _render(self, period: RequiredRange, insight_lines: list[str] | None = None) -> ExportFile:
        target = self.user.preferred_currency
        convert = self.currency.converter(target)
        bounds = vienna_bounds(period.date_from, period.date_to)
        entries = self.aggregates.totals(*bounds)
        income, expenses = _income_expenses(entries, convert)
        sections = [PdfSection("Summary", SUMMARY_HEADERS, _summary_rows(income, expenses, target), SUMMARY_WIDTHS)]
        if insight_lines:
            sections.append(PdfSection(INSIGHTS_HEADING, INSIGHT_HEADERS, [(line,) for line in insight_lines], INSIGHT_WIDTHS))
        sections += [
            PdfSection("Category breakdown", CATEGORY_HEADERS, self._category_rows(bounds, convert, target), CATEGORY_WIDTHS),
            PdfSection("Expenses", TRANSACTION_HEADERS, self._rows(period, TransactionType.EXPENSE), TRANSACTION_WIDTHS),
            PdfSection("Income", TRANSACTION_HEADERS, self._rows(period, TransactionType.INCOME), TRANSACTION_WIDTHS),
        ]
        if period.tag:
            sections += self._tag_sections(period, bounds, convert, target)
        title = f"{REPORT_TITLE} {period.date_from.isoformat()} - {period.date_to.isoformat()}"
        filename = f"report_{period.date_from.isoformat()}_{period.date_to.isoformat()}.pdf"
        return ExportFile(render_sections(title, sections), PDF_MEDIA_TYPE, filename)

    def _tag_sections(self, period: RequiredRange, bounds, convert: Convert, target: str) -> list[PdfSection]:
        tag = self.tags.require(period.tag).name
        scope = TagFilter(tags=tag)
        income, expenses = _income_expenses(self.aggregates.totals(*bounds, scope), convert)
        listing = TransactionFilter(date_from=period.date_from, date_to=period.date_to, tags=tag, sort_by="occurred_at", sort_dir="asc")
        label = safe_cell(tag)
        return [
            PdfSection(f"Tag {label}: summary", SUMMARY_HEADERS, _summary_rows(income, expenses, target), SUMMARY_WIDTHS),
            PdfSection(f"Tag {label}: category breakdown", CATEGORY_HEADERS, self._category_rows(bounds, convert, target, scope), CATEGORY_WIDTHS),
            PdfSection(f"Tag {label}: transactions", TRANSACTION_HEADERS, [_transaction_row(item) for item in self.transactions.list_filtered(listing)], TRANSACTION_WIDTHS),
        ]

    def _category_totals(self, bounds, convert: Convert, tags: TagFilter | None = None) -> list[tuple[str, str, int]]:
        totals: dict[tuple[str, str], int] = {}
        for currency, kind, category, minor in self.aggregates.by_category(*bounds, tags):
            totals[(kind, category)] = totals.get((kind, category), 0) + convert(minor, currency)
        ordered = sorted(totals.items(), key=lambda item: (item[0][0], -item[1], item[0][1]))
        return [(kind, category, minor) for (kind, category), minor in ordered]

    def _category_rows(self, bounds, convert: Convert, target: str, tags: TagFilter | None = None) -> list[tuple[str, ...]]:
        return [(kind.title(), safe_cell(category), _money(minor, target)) for kind, category, minor in self._category_totals(bounds, convert, tags)]

    def _rows(self, period: RequiredRange, kind: TransactionType) -> list[tuple[str, ...]]:
        query = TransactionFilter(date_from=period.date_from, date_to=period.date_to, type=kind, sort_by="occurred_at", sort_dir="asc")
        return [_transaction_row(item) for item in self.transactions.list_filtered(query)]
