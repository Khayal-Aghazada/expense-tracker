# Expense Tracker 3.0 — Spec

Personal finance web app. Multiple users, strictly isolated data. FastAPI backend, SQLite, SPA with vanilla HTML/CSS/JS and vendored Chart.js (no CDN). Runs at http://127.0.0.1:8086 (single `PORT` setting, default 8086; launcher and `public_url` follow it). `Start Expense Tracker.bat` starts uvicorn and opens the browser.

Design: simple, modern, transparent cards, soft shadows, readable colors, dark compact theme.

Decisions: all dates displayed and computed in Europe/Vienna. Recurring items have their own currency; dashboard converts to preferred currency. Money is stored as integer minor units (cents), never floats.

Engineering rules: one responsibility per module/function, no duplicated logic, no comments, layered structure `routers → services → repositories → models`. Routers contain no business logic.

---

## 1. Authentication and sessions

No long-lived token. No token in localStorage/sessionStorage.

- **Access token**: JWT, 15 min lifetime, in HttpOnly cookie, `Secure` (when not on localhost), `SameSite=Strict`, path `/`.
- **Refresh token**: random 256-bit value, in HttpOnly cookie scoped to `/api/auth/refresh`, 7 day lifetime. Stored **hashed** (SHA-256) in DB with user, device/user-agent, created, last used, expiry.
- **Rotation**: every refresh issues a new refresh token and invalidates the old one. Reuse of an invalidated token revokes the whole session family and forces re-login.
- **Revocation**: logout deletes the current session; password or email change revokes all sessions; Account screen lists active sessions with "sign out" per session and "sign out everywhere".
- **CSRF**: double-submit token header (`X-CSRF-Token`) required on all state-changing requests, plus Origin/Host check.
- No `Authorization: Bearer` support unless explicitly enabled for API clients.
- **Password hashing**: argon2id (bcrypt only as fallback). Passwords 10-128 chars, checked against a small common-password list. Constant-time comparison; same error message and timing for unknown email vs wrong password.
- **Registration**: email stored lowercase, unique. Optional full name. Response never reveals whether an email exists.
- **Email verification**: single-use random token, stored hashed, valid 24h, required before login. `AUTO_VERIFY_IN_DEBUG` works only when `DEBUG=true`.
- **Password reset**: single-use hashed token, valid 30 min, revokes all sessions on success, generic response regardless of email existence.
- **Optional TOTP 2FA**: enable/disable in Account, recovery codes shown once, stored hashed.
- **Rate limiting** (per IP and per account): register/login/resend/reset max 10 per 60s. Login lockout: 5 failures → 15 min backoff for that account, increasing on repeat. Rate-limit store is persistent, not in-memory only.
- Unverified or disabled accounts cannot sign in.
- Email change marks account unverified, sends verification to the new address and a notice to the old one.
- Defaults: preferred currency EUR, reminder days 3.

## 2. Authorization and isolation

- Every query is filtered by the authenticated `user_id` in the repository layer; no endpoint accepts a `user_id` from the client.
- Accessing another user's object returns 404, not 403.
- All IDs are validated; list endpoints are paginated with a max page size.
- Audit log table: login success/fail, password/email change, session revoke, export, import, bulk delete, with timestamp and IP. No sensitive values logged.

## 3. Cards

| Field | Rule |
|---|---|
| label | required, matched by name on import |
| number | 4-19 digits, encrypted, shown grouped, masked in lists except on demand |
| amount | balance in minor units |
| currency | EUR, AZN, USD (default EUR) |
| order | drag-and-drop, auto-saved |
| delete | soft delete: hidden from pickers, old transactions keep showing the name (red) |

## 4. Transactions

| Field | Rule |
|---|---|
| datetime | required, stored UTC, shown Vienna |
| amount | > 0, 2 decimals, integer minor units internally |
| type | INCOME or EXPENSE |
| category | by type, or Other |
| comments | optional, max 1000 chars, encrypted |
| card | required, active only, must belong to user |

Income categories: Salary (default), Bank, Family, Other.
Expense categories: Groceries (default), Entertainment, Cafe/Restaurants, Shopping, Internet, Rent Insurance, Transport, Debt, Other.

Balance rules:
- Income adds to card, expense subtracts.
- Edit: reverse old effect, apply new. Delete: reverse effect. Import = create.
- Every transaction change and its balance change happen in **one DB transaction**; either both persist or neither.
- Balance is derivable: a "recalculate balances" admin/self-check function compares card amount to opening balance + sum of transactions and reports drift.
- No active card: cannot add transactions, imports fail.
- Concurrent edits use optimistic locking (`version` column); stale update returns 409.

Grid: add row, double-click edit, inline save, filters, search, sort, Date From/To (shared with charts), checkbox bulk delete (with confirmation and soft-delete grace: undo for 30s).

## 4a. Transfers

A transfer moves money between two active cards of the same user. It is never income or expense: excluded from Income, Expenses, Net, month/week comparisons, category charts, top-5 lists and report totals.

| Field | Rule |
|---|---|
| datetime | required, stored UTC, shown Vienna |
| from_card / to_card | required, active only, owned by user, must differ |
| amount_out | > 0, minor units, in from card currency |
| amount_in | > 0, minor units, in to card currency; same currency: equals amount_out, not editable; different: prefilled from current rate, editable |
| comments | optional, max 1000 chars, encrypted |

- Transfer and both balance changes happen in **one DB transaction**. Edit reverses old effect, applies new. Delete reverses both. Optimistic locking (`version`), stale update returns 409.
- Soft-deleted cards cannot be used for new transfers; old transfers keep showing the card name (red).
- Stored in a separate `transfers` table, API `/api/transfers`, user_id-filtered, cross-user 404, audited, rate limited like other writes.
- `recalc_balances` includes transfers in its drift check. Backup/restore unaffected.
- Exports include transfers (type TRANSFER); notepad import format unchanged.
- UI: "Transfer" button next to Add transaction (page header, top-bar quick-add). Grid shows transfers as neutral rows ("Card A → Card B"), filter type "Transfer", never counted in totals line.

## 4b. Tags

A tag is a free-form label owned by one user, attached to transactions (not transfers).

| Rule | Value |
|---|---|
| name | 1-30 chars, trimmed, letters/digits/spaces/hyphen/underscore, case-insensitive unique per user (first spelling kept) |
| limits | max 10 tags per transaction, max 200 tags per user |
| storage | `tags` + `transaction_tags` (many-to-many), every query filtered by user_id, cross-user access returns 404 |

- Transaction create/update take a `tags` list of names; unknown names are created in the same DB transaction (any failure rolls back transaction, balance and tags).
- API `/api/tags`: list with usage counts (non-deleted transactions), rename (409 on name clash), delete (removes only links), merge source into target (links moved without duplicates, source removed). Rename, delete and merge are audited.
- Filters: `tags` (comma-separated names) and `tag_mode` (`any` default, `all`) on transaction list, export, dashboard and `/api/reports/top`.
- `GET /api/reports/tag?tag=&date_from=&date_to=`: converted income, expense, net, per-category breakdown, transaction list; unknown tag 404. The ranged PDF/email report takes optional `tag` and then adds a tag section.
- Notepad import: optional line `🏷 Tags: a, b`; duplicate fingerprint includes the tag set. CSV/Excel export has a Tags column.
- UI: tag chips input in the transaction popup, chips in the table, Tags multi-select (any/all) in filters, Tag report card on Reports, Tags manager in Account > Preferences.

## 4c. Debts

A debt is money one person owes another, tracked outside the cards. Debts never move card balances and are excluded from Income, Expenses, Net, comparisons, category charts and report totals unless a repayment is explicitly recorded as a transaction.

| Field | Rule |
|---|---|
| person | 1-60 chars, trimmed |
| direction | OWED_TO_ME or I_OWE |
| amount | original amount, > 0, minor units |
| currency | EUR, AZN, USD; cannot change once repayments exist |
| started_on / due_on | dates; due optional, not before start |
| note | optional, max 1000 chars, encrypted |
| status | open or settled, derived from remaining |
| created_at / updated_at / version | UTC timestamps; optimistic locking, stale update returns 409 |

Repayments (`debt_repayments`):

| Field | Rule |
|---|---|
| amount | > 0, minor units, cannot exceed remaining |
| repaid_on | date |
| comment | optional, max 1000 chars, encrypted |
| transaction_id | optional link to the transaction recorded with it |

- Remaining = original - sum of repayments. Remaining 0 → status settled automatically; deleting a repayment reopens it. Lowering the original amount below the repaid sum returns 422.
- Overdue = open and due_on before today (Vienna). Overdue is a computed flag, not a status.
- **Record as transaction** (opt-in per repayment, `record_transaction` + `card_id`, active own card): in one DB transaction the repayment and a transaction are created through the transaction service. OWED_TO_ME → INCOME (category Other), I_OWE → EXPENSE (category Debt). Debt currency ≠ card currency: converted with the currency converter. Comment is "person" or "person: comment". Balance changes per section 4. Any failure saves nothing.
- Link consistency: deleting the repayment also deletes its transaction (balance reversed) in one DB transaction. Deleting the transaction from the grid keeps the repayment and the debt remaining unchanged and clears the link in the same DB transaction; the money record is gone, the debt history stays. Restoring the transaction through undo does not restore the link. Deleting a debt deletes its repayments and keeps already recorded transactions.
- Stored in `debts` and `debt_repayments`, every query filtered by user_id in the repository, cross-user access returns 404, writes audited (debt_create, debt_update, debt_delete, debt_repayment_add, debt_repayment_delete). Rate limiting: no write route has a limiter in this app; debts follow the same rule.
- API `/api/debts`: list (filters `direction`, `status`, `person` substring), create, `GET /{id}`, update (`version` required), delete, `POST /{id}/repayments`, `DELETE /{id}/repayments/{repayment_id}`, `GET /summary`. Debt output carries remaining, overdue and its repayments.
- Summary: open debts only; total owed to me and total I owe converted to the preferred currency, plus per-person totals (person matched case-insensitively). The dashboard exposes the same two totals.
- Reminders: overdue open debts go into the existing daily reminder job as one batched email of kind `debt_overdue`, once per user per day, tracked in `reminder_log` (idempotent). Manual send can force.
- Export: `GET /api/data/export/debts?format=csv|xlsx|pdf` lists debts and repayments (Type DEBT or REPAYMENT) with the same formula-safe cells; audited as export. Backups carry both tables; key rotation re-encrypts debt notes and repayment comments.
- UI: sidebar entry "Debts". Two summary cards (They owe me, I owe), segmented filter (All, Owed to me, I owe, Settled), list grouped by person with direction chip (green OWED_TO_ME, red I_OWE), remaining of original, progress bar, due date (red when overdue), actions Add repayment, Edit, Delete (confirm). Row click opens a detail popup with repayment history and an add-repayment form (amount prefilled with remaining, date, comment, optional "record as transaction" with card select). Add/edit popup validates under the fields. Empty state with Add debt button. Dashboard shows two draggable chips "Owed to me" and "I owe".

## 4e. Alerts

Unusual-spending and duplicate detection. Advisory only: never blocks saving, no emails or notifications. EXPENSE only; transfers excluded. History of deleted cards still counts.

- Unusual amount: history = same user's non-deleted expenses in the same category in the 180 days before the transaction (itself excluded), converted to the preferred currency in SQL. Needs at least 8 samples. Flag when amount > max(3 x median, median + 3 x 1.4826 x MAD, 20.00 in preferred currency). Flag carries median and ratio (amount / median).
- Possible duplicate: another expense of the same user with the same amount and category, and either the same card within 10 minutes (inclusive), or the same non-empty comment within the same Vienna day. Comments are encrypted, so SQL narrows candidates and comments are compared after decryption. Flag carries the other transaction's id and time.
- POST /api/transactions/check: body as create plus optional `exclude_id` query (edit mode); returns flags; writes nothing.
- Transaction list items carry `flags` (batched for the visible rows, empty when dismissed) and `flags_dismissed`. `flagged_only` filter returns undismissed flagged rows.
- POST /api/transactions/{id}/dismiss-flags sets the stored dismissal; changing amount or category clears it. Cross-user access returns 404.
- Dashboard `flagged_count`: undismissed flagged expenses of the last 30 days.
- UI: inline amber notice under the amount in the transaction popup (debounced 400 ms), amber flag icon with tooltip and a dismiss row action in the table, "Flagged only" toggle in Filters, "N flagged" chip on Overview that sets the filter.

## 5. Currency

- Rates stored as USD value of 1 unit (USD = 1). Conversion: `amount * (fromRate / toRate)` using Decimal, rounded half-even to 2 places.
- Source: `open.er-api.com` with 5s timeout, cached, retries with backoff; fallbacks EUR 1.08, AZN 0.59. Failure never blocks the app; UI shows "rates stale since …".
- Manual override sticky until reset. Refresh skips manual rows unless forced. USD not editable. Rate must be > 0 and within sane bounds.
- Dashboard converts to preferred currency. Data Management shows raw per-currency card totals.

## 6. Dashboard (Overview)

Six blocks (including Insights, see 6b), draggable by ⋮⋮, order saved in browser.

1. **Summary cards**: Income, Expenses, Net (converted); Future Spendings (sum of `needed - have` over open goals where > 0); Repetitive Spendings (active recurring expenses, converted); Month over Month; Week over Week (Monday start).
2. **Charts**: daily trend with From/To + Reset; category chart (Compare / Expenses / Income). Date range synced with grid; charts recalculate from visible rows. No filter: daily = current month to today, monthly = last ~6 months. Ranges over ~93 days plot only days with data.
3. **Repetitive spendings**.
4. **Transactions grid** with Import, Export Excel, Export PDF.

5. **Budgets**: see 6a.

Aggregations run server-side in SQL; the UI never loads all rows to compute totals.

## 6a. Budgets

A budget is a weekly or monthly limit for one expense category of one user.

| Field | Rule |
|---|---|
| category | expense category |
| period | WEEKLY or MONTHLY, default MONTHLY |
| limit_amount | > 0, integer minor units |
| currency | EUR, AZN or USD, default preferred currency |

- Uniqueness is (user, category, period): a category may have one weekly and one monthly budget at the same time.
- API `/api/budgets` (list, create, update, delete) and `GET /api/budgets/status`; create, update and list accept and return `period`; user_id-filtered in the repository, cross-user 404, audited, rate limited like other writes. Changing the period of a budget recalculates its status and clears its old notifications and email dedup records.
- Periods in Europe/Vienna: monthly = calendar month; weekly = Monday 00:00 to Sunday 23:59:59 (the next Monday 00:00 is the exclusive end). Spending is the sum of EXPENSE transactions of the current period, calculated in SQL per category, transfers excluded, converted to the budget currency with the standard converter. No period rows are stored; budgets reset automatically at each period start.
- Status per budget: period, period start and end dates, limit, spent, remaining, percent, state (`ok` under 80%, `warning` 80–99%, `exceeded` 100% and over) and days left in the period (end date minus today). Exact values only, no projections.
- `GET /api/dashboard` includes a budgets summary (count of warning and exceeded across both periods).
- Email alert: when creating a transaction pushes a budget over 80% or 100% for the first time in its period, one email is queued per budget per threshold per period, idempotent via `reminder_log` keyed by the period start; respects the user's email settings.
- In-app notifications: dedup keys `budget_warning:{budget_id}:{period_start}` and `budget_exceeded:{budget_id}:{period_start}`; a new period creates fresh alerts; they auto-resolve when the period rolls over, the budget is raised or the budget is deleted. Notification text names the period.
- UI: Budgets block on Overview, rows grouped by period (Weekly first, then Monthly, subheading only when both exist). Each row: category icon and color, period chip ("Weekly" / "Monthly"), days left ("3 days left"), spent / limit, progress bar accent under 80%, amber 80–99%, red over, percent, remaining, edit/delete with confirm. No days-left label in the block header. "Add budget" lives in the header; the empty state shows its own button only when no budgets exist, never both. Add/edit popup: Weekly / Monthly segmented control above category, limit and currency; the category select offers only expense categories without a budget in the chosen period. The transaction popup shows an inline non-blocking warning checking the weekly and monthly budgets of the chosen expense category and showing the more severe one with its period ("Weekly budget Groceries: 85% used, 30.00 EUR left"). A chip "N budgets near limit" appears on the dashboard when any warning or exceeded exists.

## 6b. Insights

Automatic observations about one Vienna calendar month.

- `GET /api/insights?month=YYYY-MM` (default: current month). Current month: period = first day to today, compared with the same number of days of the previous month (clamped to its length). Closed month: full month compared with the same number of days of the month before. Future month: empty list.
- Each insight is structured data, not prose: `code`, `severity` (`info`, `good`, `warning`), `params` (numbers, category, amounts, percent, date), converted to the preferred currency. Response: `{month, currency, items}`. The client translates and formats.
- Computed in SQL aggregates, EXPENSE/INCOME transactions only, transfers excluded, user_id-filtered in the repository.
- Codes: `biggest_expense`, `top_category` (share of spending), `category_increase`, `category_decrease` (percent and amount; categories need at least 20 in preferred currency and 3 transactions in one of the two periods, and spending in the previous period), `total_up`, `total_down` (both periods > 0, change non-zero), `savings_rate` (income > 0), `daily_average` (average and projected month-end spend), `busiest_weekday` (needs 2+ days with spending), `no_spend_days` (3+ days elapsed, count > 0).
- Insights lacking data are skipped. At most 6 are returned, ranked by usefulness (warnings and large changes first).
- `GET /api/dashboard` includes the top 3 as `insights`.
- Monthly scheduled email: body lists the insights of the closed month (English, one template function); the PDF gets an "Insights" section. One send per user per month, idempotent via `reminder_log` (`insights`, first day of the month).
- UI: draggable "Insights" glass card on Overview with up to 3 rows (icon, sentence, colored delta chip), "See all" opens a popup with all insights and a month select. Empty state "Not enough data yet". Text in both languages.

## 7. Recurring bills

- Fields: title, amount, currency, frequency (weekly/monthly/yearly), category (expense category, default Other), next_occurrence, active, note (encrypted).
- Never auto-posted as transactions.
- **Pay with transaction** (opt-in per payment): `POST /api/recurring/{id}/pay-with-transaction` takes card_id (active, own), optional amount override, optional datetime (default now), optional comment. In one DB transaction it marks the bill paid (same rules and 409 as Mark paid) and creates an EXPENSE transaction in the bill's category via the transaction service; card balance changes per section 4. Bill currency ≠ card currency: amount converted with the currency converter unless overridden. Any failure saves nothing. Audit logged. Plain Mark paid creates nothing.
- **Mark paid**: row greyed until the period starting at `next_occurrence` ends (weekly +7d, monthly +1 month clamped, yearly +1y). Then paid state clears and due date advances. Cannot mark paid twice in a period.
- **Reminders**: daily job 08:00 Europe/Vienna. Window = reminder days (0 = no early mail). Kinds: upcoming, due, overdue; one batched email per kind per user per day, tracked in a `reminder_log` table (idempotent across restarts). Paid items skipped. Manual send can force.

## 8. Future Spendings (goals)

Not linked to cards.

| Field | Rule |
|---|---|
| title | required |
| needed | > 0 |
| have | >= 0 |
| target date | required |
| comment | optional, encrypted |
| achieved | sets end date, cannot achieve twice |

UI: pie (Needed vs Have), progress bar for selected open goal, table.

## 8a. Notifications

In-app bell. No email, no push; existing email reminders unchanged.

- Table `notifications`: user_id, kind, entity_type (`bill`, `debt`, `budget`, `goal`), entity_id, dedup_key (unique per user), severity (`info`, `warning`, `danger`), params (JSON, structured values only, no prose), created_at, read_at, dismissed_at, resolved_at.
- Kinds: `bill_upcoming` (info), `bill_due` (warning), `bill_overdue` (danger) from active unpaid recurring bills with the same classification as section 7 reminders (user reminder days, 0 = no upcoming kind, Vienna dates); `debt_overdue` (danger) for open debts past due; `budget_warning` (warning, 80-99%) and `budget_exceeded` (danger, 100%+) per budget per Vienna month from the budget status of 6a; `goal_overdue` (warning) for open goals past target date.
- dedup_key: `bill_{upcoming|due|overdue}:{bill_id}:{period_start}`, `budget_{warning|exceeded}:{budget_id}:{YYYY-MM}`, `debt_overdue:{debt_id}`, `goal_overdue:{goal_id}`. A key never creates a second row, even after restart; a dismissed row stays dismissed.
- Auto-resolve: `sync_notifications` derives the wanted set from current state in a constant number of SQL queries (no N+1). Active rows no longer wanted get `resolved_at` (bill paid or deleted or moved to another kind or period, debt settled or deleted, goal achieved or deleted, budget raised or deleted, month changed). A resolved row whose key becomes wanted again is reactivated, not duplicated. Params of active rows refresh.
- Triggers: the daily 08:00 job for all deliverable users under the existing job lock (also deletes resolved or dismissed rows older than 30 days); `GET /api/notifications`, at most once per 60 seconds per user; after state-changing writes of bills, debts, budgets, goals and transactions.
- API `/api/notifications` (user_id-filtered in the repository, cross-user 404, write routes rate limited): `GET` (unresolved and undismissed, newest first, `unread_count`, `offset`, `limit` max 50), `POST /{id}/read`, `POST /read-all`, `POST /{id}/dismiss`, `POST /dismiss-all`.
- UI: bell button at the end of the top bar with round unread badge (`9+` above 9, hidden at 0, `aria-live` polite). Glass popover (bottom sheet under 768px) from the shared popover module: header with "Mark all read", list grouped Today / Earlier (Vienna day), rows with severity icon, sentence built from params with shared formatters, relative time, unread dot, dismiss button; click marks read and opens the related screen (bills and budgets: Overview blocks, debts: Debts, goals: Future Spendings) highlighting the item. Empty state "You're all caught up", "Dismiss all" footer. Polls every 60 seconds and on window focus while the tab is visible. Esc and outside click close, focus trapped, 44px touch targets. Text in both languages.

## 9. Reports and scheduled email

- Top 5 expenses and top 5 earnings by converted amount.
- Download PDF and Email report require From and To (swap if From > To; max range 5 years).
- PDF: expenses, income, category breakdown. Email attaches PDF to account email only.
- Scheduled PDFs (verified + active users): weekly Monday 00:00 Vienna, monthly 1st 00:00 Vienna.
- Scheduler runs in one process with a DB-based job lock so multiple workers never send duplicates. Missed jobs after downtime run once on startup. Email sending uses a queue with retries and failure log.
- SMTP config in `backend/email.env`, never committed.
- Excel/CSV/PDF export escapes cells starting with `= + - @` to prevent formula injection.

## 10. Import (.txt notepad)

Only `.txt`, UTF-8, max 2 MB, validated by content not just extension. Blocks start with `🔴 Expenses`, `🔴 Expense`, or `🟢 Income`.

```
📅 DD.MM.YY, HH:MM
💰 Expense: 1.3
💳 Card: Revolut
```

- Optional: category (emojis stripped, aliases like "taxi" → Transport), comments.
- Dates are Vienna time. Amount > 0, comma or dot decimals.
- Card match: exact name (case-insensitive) or unique last 4 digits. Unknown card → fail with active card names.
- Duplicate fingerprint: date (to the minute, UTC), amount, type, category, comments, card. Re-import skips matches.
- **Atomic**: whole import in one DB transaction. Dry-run preview first (counts of new / duplicate / invalid with line numbers), then confirm.

## 11. Encryption and secrets

- Fernet via `MultiFernet` for: card numbers, transaction comments, recurring notes, goal comments, notepad. Supports key rotation without data loss; rotation command included.
- Keys and `SECRET_KEY` come from environment or files in `instance/` with restrictive permissions; never in the repo (`.gitignore` covers `instance/`, `*.env`).
- App refuses to start in non-debug mode with default or missing secrets.
- Provide `backup` command: consistent SQLite backup (`.backup` API) plus both key files into a timestamped archive; restore command with integrity check.

## 12. Web security

- Server binds to `127.0.0.1` by default. Exposing it requires HTTPS (reverse proxy) and `COOKIE_SECURE=true`.
- Security headers: strict CSP (no inline scripts; nonces or hashes), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, HSTS when on HTTPS, `Cache-Control: no-store` on authenticated API responses.
- No CORS (same-origin only).
- All user-supplied text escaped on output; no `innerHTML` with user data.
- Pydantic validation on every input with explicit length and range limits; unknown fields rejected.
- Generic error messages to clients; details only in server logs. Logs never contain passwords, tokens, card numbers, or comments.
- API docs and `/openapi.json` only if `DEBUG=true`. Health check `/health` returns no internal details.
- Dependencies pinned in `requirements.txt` with hashes; run `pip-audit` in the test script.

## 13. Stability and data integrity

- SQLite: WAL mode, `foreign_keys=ON`, `busy_timeout`, short transactions, indexes on `(user_id, date)`, `(user_id, card_id)`, `(user_id, category)`.
- Schema managed by Alembic migrations; app checks schema version on start and refuses to run on mismatch.
- Foreign keys with explicit `ON DELETE` rules; soft delete via `deleted_at`.
- Structured logging with request IDs; rotating log files.
- Global exception handler; scheduler errors never crash the app.
- Graceful shutdown finishes in-flight requests and jobs.
- Startup self-check: DB reachable, keys present, migrations current, SMTP configured (warn only).

## 14. Testing

pytest, in-memory SQLite. Required coverage:
- Balance rules (create / edit amount / edit type / edit card / delete / import).
- Currency conversion and rounding.
- Recurring period math (month clamp, leap year, paid state).
- Auth: login, refresh rotation, reuse detection, lockout, CSRF rejection, cross-user access returns 404.
- Import: parsing, aliases, duplicates, atomic rollback.
- Reminder idempotency.

## 15. Screens

| Menu | Content |
|---|---|
| Overview | totals, charts, recurring bills, transactions |
| Calendar | month grid: daily income and expense totals, bills, goals and debts due, day detail panel |
| Future Spendings | goals |
| Debts | summary cards, filter, list grouped by person, repayments |
| Reports | top lists, ranged PDF, email PDF |
| Data Management | cards, drag order, import/export, rates, per-currency totals, backup |
| Account | tabs (#/account, /security, /preferences, /notes): Profile; Security (password, 2FA, active sessions, security activity); Preferences (categories, reminders); Notes |
| Sign Out | avatar menu |

Shell:
- Sidebar (floating glass, tooltips): logo, navigation icons, avatar button with user initials at the bottom. Under 768px it becomes the fixed bottom nav with the avatar last.
- Avatar menu (popover opening upward; bottom sheet under 768px): name, email, Account link, Theme (Dark / Light / System), Language (English / Русский), Sign Out.
- Top bar (glass pill, full content width, wraps when narrow): page title on the left; the Overview adds today's date (Vienna) under it. The screen's primary action sits at the right end.
- Under 768px the top bar shows title, search icon (expands), Filters button with badge, period select instead of pills, round add button.
- Period and filters are global per screen, saved in localStorage, and drive the dashboard cards, charts and transactions table together.
- Popovers: Esc and outside click close, focus is trapped while open, never overflow the viewport. Touch controls are at least 44px high.

| Screen | Top bar controls | Primary action |
|---|---|---|
| Overview | search, period pills (This week, This month, Last month, Last 3 months, This year, Custom with two dates in a popover), Filters popover (type All/Income/Expense/Transfer when transfers exist, card, category, Reset) with active-count badge | Add transaction; More menu: Add transfer, Import, Export Excel |
| Calendar | none (month title, previous and next arrows and Today sit on the page) | Add transaction (prefilled with the selected day) |
| Reports | period pills and Custom only | none (PDF and email stay on the page) |
| Future Spendings | none | Add goal |
| Debts | none (segmented filter sits on the page) | Add debt |
| Data Management | none | Add card |
| Account | none | none |

### 15a. Calendar

- `GET /api/calendar?month=YYYY-MM` (default: current Vienna month) returns `{month, currency, summary, days}`; `days` has one entry per day: `income` and `expense` totals (transactions only, transfers excluded, converted to the preferred currency, Vienna days), `bills`, `goals`, `debts`.
- Bills: active recurring bills projected from `next_occurrence` by frequency (weekly every 7 days, monthly and yearly clamped to month end), so a month can hold several weekly dates. `paid` applies only to the occurrence on `next_occurrence`. Goals appear on their target date and, when achieved, on their end date. Open debts appear on their due date.
- `GET /api/calendar/day?date=YYYY-MM-DD` returns the same day entry plus that day's transactions.
- One query per source (totals, bills, goals, debts), no per-day queries; user_id filtered in repositories.
- UI: Monday-first grid in a glass card; header with month name, previous and next arrows, Today; totals strip (income, expenses, net) above the grid. Cells show day number, expense (red) and income (green) totals, up to 3 dots or mini chips (bills amber unpaid and grey paid, goals accent, debts), a spending heat tint relative to the month maximum; today outlined, other-month days dimmed. Click opens a side panel (bottom sheet under 768px) with transactions, bills with Mark paid actions, goals, debts and Add transaction prefilled with the date. Under 768px cells show dots only. Keyboard: arrows move between days, Enter opens, Esc closes.

## 15b. Onboarding

- User fields: `onboarding_completed` (bool, default false for new users; the migration sets every existing user to true) and `onboarding_step` (1-4, default 1). Both are part of `UserOut` (`/api/auth/me`, `/api/account/profile`).
- `GET /api/account/onboarding` returns `{completed, step}`. `POST /api/account/onboarding/step` `{step}` saves the step (409 when already completed). `POST /api/account/onboarding/complete` and `POST /api/account/onboarding/skip` set completed and return the state; `POST /api/account/onboarding/restart` sets completed false and step 1. All are scoped to the authenticated user. None deletes or creates data; audit events `onboarding_step`, `onboarding_complete`, `onboarding_skip`, `onboarding_restart`.
- The wizard creates data only through the existing endpoints (`PATCH /api/account/profile`, `POST /api/cards`, `POST /api/transactions`), so validation, encryption and balance rules are identical to the normal screens.
- UI: after sign-in with onboarding not completed, a full-screen glass wizard covers the app. Four steps with a progress indicator and a Skip link on each: 1 Welcome (language, preferred currency); 2 First card (label, currency defaulting to the preferred one, starting balance, optional last 4 digits); 3 First transaction (type toggle, amount, category, card prefilled, optional comment; explains the balance change and shows the new balance after saving); 4 Done (summary and shortcuts: Add a recurring bill, Set a savings goal, Import from a notepad file).
- Errors show under fields. Enter continues. Esc does not close. A reload resumes at the saved step. Under 768px the wizard is full-screen with 48px touch targets.
- The Overview and Data Management empty states and Account > Preferences ("Run setup again") restart the wizard.
- The seed command's test user is onboarding completed.

## 16. Out of scope

Bank sync, shared household accounts, auto-posting recurring items, goals pulling money from cards.
