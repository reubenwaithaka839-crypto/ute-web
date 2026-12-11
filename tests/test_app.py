import os
import tempfile
from pathlib import Path
import sys
import re

import pytest
from werkzeug.security import generate_password_hash

_TEST_DB = str(Path(tempfile.gettempdir()) / f"ute-test-{os.getpid()}.db")
os.environ["DB_PATH"] = _TEST_DB
os.environ["FLASK_SECRET_KEY"] = "test-secret-key-not-for-production"
os.environ["UTE_ADMIN_USERNAME"] = "test-admin"
os.environ["UTE_ADMIN_PASSWORD"] = "test-admin-password-long"

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as ute_app


@pytest.fixture(autouse=True)
def clean_database():
    if ute_app.DATABASE_URL:
        with ute_app.database() as db:
            db.execute(
                "TRUNCATE TABLE messages, transactions, applications, jobs, users, security_logs, auth_attempts, system_alerts RESTART IDENTITY CASCADE"
            )
        ute_app.init_db()
    else:
        try:
            os.remove(_TEST_DB)
        except FileNotFoundError:
            pass
        ute_app.init_db()
    ute_app.app.config.update(TESTING=True, SECRET_KEY="test-secret")
    yield


@pytest.fixture
def client():
    return ute_app.app.test_client()


def add_user(username, role, password="test-password-long", is_admin=0):
    with ute_app.database() as db:
        db.execute(
            """INSERT INTO users(username,email,passcode,role,is_admin)
            VALUES(?,?,?,?,?)""",
            (username, f"{username}@example.test",
             generate_password_hash(password), role, is_admin),
        )


def csrf_token(client):
    with client.session_transaction() as session:
        token = session.get("_csrf_token")
    if not token:
        client.get("/login")
        with client.session_transaction() as session:
            token = session.get("_csrf_token")
    return token


def post_form(client, path, data=None):
    payload = dict(data or {})
    payload["csrf_token"] = csrf_token(client)
    return client.post(path, data=payload)


def login(client, username, password="test-password-long"):
    client.get("/login")
    return post_form(client, "/login", {"username": username, "password": password})


def test_health_check_confirms_database_readiness(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_health_check_hides_database_failure_details(client, monkeypatch):
    def unavailable_database():
        raise RuntimeError("sensitive database connection details")

    monkeypatch.setattr(ute_app, "database", unavailable_database)
    response = client.get("/healthz")
    assert response.status_code == 503
    assert response.get_json() == {"status": "unavailable"}
    assert b"sensitive database connection details" not in response.data


def test_home_and_terms_pages_render(client):
    assert client.get("/").status_code == 200
    assert client.get("/terms").status_code == 200
    assert client.post("/logout").status_code == 400


def test_registration_hashes_password_and_login_works(client):
    with client.session_transaction() as session:
        session["terms_accepted_version"] = ute_app.TERMS_VERSION
    response = post_form(client, "/register", {
        "username": "new-seeker",
        "email": "seeker@example.test",
        "contacts": "0700000000",
        "password": "a-long-test-password",
        "role": "employee",
    })
    assert response.status_code == 302
    with ute_app.database() as db:
        user = db.execute(
            "SELECT passcode FROM users WHERE username=?",
            ("new-seeker",),
        ).fetchone()
    assert user is not None
    assert user["passcode"] != "a-long-test-password"
    assert login(client, "new-seeker", "a-long-test-password").status_code == 302
    assert client.get("/dashboard").status_code == 200


def test_login_accepts_email_address_case_insensitively(client):
    add_user("email-login-user", "employee", password="test-password-long")
    response = login(client, "EMAIL-LOGIN-USER@EXAMPLE.TEST", "test-password-long")
    assert response.status_code == 302
    assert client.get("/dashboard").status_code == 200


def test_employer_can_post_job_and_employee_cannot(client):
    add_user("employer-one", "employer")
    login(client, "employer-one")
    response = post_form(client, "/post_job", {
        "title": "Junior Python Developer",
        "description": "Entry-level role",
        "salary": "45000",
        "location": "Nairobi",
        "skills_required": "Python, Flask",
    })
    assert response.status_code == 302
    with ute_app.database() as db:
        job = db.execute(
            "SELECT title FROM jobs WHERE poster=?",
            ("employer-one",),
        ).fetchone()
    assert job["title"] == "Junior Python Developer"
    with ute_app.database() as db:
        event = db.execute(
            "SELECT action,details FROM security_logs WHERE username=? ORDER BY id DESC LIMIT 1",
            ("employer-one",),
        ).fetchone()
    assert event["action"] == "JOB_POSTED"
    assert event["details"] == "New job listing created"

    post_form(client, "/logout")
    add_user("job-seeker", "employee")
    login(client, "job-seeker")
    assert client.get("/post_job").status_code == 403


def test_employee_can_apply_once(client):
    add_user("employer-two", "employer")
    with ute_app.database() as db:
        db.execute(
            "INSERT INTO jobs(title,poster,status) VALUES(?,?,?)",
            ("QA Tester", "employer-two", "active"),
        )
        job_id = db.execute("SELECT id FROM jobs").fetchone()["id"]
    add_user("applicant-one", "employee")
    login(client, "applicant-one")
    assert client.get(f"/apply/{job_id}").status_code == 200
    response = post_form(client, f"/apply/{job_id}", {
        "full_name": "Test Applicant",
        "age": "24",
        "phone": "0700000000",
        "email": "applicant@example.test",
        "skills": "Testing, Python",
    })
    assert response.status_code == 302
    duplicate = post_form(client, f"/apply/{job_id}", {
        "full_name": "Test Applicant",
        "age": "24",
        "phone": "0700000000",
        "email": "applicant@example.test",
        "skills": "Testing, Python",
    })
    assert duplicate.status_code == 302
    with ute_app.database() as db:
        count = db.execute(
            "SELECT COUNT(*) AS n FROM applications WHERE applicant_username=?",
            ("applicant-one",),
        ).fetchone()["n"]
    assert count == 1


def test_admin_area_is_restricted_and_admin_can_open_it(client):
    add_user("ordinary-user", "employee")
    login(client, "ordinary-user")
    assert client.get("/admin_chamber").status_code == 403
    post_form(client, "/logout")
    login(client, "test-admin", "test-admin-password-long")
    admin_page = client.get("/admin_chamber")
    assert admin_page.status_code == 200
    assert b"UTE intelligence & quality" in admin_page.data
    assert b"Fraud signal review" in admin_page.data
    assert b"NOT ACTIVE" in admin_page.data
    assert b"Security centre" in admin_page.data



def test_system_alerts_are_visible_only_to_admin_accounts(client):
    ute_app.create_system_alert(
        "test-server-error-1", "SYSTEM", "HIGH",
        "Application server error",
        "An unhandled server error occurred.",
        "Endpoint: test_endpoint",
    )
    add_user("ordinary-alert-viewer", "employee")
    login(client, "ordinary-alert-viewer")
    assert client.get("/admin_chamber").status_code == 403
    post_form(client, "/logout")
    add_user("alert-admin", "admin", is_admin=1)
    login(client, "alert-admin")
    response = client.get("/admin_chamber")
    assert response.status_code == 200
    assert b"Admin-only system alert inbox" in response.data
    assert b"Application server error" in response.data
    assert b"Endpoint: test_endpoint" in response.data


def test_failed_login_threshold_creates_admin_system_alert(client):
    client.environ_base["REMOTE_ADDR"] = "198.51.100.31"
    for _ in range(5):
        assert login(client, "unknown-alert-target", "incorrect-password").status_code == 302
    with ute_app.database() as db:
        alert = db.execute(
            "SELECT category,severity,title FROM system_alerts"
        ).fetchone()
    assert alert is not None
    assert alert["category"] == "SECURITY"
    assert alert["severity"] == "HIGH"
    assert alert["title"] == "Repeated sign-in failures"


def test_admin_sees_repeated_failed_login_signal(client):
    client.environ_base["REMOTE_ADDR"] = "198.51.100.24"
    for _ in range(5):
        response = login(client, "unknown-target", "incorrect-password")
        assert response.status_code == 302

    # Sign in from a separate test address so the first address's rate limit
    # does not prevent the administrator from reviewing the signal.
    client.environ_base["REMOTE_ADDR"] = "203.0.113.10"
    login(client, "test-admin", "test-admin-password-long")
    response = client.get("/admin_chamber")
    assert response.status_code == 200
    assert b"Repeated sign-in failure signals" in response.data
    assert b"198.51.100.24" in response.data
    assert b"5" in response.data


def test_admin_sees_exact_job_content_reused_across_employers(client):
    add_user("employer-a", "employer")
    add_user("employer-b", "employer")
    repeated_description = (
        "This is a detailed vacancy description shared across accounts. "
        "Applicants should demonstrate the required experience, communicate clearly, "
        "and provide a complete application with relevant qualifications and skills."
    )
    same_employer_description = (
        "A separate vacancy description that is repeated by only one employer account. "
        "It is intentionally included to verify that same-employer reposts are not shown "
        "by the cross-employer review rule."
    )
    with ute_app.database() as db:
        db.execute(
            """INSERT INTO jobs(title,description,poster,status,location)
            VALUES(?,?,?,?,?)""",
            ("Customer Support Associate", repeated_description, "employer-a", "active", "Nairobi"),
        )
        db.execute(
            """INSERT INTO jobs(title,description,poster,status,location)
            VALUES(?,?,?,?,?)""",
            ("Customer Support Associate", repeated_description, "employer-b", "active", "Nairobi"),
        )
        for _ in range(2):
            db.execute(
                """INSERT INTO jobs(title,description,poster,status,location)
                VALUES(?,?,?,?,?)""",
                ("Same-company repost", same_employer_description, "employer-a", "active", "Mombasa"),
            )

    login(client, "test-admin", "test-admin-password-long")
    response = client.get("/admin_chamber")
    assert response.status_code == 200
    assert b"Repeated job content across employers" in response.data
    assert b"Customer Support Associate" in response.data
    assert b"Same-company repost" not in response.data
    assert b"HUMAN REVIEW" in response.data


def test_admin_sees_employer_posting_burst(client):
    add_user("high-volume-employer", "employer")
    with ute_app.database() as db:
        for index in range(4):
            db.execute(
                """INSERT INTO jobs(title,description,poster,status,location)
                VALUES(?,?,?,?,?)""",
                (f"Distinct vacancy {index}", "A different role description.", "high-volume-employer", "active", "Nairobi"),
            )
    login(client, "test-admin", "test-admin-password-long")
    response = client.get("/admin_chamber")
    assert response.status_code == 200
    assert b"Employer posting bursts" in response.data
    assert b"high-volume-employer" in response.data
    assert b"4" in response.data
    assert b"HUMAN REVIEW" in response.data


def test_profile_change_audit_log_records_field_names_not_values(client):
    add_user("profile-owner", "employee")
    login(client, "profile-owner")
    response = post_form(client, "/profile", {
        "location": "Nairobi",
        "bio_or_company": "Private profile description",
        "skills": "Python, Flask",
    })
    assert response.status_code == 302
    with ute_app.database() as db:
        event = db.execute(
            "SELECT action,details FROM security_logs WHERE username=? ORDER BY id DESC LIMIT 1",
            ("profile-owner",),
        ).fetchone()
    assert event["action"] == "PROFILE_UPDATED"
    assert event["details"] == "location,bio_or_company,skills"
    assert "Private profile description" not in event["details"]


def test_employer_can_review_applicants_and_chat_is_private(client):
    add_user("hiring-company", "employer")
    add_user("candidate-one", "employee")
    add_user("unrelated-user", "employee")
    with ute_app.database() as db:
        db.execute(
            "INSERT INTO jobs(title,poster,status) VALUES(?,?,?)",
            ("Support Analyst", "hiring-company", "active"),
        )
        job_id = db.execute("SELECT id FROM jobs").fetchone()["id"]
        db.execute(
            """INSERT INTO applications(job_id,applicant_username,full_name,status)
            VALUES(?,?,?,?)""",
            (job_id, "candidate-one", "Candidate One", "Pending"),
        )
        application_id = db.execute("SELECT id FROM applications").fetchone()["id"]

    login(client, "hiring-company")
    assert client.get(f"/view_applicants/{job_id}").status_code == 200
    response = post_form(client, f"/handle_applicant/{application_id}/accept")
    assert response.status_code == 302
    assert client.get(f"/chat/app-{application_id}").status_code == 200
    post_form(client, f"/chat/app-{application_id}", {"message": "Hello candidate"})

    post_form(client, "/logout")
    login(client, "candidate-one")
    assert client.get(f"/chat/app-{application_id}").status_code == 200

    post_form(client, "/logout")
    login(client, "unrelated-user")
    assert client.get(f"/chat/app-{application_id}").status_code == 403


def test_login_rate_limit_blocks_repeated_failures(client):
    for _ in range(5):
        response = login(client, "unknown-account", "incorrect-password")
        assert response.status_code == 302
    blocked = login(client, "unknown-account", "incorrect-password")
    assert blocked.status_code == 429


def test_state_changing_requests_require_csrf(client):
    with client.session_transaction() as session:
        session["terms_accepted_version"] = ute_app.TERMS_VERSION
    response = client.post("/register", data={
        "username": "no-token",
        "email": "no-token@example.test",
        "password": "a-long-password-for-test",
        "role": "employee",
    })
    assert response.status_code == 400


def test_deleted_account_session_is_invalidated(client):
    add_user("temporary-user", "employee")
    login(client, "temporary-user")
    with ute_app.database() as db:
        db.execute("DELETE FROM users WHERE username=?", ("temporary-user",))
    response = client.get("/dashboard")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_security_headers_are_present(client):
    response = client.get("/")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_non_finite_job_salary_is_rejected(client):
    add_user("salary-employer", "employer")
    login(client, "salary-employer")
    response = post_form(client, "/post_job", {
        "title": "Invalid salary test",
        "salary": "nan",
    })
    assert response.status_code == 302
    with ute_app.database() as db:
        count = db.execute(
            "SELECT COUNT(*) AS n FROM jobs WHERE title=?",
            ("Invalid salary test",),
        ).fetchone()["n"]
    assert count == 0


def test_unverified_business_cannot_be_marked_verified_yet(client):
    add_user("pending-business", "employer")
    login(client, "test-admin", "test-admin-password-long")
    with ute_app.database() as db:
        user_id = db.execute(
            "SELECT id FROM users WHERE username=?",
            ("pending-business",),
        ).fetchone()["id"]
    response = post_form(client, f"/admin/verify_business/{user_id}")
    assert response.status_code == 302
    with ute_app.database() as db:
        verified = db.execute(
            "SELECT is_verified_business FROM users WHERE id=?",
            (user_id,),
        ).fetchone()["is_verified_business"]
    assert verified == 0


def test_profile_update_preserves_and_updates_skills(client):
    add_user("profile-user", "employee")
    login(client, "profile-user")
    response = post_form(client, "/profile", {
        "location": "Nairobi",
        "bio_or_company": "Early-career developer",
        "skills": "Python, SQL",
    })
    assert response.status_code == 302
    with ute_app.database() as db:
        user = db.execute(
            "SELECT location, skills FROM users WHERE username=?",
            ("profile-user",),
        ).fetchone()
    assert user["location"] == "Nairobi"
    assert user["skills"] == "Python, SQL"


def test_all_template_post_forms_have_csrf_and_logout_is_not_a_link():
    template_dir = Path(__file__).resolve().parents[1] / "templates"
    for template_path in template_dir.glob("*.html"):
        content = template_path.read_text(encoding="utf-8")
        for match in re.finditer(r"<form\b[^>]*>", content, re.IGNORECASE):
            opening = match.group(0)
            if re.search(r'method\s*=\s*"POST"', opening, re.IGNORECASE):
                closing = content.find("</form>", match.end())
                assert closing != -1, f"Unclosed POST form in {template_path.name}"
                form_body = content[match.end():closing]
                assert 'name="csrf_token"' in form_body, f"Missing CSRF token in {template_path.name}"
        assert not re.search(r'href="[^"]*/logout', content, re.IGNORECASE), (
            f"Logout must not be a GET link in {template_path.name}"
        )


def test_candidate_can_save_and_remove_jobs(client):
    add_user("shortlist-user", "employee")
    with ute_app.database() as db:
        db.execute(
            "INSERT INTO jobs(title,poster,status,location) VALUES(?,?,?,?)",
            ("Saved opportunity", "company-one", "active", "Nairobi"),
        )
        job_id = db.execute("SELECT id FROM jobs WHERE title=?", ("Saved opportunity",)).fetchone()["id"]
    login(client, "shortlist-user")
    response = post_form(client, f"/save_job/{job_id}")
    assert response.status_code == 302
    saved = client.get("/saved_jobs")
    assert saved.status_code == 200
    assert b"Saved opportunity" in saved.data
    post_form(client, f"/unsave_job/{job_id}")
    assert b"Saved opportunity" not in client.get("/saved_jobs").data


def test_candidate_can_track_own_applications_only(client):
    add_user("tracking-employer", "employer")
    add_user("tracking-candidate", "employee")
    add_user("other-candidate", "employee")
    with ute_app.database() as db:
        db.execute("INSERT INTO jobs(title,poster,status) VALUES(?,?,?)",
                   ("Application tracking role", "tracking-employer", "active"))
        job_id = db.execute("SELECT id FROM jobs WHERE title=?",
                            ("Application tracking role",)).fetchone()["id"]
        db.execute("INSERT INTO applications(job_id,applicant_username,full_name,status) VALUES(?,?,?,?)",
                   (job_id, "tracking-candidate", "Tracking Candidate", "Pending"))
    login(client, "tracking-candidate")
    response = client.get("/my_applications")
    assert response.status_code == 200
    assert b"Application tracking role" in response.data
    assert b"Pending" in response.data
    post_form(client, "/logout")
    login(client, "other-candidate")
    assert b"Application tracking role" not in client.get("/my_applications").data


def test_job_search_filters_by_title_location_skill_and_salary(client):
    add_user("search-employer", "employer")
    with ute_app.database() as db:
        db.execute(
            """INSERT INTO jobs(title,description,salary,poster,status,location,skills_required)
            VALUES(?,?,?,?,?,?,?)""",
            ("Python Developer", "Remote full-time role", 65000,
             "search-employer", "active", "Nairobi", "Python, Flask"),
        )
        db.execute(
            """INSERT INTO jobs(title,description,salary,poster,status,location,skills_required)
            VALUES(?,?,?,?,?,?,?)""",
            ("Sales Associate", "On-site role", 30000,
             "search-employer", "active", "Mombasa", "Sales"),
        )
    add_user("search-candidate", "employee")
    login(client, "search-candidate")
    response = client.get("/jobs?q=Python&location=Nairobi&skill=Flask&min_salary=50000&max_salary=80000")
    assert response.status_code == 200
    assert b"Python Developer" in response.data
    assert b"Sales Associate" not in response.data


def test_job_search_rejects_invalid_salary_ranges(client):
    add_user("salary-search-candidate", "employee")
    login(client, "salary-search-candidate")
    response = client.get("/jobs?min_salary=90000&max_salary=10000")
    assert response.status_code == 302
    response = client.get("/jobs?min_salary=nan")
    assert response.status_code == 302


def test_employer_recruitment_centre_shows_only_own_vacancies(client):
    add_user("pipeline-employer", "employer")
    add_user("other-pipeline-employer", "employer")
    with ute_app.database() as db:
        db.execute("INSERT INTO jobs(title,poster,status) VALUES(?,?,?)",
                   ("My recruitment role", "pipeline-employer", "active"))
        db.execute("INSERT INTO jobs(title,poster,status) VALUES(?,?,?)",
                   ("Another company's role", "other-pipeline-employer", "active"))
        job_id = db.execute("SELECT id FROM jobs WHERE title=?",
                            ("My recruitment role",)).fetchone()["id"]
        db.execute("INSERT INTO applications(job_id,applicant_username,full_name,status) VALUES(?,?,?,?)",
                   (job_id, "candidate-a", "Candidate A", "Pending"))
    login(client, "pipeline-employer")
    response = client.get("/employer/recruitment")
    assert response.status_code == 200
    assert b"My recruitment role" in response.data
    assert b"Another company's role" not in response.data
    assert b"1" in response.data
    post_form(client, "/logout")
    add_user("pipeline-candidate", "employee")
    login(client, "pipeline-candidate")
    assert client.get("/employer/recruitment").status_code == 403


def test_employer_can_move_applicant_through_hiring_pipeline(client):
    add_user("pipeline-owner", "employer")
    add_user("pipeline-applicant", "employee")
    with ute_app.database() as db:
        db.execute("INSERT INTO jobs(title,poster,status) VALUES(?,?,?)",
                   ("Pipeline QA role", "pipeline-owner", "active"))
        job_id = db.execute("SELECT id FROM jobs WHERE title=?",
                            ("Pipeline QA role",)).fetchone()["id"]
        db.execute("INSERT INTO applications(job_id,applicant_username,full_name,status) VALUES(?,?,?,?)",
                   (job_id, "pipeline-applicant", "Pipeline Applicant", "Pending"))
        application_id = db.execute("SELECT id FROM applications WHERE job_id=?",
                                     (job_id,)).fetchone()["id"]
    login(client, "pipeline-owner")
    assert post_form(client, f"/handle_applicant/{application_id}/review").status_code == 302
    with ute_app.database() as db:
        status = db.execute("SELECT status FROM applications WHERE id=?",
                            (application_id,)).fetchone()["status"]
    assert status == "Reviewing"
    post_form(client, f"/handle_applicant/{application_id}/shortlist")
    post_form(client, f"/handle_applicant/{application_id}/interview")
    post_form(client, f"/handle_applicant/{application_id}/offer")
    post_form(client, f"/handle_applicant/{application_id}/hire")
    with ute_app.database() as db:
        status = db.execute("SELECT status FROM applications WHERE id=?",
                            (application_id,)).fetchone()["status"]
    assert status == "Hired"


def test_hired_applicant_keeps_private_chat_and_closed_stage_is_locked(client):
    add_user("hiring-pipeline-employer", "employer")
    add_user("hiring-pipeline-candidate", "employee")
    with ute_app.database() as db:
        db.execute("INSERT INTO jobs(title,poster,status) VALUES(?,?,?)",
                   ("Hired candidate role", "hiring-pipeline-employer", "active"))
        job_id = db.execute("SELECT id FROM jobs WHERE title=?",
                            ("Hired candidate role",)).fetchone()["id"]
        db.execute("INSERT INTO applications(job_id,applicant_username,full_name,status) VALUES(?,?,?,?)",
                   (job_id, "hiring-pipeline-candidate", "Hired Candidate", "Hired"))
        application_id = db.execute("SELECT id FROM applications WHERE job_id=?",
                                     (job_id,)).fetchone()["id"]
    login(client, "hiring-pipeline-candidate")
    assert client.get(f"/chat/app-{application_id}").status_code == 200
    post_form(client, "/logout")
    login(client, "hiring-pipeline-employer")
    response = post_form(client, f"/handle_applicant/{application_id}/reject")
    assert response.status_code == 302
    with ute_app.database() as db:
        status = db.execute("SELECT status FROM applications WHERE id=?",
                            (application_id,)).fetchone()["status"]
    assert status == "Hired"


def test_employer_can_pause_close_and_reopen_own_vacancy(client):
    add_user("vacancy-owner", "employer")
    with ute_app.database() as db:
        db.execute("INSERT INTO jobs(title,poster,status) VALUES(?,?,?)",
                   ("Manageable vacancy", "vacancy-owner", "active"))
        job_id = db.execute("SELECT id FROM jobs WHERE title=?",
                            ("Manageable vacancy",)).fetchone()["id"]
    login(client, "vacancy-owner")
    assert post_form(client, f"/employer/jobs/{job_id}/pause").status_code == 302
    with ute_app.database() as db:
        status = db.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()["status"]
    assert status == "paused"
    post_form(client, f"/employer/jobs/{job_id}/close")
    with ute_app.database() as db:
        status = db.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()["status"]
    assert status == "closed"
    post_form(client, f"/employer/jobs/{job_id}/reopen")
    with ute_app.database() as db:
        status = db.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()["status"]
    assert status == "active"


def test_employer_cannot_change_another_employers_vacancy(client):
    add_user("vacancy-owner-one", "employer")
    add_user("vacancy-owner-two", "employer")
    with ute_app.database() as db:
        db.execute("INSERT INTO jobs(title,poster,status) VALUES(?,?,?)",
                   ("Protected vacancy", "vacancy-owner-one", "active"))
        job_id = db.execute("SELECT id FROM jobs WHERE title=?",
                            ("Protected vacancy",)).fetchone()["id"]
    login(client, "vacancy-owner-two")
    response = post_form(client, f"/employer/jobs/{job_id}/close")
    assert response.status_code == 403
    with ute_app.database() as db:
        status = db.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()["status"]
    assert status == "active"

def test_forwarded_client_ip_is_ignored_from_untrusted_peer(client, monkeypatch):
    monkeypatch.setattr(ute_app, "TRUSTED_PROXY_NETWORKS", (
        __import__("ipaddress").ip_network("10.0.0.0/8"),
    ))
    client.environ_base["REMOTE_ADDR"] = "198.51.100.20"
    client.environ_base["HTTP_X_FORWARDED_FOR"] = "203.0.113.99"
    response = client.get("/healthz")
    assert response.status_code == 200
    with ute_app.app.test_request_context(
        "/healthz", environ_base={
            "REMOTE_ADDR": "198.51.100.20",
            "HTTP_X_FORWARDED_FOR": "203.0.113.99",
        }
    ):
        assert ute_app.request_ip() == "198.51.100.20"


def test_forwarded_client_ip_is_resolved_through_trusted_proxy_chain(client, monkeypatch):
    ipaddress = __import__("ipaddress")
    monkeypatch.setattr(ute_app, "TRUSTED_PROXY_NETWORKS", (
        ipaddress.ip_network("10.0.0.0/8"),
        ipaddress.ip_network("192.0.2.0/24"),
    ))
    with ute_app.app.test_request_context(
        "/healthz", environ_base={
            "REMOTE_ADDR": "10.0.0.8",
            "HTTP_X_FORWARDED_FOR": "203.0.113.44, 192.0.2.15",
        }
    ):
        assert ute_app.request_ip() == "203.0.113.44"


def test_malformed_forwarded_ip_header_falls_back_to_proxy_peer(client, monkeypatch):
    ipaddress = __import__("ipaddress")
    monkeypatch.setattr(ute_app, "TRUSTED_PROXY_NETWORKS", (
        ipaddress.ip_network("10.0.0.0/8"),
    ))
    with ute_app.app.test_request_context(
        "/healthz", environ_base={
            "REMOTE_ADDR": "10.0.0.8",
            "HTTP_X_FORWARDED_FOR": "not-an-ip, 203.0.113.44",
        }
    ):
        assert ute_app.request_ip() == "10.0.0.8"

def test_terms_acceptance_requires_explicit_checkbox(client):
    response = post_form(client, "/terms", {})
    assert response.status_code == 302
    with client.session_transaction() as session:
        assert "terms_accepted_version" not in session


def test_registration_records_terms_version_for_new_account(client):
    with client.session_transaction() as session:
        session["terms_accepted_version"] = ute_app.TERMS_VERSION
    response = post_form(client, "/register", {
        "username": "policy-audited-user",
        "email": "policy@example.test",
        "contacts": "0700000000",
        "password": "a-long-test-password",
        "role": "employee",
    })
    assert response.status_code == 302
    with ute_app.database() as db:
        acceptance = db.execute(
            "SELECT policy_version FROM policy_acceptances WHERE username=?",
            ("policy-audited-user",),
        ).fetchone()
    assert acceptance is not None
    assert acceptance["policy_version"] == ute_app.TERMS_VERSION

def test_job_search_uses_structured_employment_type_and_work_mode(client):
    add_user("structured-search-employer", "employer")
    with ute_app.database() as db:
        db.execute(
            """INSERT INTO jobs(title,poster,status,employment_type,work_mode)
            VALUES(?,?,?,?,?)""",
            ("Remote internship", "structured-search-employer", "active", "Internship", "Remote"),
        )
        db.execute(
            """INSERT INTO jobs(title,poster,status,employment_type,work_mode)
            VALUES(?,?,?,?,?)""",
            ("Office permanent role", "structured-search-employer", "active", "Full-time", "On-site"),
        )
    add_user("structured-search-candidate", "employee")
    login(client, "structured-search-candidate")
    response = client.get("/jobs?employment_type=Internship&work_mode=Remote")
    assert response.status_code == 200
    assert b"Remote internship" in response.data
    assert b"Office permanent role" not in response.data


def test_employer_cannot_submit_unknown_employment_type(client):
    add_user("invalid-type-employer", "employer")
    login(client, "invalid-type-employer")
    response = post_form(client, "/post_job", {
        "title": "Invalid type role", "description": "Role details", "salary": "1000",
        "employment_type": "Made up", "work_mode": "Remote",
    })
    assert response.status_code == 302
    with ute_app.database() as db:
        count = db.execute("SELECT COUNT(*) AS n FROM jobs WHERE title=?",
                           ("Invalid type role",)).fetchone()["n"]
    assert count == 0

