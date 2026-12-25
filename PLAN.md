# Expense Tracker 3.0 — Plan

## File tree

```
expenses_tracker_3/
├── Start Expense Tracker.bat
├── requirements.txt            (pinned, hashed)
├── alembic.ini
├── .gitignore
├── SPEC.md
├── PLAN.md
├── instance/                   (keys, DB, logs; gitignored)
├── backend/
│   ├── email.env               (gitignored)
│   ├── alembic/versions/
│   ├── app/
│   │   ├── main.py             (app factory, lifespan, startup checks)
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── deps.py
│   │   ├── core/               (security, crypto, csrf, headers, errors, logging, ratelimit, timeutil, money)
│   │   ├── models/             (user, session, token, card, transaction, recurring, goal, rate, audit, reminder_log, job_lock, email_queue, rate_limit, notepad)
│   │   ├── schemas/
│   │   ├── repositories/
│   │   ├── services/           (auth, totp, account, card, transaction, balance, currency, dashboard, recurring, reminder, goal, report, pdf, export, import_parser, import, email, scheduler, audit, backup)
│   │   ├── routers/            (auth, account, cards, transactions, dashboard, recurring, goals, reports, data, currency, health)
│   │   └── cli/                (rotate_keys, backup, restore, recalc_balances)
│   └── tests/                  (conftest + balance, currency, recurring, auth, import, reminders, isolation)
├── frontend/
│   ├── index.html
│   ├── css/                    (theme, layout, components)
│   └── js/
│       ├── app.js
│       ├── api.js              (CSRF, refresh-on-401)
│       ├── router.js
│       ├── core/               (format, escape, state, dates)
│       └── screens/            (login, overview, future-spendings, reports, data-management, account)
└── scripts/                    (test.bat with pip-audit)
```

## Build order

1. **Foundation**: project skeleton, config and secret loading with startup refusal, SQLite (WAL, FKs), Alembic baseline, logging with request IDs, error handler, security headers, `/health`, `.bat` launcher.
2. **Core primitives**: Fernet/MultiFernet crypto, money and Vienna time utilities, base repository enforcing `user_id` scoping, Pydantic base with forbidden extras, audit service.
3. **Auth and sessions**: users, argon2id, registration, email verification, login, JWT and refresh rotation with reuse detection, CSRF, persistent rate limiting and lockout, email queue and SMTP, password reset. Tests for auth and isolation.
4. **Account features**: profile, email and password change with session revocation, session list and revoke, TOTP and recovery codes, audit log view, reminder settings, notepad.
5. **Cards and transactions**: card CRUD, soft delete, drag order, transaction CRUD with atomic balance changes, optimistic locking, bulk delete with 30s undo, recalculate function. Balance tests.
6. **Currency**: rates service, fallbacks, manual overrides, stale indicator, conversion. Currency tests.
7. **Import and export**: parser, aliases, fingerprint dedup, dry-run and atomic confirm, Excel/PDF/CSV export with formula escaping. Import tests.
8. **Dashboard, goals, reports**: SQL aggregations, summary cards, charts, goals, top-5 lists, ranged PDF and email.
9. **Recurring and scheduler**: period math, mark paid, reminders with `reminder_log`, DB job lock, missed-job catch-up, scheduled PDFs, graceful shutdown. Recurring and reminder tests.
10. **Frontend and hardening**: SPA shell, vendored Chart.js and own table/select modules, all six screens, draggable dashboard blocks, CSP-compliant markup; backup, restore and key-rotation commands; `test.bat` with pip-audit; final security and integrity pass.
