import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy import Engine, text

from app.config import FRONTEND_DIR, Settings, get_settings
from app.core.body_limit import BodyLimitMiddleware
from app.core.crypto import Cipher
from app.core.errors import register_error_handlers
from app.core.headers import SecurityHeadersMiddleware
from app.core.logging import RequestContextMiddleware, configure_logging
from app.core.permissions import warn_open_permissions
from app.database import alembic_config, build_session_factory, default_engine
from app.deps import csrf_protect
from app.routers import account, auth, budgets, calendar, cards, categories, currency, dashboard, data, debts, goals, health, insights, notifications, onboarding, recurring, reports, tags, transactions, transfers
from app.services.scheduler import Scheduler

logger = logging.getLogger("app.startup")


class StartupError(RuntimeError):
    pass


def check_database(engine: Engine) -> None:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:
        raise StartupError("Database unreachable") from exc


def check_schema_version(engine: Engine) -> None:
    head = ScriptDirectory.from_config(alembic_config()).get_current_head()
    with engine.connect() as connection:
        current = MigrationContext.configure(connection).get_current_revision()
    if current != head:
        raise StartupError(f"Schema version mismatch: database {current}, expected {head}")


def check_keys(settings: Settings) -> None:
    if not settings.secret_key or not settings.fernet_key_list:
        if not settings.debug:
            raise StartupError("Keys missing")
        logger.warning("Keys missing (debug mode)")


def check_smtp(settings: Settings) -> None:
    if not (settings.smtp_host and settings.smtp_user and settings.smtp_password):
        logger.warning("SMTP not configured")


def check_permissions(settings: Settings) -> None:
    if not settings.debug:
        warn_open_permissions(settings)


def run_startup_checks(settings: Settings, engine: Engine) -> None:
    check_database(engine)
    check_keys(settings)
    check_schema_version(engine)
    check_smtp(settings)
    check_permissions(settings)


def create_app(settings: Settings | None = None, engine: Engine | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_dir, settings.log_level)
    engine = engine or default_engine()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        run_startup_checks(settings, engine)
        app.state.settings = settings
        app.state.session_factory = build_session_factory(engine)
        scheduler = Scheduler(app.state.session_factory, settings, Cipher(settings.fernet_key_list))
        if settings.scheduler_enabled:
            scheduler.start()
        logger.info("Startup complete")
        yield
        await scheduler.stop()
        engine.dispose()
        logger.info("Shutdown complete")

    app = FastAPI(
        title="Expense Tracker",
        lifespan=lifespan,
        docs_url="/docs" if settings.debug else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.debug else None,
        dependencies=[Depends(csrf_protect)],
    )
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(SecurityHeadersMiddleware, hsts=settings.cookie_secure)
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(account.router)
    app.include_router(onboarding.router)
    app.include_router(calendar.router)
    app.include_router(cards.router)
    app.include_router(budgets.router)
    app.include_router(categories.router)
    app.include_router(currency.router)
    app.include_router(tags.router)
    app.include_router(transactions.router)
    app.include_router(transfers.router)
    app.include_router(data.router)
    app.include_router(debts.router)
    app.include_router(dashboard.router)
    app.include_router(goals.router)
    app.include_router(insights.router)
    app.include_router(notifications.router)
    app.include_router(recurring.router)
    app.include_router(reports.router)
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
    return app
