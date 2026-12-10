# UTE — Unemployment to Employment

UTE is a recruitment platform intended to connect job seekers with employers in Kenya.

## Current recovery status

This branch is a recovery and testing build. It restores the Flask application and the core account, job-posting, application, profile, messaging, and admin routes.

**Do not treat this build as production-ready yet.** Payments are disabled. The legacy salary-split model is not implemented. The platform still needs a full security, privacy, accessibility, legal, and deployment review.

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

Set environment variables before starting:

- `FLASK_SECRET_KEY`: a random secret of at least 32 characters for production sessions.
- `UTE_ADMIN_USERNAME`: initial administrator username.
- `UTE_ADMIN_PASSWORD`: initial administrator password (16–256 characters, unique, and never reused).
- `UTE_ADMIN_EMAIL`: optional administrator email.
- `DB_PATH`: optional SQLite database file path.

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

Configure `FLASK_SECRET_KEY`, `UTE_ADMIN_USERNAME`, and `UTE_ADMIN_PASSWORD` as private environment variables in Render. Do not put their values in this file or in GitHub.

The current app uses SQLite by default and is a development/recovery build only. Do not deploy it for real users or store real applicant, employer, identity, CV, or payment data. A Render persistent disk alone does not provide the concurrency, migration, backup, and operational controls required here. Migrate to managed PostgreSQL, implement database migrations, add backups, and successfully test restoration before production.

A sample local environment file is provided at `.env.example`. Copy it to `.env` for local development and replace the placeholder values. Never commit a real `.env` file.

## Automated checks

GitHub Actions runs Python compilation and pytest checks for pushes to `ute-recovery`.

Run the same checks locally:

```bash
python -m py_compile app.py ute.py mpesa.py
pytest -q
```

## Important security and launch checklist

- Rotate any credentials that were ever committed to the public repository history.
- Set a unique production `FLASK_SECRET_KEY`.
- Use HTTPS and secure cookies in production.
- CSRF protection is now enabled for state-changing requests and forms on this recovery branch; keep the regression tests passing as forms are added.
- Basic SQLite-backed throttling is now present for login and registration. It is not a distributed production rate limiter; replace it with a shared service such as Redis and verify trusted proxy/client-IP handling before launch.
- Add account recovery, email verification, and multi-factor authentication for administrators.
- Review every role and object-level permission, especially messages, applicant records, CVs, and employer data.
- Complete privacy notices, retention/deletion processes, and secure document upload/download storage. The current application does not provide a secure CV/document upload system.
- Use PostgreSQL, backups, monitoring, and tested recovery procedures for production. Business verification and administrator promotion are intentionally disabled until the evidence and MFA/audit workflows exist.
- Obtain Kenyan legal advice on employment-agency obligations and any proposed fees before launch.
- Integrate a regulated payment provider only after the business model, signed webhooks, idempotency, refunds, reconciliation, and ledger controls have been reviewed.

See [PRODUCTION_READINESS.md](PRODUCTION_READINESS.md) for the full launch gate and [SECURITY.md](SECURITY.md) for the security policy.

## Branch policy

Work on `ute-recovery` until checks and review are complete. Do not merge into `main` or deploy to production without an explicit release decision.
