from collections.abc import Iterator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.config import Settings
from app.core.crypto import Cipher
from app.core.csrf import validate_csrf
from app.core.errors import UnauthorizedError
from app.core.security import ACCESS_COOKIE
from app.core.upload import read_limited
from app.services.account import AccountService
from app.services.onboarding import OnboardingService
from app.services.auth import AuthService, Principal
from app.services.budget import BudgetService
from app.services.card import CardService
from app.services.category import CategoryService
from app.services.currency import CurrencyService, RateSource
from app.services.debt import DebtService
from app.services.dashboard import DashboardService
from app.services.email import EmailService
from app.services.export import ExportService
from app.services.goal import GoalService
from app.services.goal_totals import GoalTotalsService
from app.services.importer import MAX_IMPORT_BYTES, ImportService
from app.services.insights import InsightsService
from app.services.notification import NotificationService
from app.services.recurring import RecurringService
from app.services.report import ReportService
from app.services.reminder import ReminderService
from app.services.tag import TagService
from app.services.anomalies import AnomalyService
from app.services.calendar import CalendarService
from app.services.transaction import TransactionService
from app.services.transfer import TransferService


def get_db(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_cipher(settings: Settings = Depends(get_app_settings)) -> Cipher:
    return Cipher(settings.fernet_key_list)


def get_client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def csrf_protect(request: Request) -> None:
    validate_csrf(request)


def get_auth_service(
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    cipher: Cipher = Depends(get_cipher),
) -> AuthService:
    return AuthService(session, settings, cipher)


def get_account_service(
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    cipher: Cipher = Depends(get_cipher),
) -> AccountService:
    return AccountService(session, settings, cipher)


def get_onboarding_service(session: Session = Depends(get_db)) -> OnboardingService:
    return OnboardingService(session)


def get_principal(request: Request, service: AuthService = Depends(get_auth_service)) -> Principal:
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise UnauthorizedError()
    return service.authenticate(token)


def get_card_service(
    session: Session = Depends(get_db),
    cipher: Cipher = Depends(get_cipher),
    principal: Principal = Depends(get_principal),
) -> CardService:
    return CardService(session, cipher, principal.user.id)


def get_category_service(
    session: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
) -> CategoryService:
    return CategoryService(session, principal.user.id)


def get_tag_service(
    session: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
) -> TagService:
    return TagService(session, principal.user.id)


def get_transaction_service(
    session: Session = Depends(get_db),
    cipher: Cipher = Depends(get_cipher),
    principal: Principal = Depends(get_principal),
) -> TransactionService:
    return TransactionService(session, cipher, principal.user.id)


def get_anomaly_service(
    session: Session = Depends(get_db),
    cipher: Cipher = Depends(get_cipher),
    principal: Principal = Depends(get_principal),
) -> AnomalyService:
    return AnomalyService(session, cipher, principal.user.id)


async def read_import_upload(request: Request) -> bytes:
    return await read_limited(request, MAX_IMPORT_BYTES)


def get_import_service(
    session: Session = Depends(get_db),
    cipher: Cipher = Depends(get_cipher),
    principal: Principal = Depends(get_principal),
) -> ImportService:
    return ImportService(session, cipher, principal.user.id)


def get_rate_source() -> RateSource:
    return RateSource()


def get_currency_service(
    session: Session = Depends(get_db),
    source: RateSource = Depends(get_rate_source),
    principal: Principal = Depends(get_principal),
) -> CurrencyService:
    return CurrencyService(session, principal.user.id, source)


def get_transfer_service(
    session: Session = Depends(get_db),
    cipher: Cipher = Depends(get_cipher),
    currency: CurrencyService = Depends(get_currency_service),
    principal: Principal = Depends(get_principal),
) -> TransferService:
    return TransferService(session, cipher, principal.user.id, currency)


def get_debt_service(
    session: Session = Depends(get_db),
    cipher: Cipher = Depends(get_cipher),
    transactions: TransactionService = Depends(get_transaction_service),
    currency: CurrencyService = Depends(get_currency_service),
    principal: Principal = Depends(get_principal),
) -> DebtService:
    return DebtService(session, cipher, principal.user, transactions, currency)


def get_export_service(
    session: Session = Depends(get_db),
    transactions: TransactionService = Depends(get_transaction_service),
    transfers: TransferService = Depends(get_transfer_service),
    debts: DebtService = Depends(get_debt_service),
    principal: Principal = Depends(get_principal),
) -> ExportService:
    return ExportService(session, transactions, transfers, debts, principal.user.id)


def get_goal_service(
    session: Session = Depends(get_db),
    cipher: Cipher = Depends(get_cipher),
    principal: Principal = Depends(get_principal),
) -> GoalService:
    return GoalService(session, cipher, principal.user)


def get_goal_totals_service(
    session: Session = Depends(get_db),
    currency: CurrencyService = Depends(get_currency_service),
    principal: Principal = Depends(get_principal),
) -> GoalTotalsService:
    return GoalTotalsService(session, principal.user, currency)


def get_budget_service(
    session: Session = Depends(get_db),
    currency: CurrencyService = Depends(get_currency_service),
    principal: Principal = Depends(get_principal),
) -> BudgetService:
    return BudgetService(session, principal.user, currency)


def get_notification_service(
    session: Session = Depends(get_db),
    budgets: BudgetService = Depends(get_budget_service),
    principal: Principal = Depends(get_principal),
) -> NotificationService:
    return NotificationService(session, principal.user, budgets)


def sync_notifications_after(service: NotificationService = Depends(get_notification_service)) -> Iterator[None]:
    yield
    service.sync_quietly()


refresh_notifications = Depends(sync_notifications_after, scope="function")


def get_calendar_service(
    session: Session = Depends(get_db),
    transactions: TransactionService = Depends(get_transaction_service),
    currency: CurrencyService = Depends(get_currency_service),
    principal: Principal = Depends(get_principal),
) -> CalendarService:
    return CalendarService(session, principal.user, currency, transactions)


def get_dashboard_service(
    session: Session = Depends(get_db),
    cipher: Cipher = Depends(get_cipher),
    currency: CurrencyService = Depends(get_currency_service),
    principal: Principal = Depends(get_principal),
) -> DashboardService:
    return DashboardService(session, cipher, principal.user, currency)


def get_insights_service(
    session: Session = Depends(get_db),
    currency: CurrencyService = Depends(get_currency_service),
    principal: Principal = Depends(get_principal),
) -> InsightsService:
    return InsightsService(session, principal.user, currency)


def get_report_service(
    session: Session = Depends(get_db),
    cipher: Cipher = Depends(get_cipher),
    transactions: TransactionService = Depends(get_transaction_service),
    currency: CurrencyService = Depends(get_currency_service),
    principal: Principal = Depends(get_principal),
) -> ReportService:
    return ReportService(session, principal.user, transactions, currency, EmailService(session, cipher))


def get_recurring_service(
    session: Session = Depends(get_db),
    cipher: Cipher = Depends(get_cipher),
    transactions: TransactionService = Depends(get_transaction_service),
    currency: CurrencyService = Depends(get_currency_service),
    principal: Principal = Depends(get_principal),
) -> RecurringService:
    return RecurringService(session, cipher, principal.user.id, transactions, currency)


def get_reminder_service(
    session: Session = Depends(get_db),
    cipher: Cipher = Depends(get_cipher),
    principal: Principal = Depends(get_principal),
) -> ReminderService:
    return ReminderService(session, cipher, principal.user)
