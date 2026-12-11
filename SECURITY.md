# Security Policy

## Current status

UTE is a recovery and pre-launch application. It is not approved for production use and must not store real applicant, employer, identity, CV, or payment data yet.

## Reporting a vulnerability

Do not publish exploit details, credentials, personal information, or sensitive screenshots in a public issue. Contact the repository owner privately through GitHub's repository security reporting features. Include the affected route or file, impact, and safe reproduction steps. Do not access or modify another person's data while investigating.

## Current safeguards

- Passwords are stored using Werkzeug's password hashing functions.
- State-changing requests require a session CSRF token.
- Authenticated responses are marked no-store.
- Security headers are applied, with HSTS enabled in the production environment.
- Sign-in and registration attempts have basic SQLite-backed throttling.
- Role and object ownership checks protect employer applicant views and accepted-application chat.
- Payments and legacy salary-split processing are disabled.

## Known limitations — do not launch until resolved

- Database-backed throttling shares counts when app instances use the same PostgreSQL database, but relies on `REMOTE_ADDR`; validate trusted proxy/client-IP handling and consider atomic Redis-backed limits.
- There is no email verification, account recovery, or administrator MFA.
- There is no secure CV/document upload and malware-scanning pipeline.
- Production database migration, backups, restore tests, monitoring, and incident response are not complete.
- Full privacy, access-control, dependency, and penetration testing remain outstanding.
- Credentials committed in old public Git history must be revoked or rotated. Removing them from current files does not make them safe.
- Business verification is intentionally disabled until a documented evidence and review workflow exists.
- Payments, salary deductions, employer rebates, and placement-fee collection are not enabled.

## Secret handling

Use unique secrets in the hosting provider's private environment settings. Never place secrets in source code, issue comments, logs, screenshots, or commits. Rotate any secret that may have appeared in Git history.
