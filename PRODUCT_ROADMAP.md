# UTE Product Roadmap

UTE (Unemployment to Employment) is intended to help people move from discovering work to demonstrating skills, interviewing, being hired, and progressing in employment. Serve Kenyan job seekers and employers first, then expand carefully.

This is a product plan, not a claim that every item is implemented. Feature status must be verified in code and tests before it is advertised.

## Product principles

1. Candidate-first: ordinary job applications should remain free for candidates.
2. Trust before scale: verified employers, clear job terms, fraud reporting, and transparent moderation.
3. Human control: AI may explain, recommend, and assist; people make consequential hiring, account, payment, and moderation decisions.
4. Privacy by design: collect only what is needed, restrict access, and define retention and deletion.
5. Mobile-first and low-bandwidth: fast pages, accessible forms, and graceful use on modest devices and connections.
6. Kenya-first: KES, counties, local job types, relevant skills pathways, and applicable Kenyan law.
7. Evidence before launch: tested workflows, backups, incident response, and independent security review.

## Current recovery-branch foundation

- Candidate and employer accounts, profiles, job posting, applications, and applicant review.
- Private messaging for accepted applications.
- Basic administrator dashboard and human-review security signals.
- CSRF protection, password hashing, login throttling, security headers, and SQLite/PostgreSQL support.
- Candidate saved-job shortlist.
- Candidate application-status page.
- Job discovery filters for keyword/title, location, required skill, structured employment type, structured work arrangement, and salary range.
- Versioned terms acceptance recorded at account creation; the account terms remain interim and require Kenyan legal review.
- Forwarded client IP headers are used only when the immediate peer matches explicitly configured trusted-proxy CIDRs.
- Employer recruitment centre with vacancy-level applicant counts and pipeline stages.
- Employer controls to pause, close and reopen their own vacancies, with permission checks and audit events.
- Employer-controlled applicant status progression with audit events and closed-stage protection.

## Phase 1 — Core job marketplace

### Job seekers
- Expand search by employer, experience, and posting date; structured contract type and work arrangement filters are now available.
- Save jobs and manage a personal shortlist.
- Track every application and receive clear status explanations.
- Build a structured CV/profile with education, experience, skills, certifications, portfolio links, references, and work preferences.
- Download a candidate-controlled CV and choose what profile information employers can see.
- Create job alerts after email/SMS delivery and consent are implemented.
- Report suspicious vacancies and block unwanted contact.

### Employers
- Public company pages with logo, industry, location, website, description, and verification status.
- Structured job descriptions: responsibilities, essential/nice-to-have skills, salary range, location, contract, hours, deadline, and application steps.
- Employer job dashboard to draft, preview, publish, pause, close, and renew vacancies.
- Applicant pipeline: new, reviewing, shortlisted, assessment, interview, offer, hired, and declined.
- Private recruiter notes, interview scorecards, and team permissions.
- Clear candidate communications and reasoned status updates.

### Marketplace trust
- Employer identity and business verification with evidence, expiry, reviewer identity, and audit history.
- Candidate and employer reporting, moderation queues, duplicate/scam signals, and appeal process.
- Job expiry and stale-vacancy checks.
- Transparent salary and fee disclosures; no candidate-paid application fees.

## Phase 2 — Hiring workflow and career tools

- Interview scheduling with time-zone support, confirmations, reminders, rescheduling, and cancellation.
- Interview kits, structured scorecards, and feedback.
- Optional video-interview integrations only after privacy and consent review.
- Skills assessments with clear rubrics and accommodations.
- Offer workflow, secure offer documents, and candidate acceptance/decline.
- Onboarding checklist and post-placement check-ins.
- Candidate CV builder, tailored CV versions, cover-letter assistant, and interview practice.
- Career library: CV guidance, interview preparation, skills pathways, apprenticeships, internships, and entry-level guidance.
- Employer talent pools and candidate-consented discovery.

## Phase 3 — Matching and UTE intelligence

- Explainable skills matching that shows why a role is recommended and which skills are missing.
- Candidate-controlled recommendations and employer search filters.
- Job-description quality assistant and duplicate/scam review signals.
- Resume extraction only with consent, secure processing, and correction controls.
- Labor-market insights using aggregated, privacy-protected data.
- AI assistance must be tested for bias and accessibility; it must not autonomously reject candidates, ban accounts, change administrator permissions, or make final hiring decisions.

## Phase 4 — Ecosystem and scale

- Email and SMS notifications with opt-in, opt-out, delivery logs, and quiet hours.
- Integrations with calendars, learning providers, assessments, and approved job-distribution partners.
- Referral workflows and verified training/provider directories.
- Employer analytics: time-to-hire, funnel conversion, job performance, and source quality.
- Candidate analytics: application history, skill development, and interview outcomes.
- Progressive web app, multilingual support, accessibility testing, and low-bandwidth optimization.
- Public API and partner integrations with scoped tokens, rate limits, and audit trails.

## Phase 5 — Payments and employment services (locked)

Potential services may include employer subscriptions, premium employer tools, recruitment service fees, payroll/placement administration, or other business models. Nothing in this section is active or approved.

Before enabling any money movement:
- Obtain Kenyan legal advice on employment-agency licensing, fee restrictions, tax, consumer protection, and data-protection obligations.
- Define who pays, what service is provided, refund rules, disputes, and transparent pricing.
- Use a regulated payment provider, signed webhooks, idempotency, reconciliation, immutable double-entry ledger, least-privilege access, and independent review.
- Separate available, pending, reserved, and withdrawable balances.
- Add withdrawal approvals, transaction limits, alerts, and tested recovery.
- Never store payment credentials or card data directly.

## Release gates — required before real users rely on UTE

1. Confirm the exact deployed branch and commit; keep test and production databases separate.
2. Complete MFA, account recovery, email verification, trusted proxy configuration, and secret-history review/rotation.
3. Add private CV/document storage with malware scanning, strict authorization, size/type validation, retention, and deletion.
4. Add versioned database migrations, automated backups, restore drills, monitoring, and incident response.
5. Complete Kenyan privacy, employment-agency, and consumer-law review.
6. Conduct accessibility, mobile, performance, and end-to-end workflow testing.
7. Obtain an independent security review and resolve critical/high findings.
8. Run a limited pilot with support and measurable placement outcomes before broad launch.

## Success measures

Measure real outcomes rather than page views alone: verified active employers, legitimate vacancies, completed candidate profiles, qualified applications, interview invitations, offers, confirmed placements, time-to-hire, candidate satisfaction, employer retention, scam reports resolved, and cost per successful placement.
