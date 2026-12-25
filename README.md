# Expense Tracker 3.0

Multi-user personal finance app. FastAPI, SQLite, vanilla JS. Runs locally on Windows. Spec: `SPEC.md`. Licences: `THIRD_PARTY_LICENSES.md`.

## Screenshots

All data shown is made up.

![Overview with balances, trend and categories](docs/screenshots/overview.png)

| Calendar | Reports |
|---|---|
| ![Calendar with daily totals](docs/screenshots/calendar.png) | ![Top expenses and earnings](docs/screenshots/reports.png) |

<img src="docs/screenshots/mobile.png" alt="Overview on a phone" width="260">

## Install

Requires Windows and Python 3.12. No other setup.

1. Copy the folder anywhere.
2. Double-click `Start Expense Tracker.bat`. On first run it creates `.venv` and installs the pinned, hash-verified packages from `requirements.txt`.

Developers: `.venv\Scripts\python -m pip install --require-hashes -r requirements-dev.txt`. Edit `requirements.in` / `requirements-dev.in`, then recompile with `python -m piptools compile --allow-unsafe --generate-hashes --strip-extras`.

## First run

`Start Expense Tracker.bat` then:

- generates `instance/secret_key` and `instance/fernet_keys` (only if missing),
- restricts `backend/email.env`, `instance/app.db`, both key files and `instance/backups/` to your Windows user (`python -m app.cli.secure_files`),
- applies database migrations (`alembic upgrade head`),
- starts the server and opens the browser.

Register the first account in the browser. Verification mails need SMTP (below); in the meantime mails stay queued.

## Ports and settings

Default: `http://127.0.0.1:8086`. Settings come from environment variables or `backend/email.env` (never committed):

| Variable | Default | Meaning |
|---|---|---|
| `HOST` | `127.0.0.1` | Bind address. Keep loopback unless behind a proxy |
| `PORT` | `8086` | Listen port; launcher and `PUBLIC_URL` follow it |
| `PUBLIC_URL` | `http://HOST:PORT` | Base URL used in mail links |
| `COOKIE_SECURE` | `false` | Set `true` behind HTTPS (also enables HSTS) |
| `DEBUG` | `false` | Never enable in production (enables `/docs`, relaxes key checks) |
| `SCHEDULER_ENABLED` | `true` | Reminders, reports, mail delivery, daily backup |
| `LOG_LEVEL` | `INFO` | Logs in `instance/logs/` (rotating) |

Limits enforced by the app: JSON bodies 1 MB, import uploads 2 MB (HTTP 413 otherwise).

## SMTP setup

Create `backend/email.env`:

```
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USER=you@example.com
SMTP_PASSWORD=app-password
SMTP_FROM=you@example.com
PUBLIC_URL=http://127.0.0.1:8086
```

Restart the app. Startup logs `SMTP not configured` if a value is missing. Run `python -m app.cli.secure_files` afterwards so the file is owner-only (the launcher does this on every start).

## Backups

Automatic: once a day (Vienna date) the scheduler writes `instance/backups/backup-YYYYMMDD-HHMMSS.zip` (database snapshot plus both key files), keeps the newest 14 and logs success or failure. The last backup time is shown on the Data Management screen. Archives contain the keys: store off-site copies encrypted and protect them like the database.

Manual:

```
cd backend
..\.venv\Scripts\python -m app.cli.backup
```

## Restore

Stop the app first.

```
cd backend
..\.venv\Scripts\python -m app.cli.restore ..\instance\backups\backup-YYYYMMDD-HHMMSS.zip
```

Without `--force` it refuses to overwrite an existing database. With `--force` it saves the current state to `instance/backups/pre-restore-*.zip`, then replaces the database and key files. Integrity is checked before anything is replaced. Start the app afterwards (migrations run automatically).

## Key rotation

Rotates the Fernet key that encrypts card numbers, comments and notes. A backup is taken first. Stop the app, then:

```
cd backend
..\.venv\Scripts\python -m app.cli.rotate_keys
..\.venv\Scripts\python -m app.cli.rotate_keys --drop-old
```

The first command adds a new key and re-encrypts all data; the second removes previous keys once you have verified the app works and kept a backup made before the rotation. Rotate `instance/secret_key` by replacing the file: this signs everyone out.

## Upgrade

1. Stop the app and run a manual backup.
2. Replace the program files (keep `instance/` and `backend/email.env`).
3. Start `Start Expense Tracker.bat`: it installs changed pinned packages only on a fresh `.venv`, so after a dependency change run `.venv\Scripts\python -m pip install --require-hashes -r requirements.txt` first. Migrations run on start; the app refuses to start on a schema mismatch.
4. Check the Data Management screen and `instance/logs/`.

Rollback: stop the app, restore the pre-upgrade backup, reinstall the old files.

## Running behind HTTPS

The app speaks plain HTTP on loopback; terminate TLS in a reverse proxy (Caddy, nginx, IIS ARR) on the same machine.

1. Set `COOKIE_SECURE=true` and `PUBLIC_URL=https://your.host` in `backend/email.env`.
2. Proxy to `http://127.0.0.1:8086`; forward `X-Forwarded-For` and `Host`.
3. Uvicorn trusts `X-Forwarded-For` only from `127.0.0.1`. For a proxy on another host add `--forwarded-allow-ips <proxy-ip>` to the launcher command. Otherwise rate limits see the proxy IP.
4. Do not expose port 8086 itself. The proxy may also cap bodies (`client_max_body_size 2m`), but the app enforces limits regardless.
5. Keep `HOST=127.0.0.1`.

## Security checklist

- [ ] `DEBUG=false`; `COOKIE_SECURE=true` when served over HTTPS
- [ ] `HOST=127.0.0.1` (or only the proxy can reach the port)
- [ ] `instance/secret_key` ≥ 32 characters, `instance/fernet_keys` valid (startup refuses otherwise)
- [ ] `backend/email.env`, `instance/app.db`, key files and `instance/backups/` readable only by the service user (startup warns in the log if not; fix with `python -m app.cli.secure_files`)
- [ ] SMTP uses an app password, not the account password
- [ ] Off-site, encrypted copy of `instance/backups/` tested by a restore
- [ ] Windows disk encryption (BitLocker) on the data drive
- [ ] `scripts\test.bat` passes, including `pip-audit` of the pinned dependencies
- [ ] Logs reviewed for `Backup failed`, `Permissions too open`, scheduler errors
- [ ] Windows and Python kept patched; dependencies re-audited before each upgrade
