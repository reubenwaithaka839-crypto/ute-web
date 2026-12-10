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

- `FLASK_SECRET_KEY`: a long, random secret used to sign sessions.
- `UTE_ADMIN_USERNAME`: initial administrator username.
- `UTE_ADMIN_PASSWORD`: initial administrator password (use a unique, long password).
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

The current app uses SQLite by default. Render's ordinary service filesystem may be ephemeral, so production data can be lost on redeploy/restart unless a persistent disk is correctly configured. Before real users or business data are accepted, migrate to a managed PostgreSQL database, add backups, and test restore procedures.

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
- Add rate limiting, account recovery, email verification, and multi-factor authentication for administrators.
- Review every role and object-level permission, especially messages, applicant records, CVs, and employer data.
- Add privacy notices, retention/deletion processes, and secure document uploads.
- Use PostgreSQL, backups, monitoring, and tested recovery procedures for production.
- Obtain Kenyan legal advice on employment-agency obligations and any proposed fees before launch.
- Integrate a regulated payment provider only after the business model, signed webhooks, idempotency, refunds, reconciliation, and ledger controls have been reviewed.

## Branch policy

Work on `ute-recovery` until checks and review are complete. Do not merge into `main` or deploy to production without an explicit release decision.
