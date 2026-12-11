# UTE Production Readiness Gate

This checklist is intentionally strict. A passing CI run is not production approval.

## Application engineering

- [x] Restore Flask application and core account/job/application routes.
- [x] Hash passwords.
- [x] Require FLASK_SECRET_KEY when RENDER_EXTERNAL_URL is present.
- [x] CSRF validation for state-changing requests.
- [x] POST-only logout.
- [x] Authenticated-session revalidation against the user record.
- [x] Basic input length, email, age, salary, and HTTPS document-link validation.
- [x] Basic login and registration throttling.
- [x] Security headers and no-store for authenticated responses.
- [x] Restrict employer applicant review to the job owner or administrator.
- [x] Restrict accepted-application chat to the two parties.
- [x] Disable payment and legacy salary-split processing.
- [x] Disable business verification and administrator promotion until controls exist.
- [ ] Complete route-by-route security and privacy review.
- [ ] Add automated tests for all error paths, permissions, and validation boundaries.
- [ ] Add email verification, account recovery, and administrator MFA.
- [ ] Replace basic SQLite throttling with a shared production rate limiter (for example Redis), and validate trusted proxy/client-IP handling.
- [ ] Add secure document storage, access-controlled downloads, file type/size checks, malware scanning, retention, and deletion.
- [ ] Add accessibility, browser, mobile, and usability testing.
- [ ] Add dependency vulnerability scanning and independent security testing.

## Data and infrastructure

- [x] Add PostgreSQL connection support and run the same regression suite against a PostgreSQL CI service.
- [ ] Provision managed PostgreSQL for the real environment and configure `DATABASE_URL`.
- [ ] Add a formal versioned schema migration system and test upgrades from the recovered schema before accepting real user data.
- [ ] Use database migrations and test upgrades from the recovered schema.
- [ ] Configure encrypted connections and least-privilege database credentials.
- [ ] Configure automated backups and complete a restore drill.
- [ ] Configure monitoring, error reporting, alerting, and audit-log retention.
- [ ] Confirm HTTPS, secure cookies, trusted proxy configuration, and production headers.
- [ ] Configure production FLASK_SECRET_KEY and unique UTE_ADMIN_* credentials in Render's private environment settings.
- [ ] Verify the administrator bootstrap process and securely store recovery credentials.
- [ ] Add staging deployment and smoke tests before production.
- [ ] Complete operational runbooks, incident response, and account/data support procedures.

## Legal and business

- [ ] Obtain Kenyan legal advice on private employment agency registration/licensing and the Employment Act.
- [ ] Approve privacy notice, terms, retention schedule, data-subject request process, and employer/candidate agreements.
- [ ] Define and disclose a lawful revenue model. Do not deduct employee wages or collect placement fees until legal counsel approves the exact model.
- [ ] Confirm business verification evidence and human review procedure before showing any employer as verified.
- [ ] If payments are later approved, use a regulated provider, signed webhooks, idempotency, reconciliation, refund controls, and a reviewed double-entry ledger.

## Release controls

- [ ] Revoke and rotate every credential exposed in public Git history; change any reused password.
- [ ] Review the draft pull request and obtain an independent code review.
- [ ] Run CI, staging smoke tests, backup restore tests, and security checks against the release candidate.
- [ ] Obtain explicit owner approval before merging or deploying.
- [ ] Keep real payments disabled until legal, provider, and security approvals are complete.
