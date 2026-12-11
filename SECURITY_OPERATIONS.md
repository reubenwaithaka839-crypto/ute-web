# UTE security, quality and fraud-monitoring operations

## Current monitoring foundation

UTE exposes a minimal `GET /healthz` readiness endpoint. It runs a database query and returns only `{"status":"ok"}` with HTTP 200 or `{"status":"unavailable"}` with HTTP 503; it does not expose connection details. Configure an external uptime monitor or the Render health-check path to use `/healthz` after the recovery service has been smoke-tested. UTE also uses GitHub Actions for automated application tests. The separate `UTE security audit` workflow adds scheduled and change-triggered checks using:

- **Bandit** to identify potentially risky Python code patterns in the application source.
- **pip-audit** to check the complete development dependency set (which includes runtime requirements) against known vulnerability advisories.
- **GitHub Actions artifacts** to retain machine-readable scan reports for 14 days.

The workflow fails when either scanner reports findings and still uploads its JSON reports for triage. A first scan identified a medium-confidence Bandit warning for the local development server binding and two advisory entries for pytest 8.4.2. The development server now binds to loopback by default, pytest has been moved out of production requirements and pinned to the reported fixed release floor (9.0.3), and the next scan will verify the changes. Do not interpret a passing scan as proof that no vulnerabilities exist.

## Admin command-centre status

The Admin Command Centre currently displays database-backed account, employment, transaction and application security-log information. It shows three narrow review signals: (1) five or more failed sign-in attempts from one reported network address in a rolling 15-minute window; (2) exact active job title, description and location matches across at least two employer accounts; and (3) four or more active job listings created by one employer account in a rolling hour. Shared networks, recruitment agencies, bulk hiring and shared templates can trigger these signals; none is proof of fraud and none triggers automatic enforcement. The application currently reads the remote address from the request environment; behind Render or another reverse proxy this may be a proxy address rather than the end user's address. Validate trusted proxy configuration before relying on IP-based thresholds or treating the address as attribution. Profile updates and successful job-post creation also produce audit events containing the changed profile field names or a generic event description, not profile contents or job text. The administrator command centre now includes an admin-only system alert inbox backed by a dedicated `system_alerts` table. The first persisted alerts are generated when one reported network address reaches five failed sign-in attempts in 15 minutes, and when an unhandled application server error is recorded (deduplicated by endpoint and five-minute time bucket). Alert evidence is minimized; raw exception messages, credentials, request bodies and CV contents are not stored. The inbox is visible only through the existing `@admin_required` command-centre route. The Intelligence section is still not a connected AI feed: no external AI model, live CI-result ingestion or comprehensive intrusion-detection service is installed.

The following capabilities are **not yet active**:

- AI code review or AI-generated remediation; the current persisted alert rules are deterministic, not AI.
- Runtime application performance monitoring and comprehensive error aggregation; only unhandled server-error alerts are currently persisted.
- Dedicated intrusion detection or external alert delivery.
- Fraud scoring for employers, jobs or accounts.
- Runtime detection of successful account takeover or activity outside the application request logs.
- Automated sanctions or account restrictions.

Do not describe these as active until the relevant data pipeline, alerting, access controls and tests exist.

## Safe implementation sequence

1. **Collect trustworthy signals:** structured authentication events, application errors, deployment results and security scan findings. Avoid recording passwords, session cookies, CV contents, access tokens or unnecessary personal data.
2. **Protect the event pipeline:** restrict ingestion to authenticated services, validate event schemas, rate-limit submissions, prevent log injection, and restrict dashboard access to authorized administrators.
3. **Add deterministic detection first:** repeated failed logins produce a reviewable signal (five or more failures from one reported network address in 15 minutes); exact active job title, description (at least 120 characters) and location matches across at least two employer accounts are flagged; and four or more active jobs posted by one employer within an hour are flagged as a possible posting burst. Profile changes and successful job-post creation are also recorded in the audit log using field names or generic event descriptions only. These signals are limited leads, not proof, and do not trigger enforcement. Shared templates, recruitment agencies, bulk hiring and shared networks can create false positives.
4. **Add AI-assisted summaries only after signal quality is established:** provide minimized, redacted evidence; require the model to distinguish facts from hypotheses and cite the event IDs it used.
5. **Keep human approval:** never let a model alone delete accounts, reject candidates, ban employers, change permissions, move money or deploy code.
6. **Add monitoring and alert delivery:** operational metrics, error tracking, uptime checks and notifications should be tested, monitored and documented.
7. **Test false positives and appeals:** users need a route to challenge mistaken fraud flags. Detection thresholds should be measured before enforcement is considered.

## Security response principles

- Treat a fraud signal as a lead, not proof.
- Do not trust forwarded client-IP headers unless the proxy chain is explicitly configured and restricted to known trusted proxies.
- Preserve relevant audit evidence and limit who can view it.
- Do not expose CVs, identity documents or credentials to third-party AI services without an approved privacy and security design.
- Require owner or designated human approval for sensitive administrative actions.
- Keep payment functionality disabled until legal, accounting, provider and reconciliation safeguards are independently reviewed.
- Review scan findings promptly; update dependencies deliberately and run the full SQLite and PostgreSQL test suite after changes.

## Known limitations

A source-code scanner cannot detect every vulnerability. Dependency auditing cannot establish that the application is configured safely. Database audit logs are not a substitute for a security information and event management system, runtime detection, backups, incident response or an independent penetration test.
