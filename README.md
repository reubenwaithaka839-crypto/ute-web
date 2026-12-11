# UTE — Unemployment to Employment

UTE is a recruitment platform intended to connect job seekers with employers in Kenya.

## Current recovery status

This branch is a recovery and testing build. It restores the Flask application and the core account, job-posting, application, profile, messaging, and admin routes.

**Do not treat this build as production-ready yet.** Payments are disabled. The legacy salary-split model is not implemented. The platform still needs a full security, privacy, accessibility, legal, and deployment review.

## Candidate features now available on the recovery branch

- Save active vacancies to a personal shortlist and remove them later.
- View a private list of your own applications and their current employer-reported status.
- Open the existing private employer chat when an application has been accepted.
- Browse active vacancies and save them directly from the job list or dashboard.

The recovery branch also includes advanced vacancy filters and an employer recruitment centre with applicant pipeline stages and status audit events. Employers can also pause, close and reopen their own vacancies. Vacancy type (full-time, part-time, contract, temporary, internship, apprenticeship, casual) and work arrangement (on-site, hybrid, remote) are stored as structured fields and can be filtered separately. New registrations require explicit acceptance of a versioned terms page, with the accepted version recorded against the account.

These are early platform capabilities, not a claim that UTE is production-ready. Email/SMS alerts, secure CV uploads, interview scheduling, employer verification, and payments are not yet active.

See [PRODUCT_ROADMAP.md](PRODUCT_ROADMAP.md) for the phased feature plan and release gates.

## Run locally

Use Python 3.11 or newer.

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

For development and test tools, install the separate development requirements:

```bash
pip install -r requirements-dev.txt
```

Set environment variables before starting:

- `FLASK_SECRET_KEY`: a random secret of at least 32 characters for production sessions.
- `UTE_ADMIN_USERNAME`: initial administrator username.
- `UTE_ADMIN_PASSWORD`: initial administrator password (16–256 characters, unique, and never reused).
- `UTE_ADMIN_EMAIL`: optional administrator email.
- `DB_PATH`: optional SQLite database file path.
- `UTE_TRUSTED_PROXY_CIDRS`: optional comma-separated CIDR ranges for reverse proxies you control. Only configure this after confirming the actual proxy addresses; forwarded client IP headers are ignored unless the immediate peer is in these ranges.

Then run:

```bash
python app.py
```

Open `http://127.0.0.1:5000`.

Never commit real secrets or a populated database to GitHub. Keep credentials in your local environment or the hosting provider's secret/environment settings.

## Render preparation

For a Render web service, the typical commands are:

- Build: `pip install -r requirements.txt`
- Start: `gunicorn app:app`

Provision a managed PostgreSQL database in Render and set `DATABASE_URL` to its private/internal connection string. Also configure `FLASK_SECRET_KEY` (32+ random characters), `UTE_ADMIN_USERNAME`, and `UTE_ADMIN_PASSWORD` (16+ unique characters) as private environment variables. Do not put their values in this file or in GitHub.

The app uses SQLite for local development and supports PostgreSQL through `DATABASE_URL` (the PostgreSQL driver is included). A production deployment must use a managed PostgreSQL instance; startup intentionally fails on Render if `DATABASE_URL` is missing. The schema is currently initialized with `CREATE TABLE IF NOT EXISTS`; a formal versioned migration system, production database provisioning, backups, and a successful restore drill are still required before real user data is accepted.

A sample local environment file is provided at `.env.example`. Copy it to `.env` for local development and replace the placeholder values. Never commit a real `.env` file.

## Automated checks

GitHub Actions runs Python compilation and SQLite/PostgreSQL pytest checks for pushes to `ute-recovery`. A separate scheduled security workflow runs Bandit and pip-audit, stores machine-readable reports as short-lived artifacts, and fails when a scan reports findings.

Run the same checks locally:

```bash
python -m py_compile app.py ute.py mpesa.py
pip install -r requirements-dev.txt
pytest -q
```

## Important security and launch checklist

- Rotate any credentials that were ever committed to the public repository history.
- Set a unique production `FLASK_SECRET_KEY`.
- Use HTTPS and secure cookies in production.
- CSRF protection is now enabled for state-changing requests and forms on this recovery branch; keep the regression tests passing as forms are added.
- Database-backed throttling is present for login and registration. Validate the hosting proxy's client-IP behavior and consider atomic Redis-backed limits before launch.
- Add account recovery, email verification, and multi-factor authentication for administrators.
- Review every role and object-level permission, especially messages, applicant records, CVs, and employer data.
- Complete privacy notices, retention/deletion processes, and secure document upload/download storage. The current application does not provide a secure CV/document upload system.
- Provision PostgreSQL, add versioned migrations, backups, monitoring, and tested recovery procedures for production. Business verification and administrator promotion are intentionally disabled until the evidence and MFA/audit workflows exist.
- Obtain Kenyan legal advice on employment-agency obligations and any proposed fees before launch.
- Integrate a regulated payment provider only after the business model, signed webhooks, idempotency, refunds, reconciliation, and ledger controls have been reviewed.

See [PRODUCTION_READINESS.md](PRODUCTION_READINESS.md) for the full launch gate and [SECURITY.md](SECURITY.md) for the security policy.

## Branch policy

Work on `ute-recovery` until checks and review are complete. Do not merge into `main` or deploy to production without an explicit release decision.
