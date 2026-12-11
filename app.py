import os
import sqlite3
import secrets
import hmac
from functools import wraps
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
import re
import math
import time
import ipaddress

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:
    psycopg = None
    dict_row = None

from flask import (
    Flask, abort, flash, jsonify, redirect, render_template,
    request, session, url_for
)
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
TERMS_VERSION = "2026-12-11-v1"
EMPLOYMENT_TYPES = ("Full-time", "Part-time", "Contract", "Temporary", "Internship", "Apprenticeship", "Casual")
WORK_MODES = ("On-site", "Hybrid", "Remote")
secret_key = os.environ.get("FLASK_SECRET_KEY")
is_production = bool(os.environ.get("RENDER_EXTERNAL_URL"))
if not secret_key and is_production:
    raise RuntimeError("FLASK_SECRET_KEY must be set in the production environment.")
if is_production and len(secret_key or "") < 32:
    raise RuntimeError("FLASK_SECRET_KEY must contain at least 32 characters in production.")
app.config.update(
    SECRET_KEY=secret_key or "local-development-only-unsafe-key",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get(
        "COOKIE_SECURE", "true" if is_production else "false"
    ).lower() == "true",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 8,
)

@app.context_processor
def inject_csrf_token():
    def csrf_token():
        token = session.get("_csrf_token")
        if not token:
            token = secrets.token_urlsafe(32)
            session["_csrf_token"] = token
        return token
    return {"csrf_token": csrf_token}

@app.before_request
def protect_state_changes():
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        submitted = request.form.get("csrf_token", "") or request.headers.get("X-CSRF-Token", "")
        expected = session.get("_csrf_token", "")
        if not expected or not submitted or not hmac.compare_digest(submitted, expected):
            abort(400, description="The form expired or could not be verified. Please reload and try again.")

@app.before_request
def refresh_authenticated_session():
    username = session.get("username")
    if username:
        with database() as db:
            user = db.execute(
                "SELECT username, role, is_admin, is_owner FROM users WHERE username=?",
                (username,),
            ).fetchone()
        if user is None:
            session.clear()
        else:
            session["role"] = user["role"]
            session["is_admin"] = bool(user["is_admin"])
            session["is_owner"] = bool(user["is_owner"])

# Only trust forwarded client addresses when the immediate network peer is explicitly
# configured as a reverse proxy. Never trust arbitrary client-supplied X-Forwarded-For.
TRUSTED_PROXY_NETWORKS = tuple(
    ipaddress.ip_network(value.strip(), strict=False)
    for value in os.environ.get("UTE_TRUSTED_PROXY_CIDRS", "").split(",")
    if value.strip()
)


def _is_trusted_proxy(address):
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any(parsed in network for network in TRUSTED_PROXY_NETWORKS)


def request_ip():
    peer = request.remote_addr or ""
    if not peer:
        return "unknown"
    if not _is_trusted_proxy(peer):
        return peer

    forwarded = request.headers.get("X-Forwarded-For", "")
    if not forwarded:
        return peer
    candidates = [item.strip() for item in forwarded.split(",")]
    if not candidates or any(not item for item in candidates):
        return peer
    try:
        # Reject the complete header if any element is malformed.
        for candidate in candidates:
            ipaddress.ip_address(candidate)
    except ValueError:
        return peer

    # Walk from the application outward, skipping only explicitly trusted proxies.
    for candidate in reversed(candidates):
        if not _is_trusted_proxy(candidate):
            return candidate
    return candidates[0]

def rate_limit_exceeded(action, limit, minutes):
    with database() as db:
        if DATABASE_URL:
            row = db.execute(
                """SELECT COUNT(*) AS total FROM auth_attempts
                WHERE action=? AND ip_address=?
                AND created_at >= CURRENT_TIMESTAMP - (? * INTERVAL '1 minute')""",
                (action, request_ip(), minutes),
            ).fetchone()
        else:
            row = db.execute(
                """SELECT COUNT(*) AS total FROM auth_attempts
                WHERE action=? AND ip_address=?
                AND created_at >= datetime('now', ?)""",
                (action, request_ip(), f"-{minutes} minutes"),
            ).fetchone()
    return row["total"] >= limit

def record_auth_attempt(action, username=""):
    with database() as db:
        if DATABASE_URL:
            db.execute("DELETE FROM auth_attempts WHERE created_at < CURRENT_TIMESTAMP - INTERVAL '2 days'")
        else:
            db.execute("DELETE FROM auth_attempts WHERE created_at < datetime('now', '-2 days')")
        db.execute(
            "INSERT INTO auth_attempts(action,ip_address,username) VALUES(?,?,?)",
            (action, request_ip(), username[:80]),
        )

def clear_auth_attempts(action):
    with database() as db:
        db.execute(
            "DELETE FROM auth_attempts WHERE action=? AND ip_address=?",
            (action, request_ip()),
        )

def valid_https_url(value):
    if not value:
        return True
    if len(value) > 2048:
        return False
    parsed = urlsplit(value.strip())
    return parsed.scheme == "https" and bool(parsed.netloc) and not parsed.username and not parsed.password

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql://" + DATABASE_URL[len("postgres://"):]
if is_production and not DATABASE_URL:
    raise RuntimeError("DATABASE_URL must point to managed PostgreSQL in production; SQLite is not supported for production.")
DB_PATH = os.environ.get("DB_PATH", str(Path(__file__).with_name("ute.db")))
class DatabaseConnection:
    """Small DB-API adapter for the app's SQLite and PostgreSQL query style."""
    def __init__(self, connection, dialect):
        self.connection = connection
        self.dialect = dialect

    def execute(self, sql, params=()):
        if self.dialect == "postgres":
            sql = sql.replace("?", "%s")
        return self.connection.execute(sql, params)

    def executescript(self, script):
        if self.dialect == "sqlite":
            return self.connection.executescript(script)
        for statement in script.split(";"):
            if statement.strip():
                self.execute(statement)

    def commit(self):
        self.connection.commit()

    def rollback(self):
        self.connection.rollback()

    def close(self):
        self.connection.close()

def get_db():
    if DATABASE_URL:
        if psycopg is None:
            raise RuntimeError("Install psycopg to use DATABASE_URL.")
        connection = psycopg.connect(DATABASE_URL, row_factory=dict_row)
        return DatabaseConnection(connection, "postgres")
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return DatabaseConnection(connection, "sqlite")

@contextmanager
def database():
    db = get_db()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

def create_system_alert(fingerprint, category, severity, title, summary, evidence=""):
    """Store a minimized operational alert for administrator review only."""
    with database() as db:
        db.execute(
            """INSERT INTO system_alerts
            (fingerprint,category,severity,title,summary,evidence)
            VALUES (?,?,?,?,?,?) ON CONFLICT(fingerprint) DO NOTHING""",
            (fingerprint[:240], category[:40], severity[:16], title[:160],
             summary[:500], evidence[:500]),
        )


def check_login_failure_alert():
    """Create one review alert when a network reaches the five-failure threshold."""
    with database() as db:
        if DATABASE_URL:
            row = db.execute(
                """SELECT COUNT(*) AS attempts, MAX(id) AS latest_id
                FROM auth_attempts WHERE action='login' AND ip_address=?
                AND created_at >= CURRENT_TIMESTAMP - INTERVAL '15 minutes'""",
                (request_ip(),),
            ).fetchone()
        else:
            row = db.execute(
                """SELECT COUNT(*) AS attempts, MAX(id) AS latest_id
                FROM auth_attempts WHERE action='login' AND ip_address=?
                AND created_at >= datetime('now', '-15 minutes')""",
                (request_ip(),),
            ).fetchone()
    if row and row["attempts"] == 5:
        create_system_alert(
            f"login-failures:{request_ip()}:{row['latest_id']}",
            "SECURITY", "HIGH", "Repeated sign-in failures",
            "Five failed sign-in attempts were recorded from one reported network address within 15 minutes.",
            f"Reported network address: {request_ip()}; failed attempts: 5. Address attribution may be affected by proxy configuration.",
        )


def init_db():
    if not DATABASE_URL:
        Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    with database() as db:
        schema = """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            email TEXT NOT NULL UNIQUE,
            contacts TEXT DEFAULT '',
            passcode TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('employee','employer','admin')),
            is_admin INTEGER NOT NULL DEFAULT 0,
            is_owner INTEGER NOT NULL DEFAULT 0,
            location TEXT DEFAULT '',
            bio_or_company TEXT DEFAULT '',
            skills TEXT DEFAULT '',
            expected_salary REAL,
            photo_url TEXT DEFAULT '',
            business_reg_no TEXT DEFAULT '',
            is_verified_business INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT DEFAULT '',
            salary REAL,
            poster TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            location TEXT DEFAULT '',
            skills_required TEXT DEFAULT '',
            employment_type TEXT NOT NULL DEFAULT 'Full-time',
            work_mode TEXT NOT NULL DEFAULT 'On-site',
            deadline TEXT DEFAULT '',
            job_contacts TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id INTEGER NOT NULL REFERENCES jobs(id),
            applicant_username TEXT NOT NULL,
            full_name TEXT NOT NULL,
            age INTEGER,
            gender TEXT DEFAULT '',
            phone TEXT DEFAULT '',
            email TEXT DEFAULT '',
            photo_url TEXT DEFAULT '',
            skills TEXT DEFAULT '',
            documents_url TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Pending',
            timestamp TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(job_id, applicant_username)
        );
        CREATE TABLE IF NOT EXISTS policy_acceptances (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
            policy_version TEXT NOT NULL,
            accepted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(username, policy_version)
        );
        CREATE TABLE IF NOT EXISTS saved_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
            job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(username, job_id)
        );
        CREATE INDEX IF NOT EXISTS idx_saved_jobs_username
            ON saved_jobs(username, created_at);
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_id TEXT NOT NULL,
            sender TEXT NOT NULL,
            text TEXT NOT NULL,
            timestamp TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender TEXT NOT NULL,
            receiver TEXT NOT NULL,
            amount REAL NOT NULL,
            type TEXT NOT NULL,
            timestamp TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS security_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT,
            action TEXT NOT NULL,
            details TEXT DEFAULT '',
            timestamp TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS system_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fingerprint TEXT NOT NULL UNIQUE,
            category TEXT NOT NULL,
            severity TEXT NOT NULL,
            title TEXT NOT NULL,
            summary TEXT NOT NULL,
            evidence TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'OPEN',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_system_alerts_created
            ON system_alerts(status, created_at);
        CREATE TABLE IF NOT EXISTS auth_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action TEXT NOT NULL,
            ip_address TEXT NOT NULL,
            username TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_auth_attempts_lookup
            ON auth_attempts(action, ip_address, created_at);
        CREATE INDEX IF NOT EXISTS idx_jobs_status_created
            ON jobs(status, created_at);
        CREATE INDEX IF NOT EXISTS idx_applications_job_timestamp
            ON applications(job_id, timestamp);
        CREATE INDEX IF NOT EXISTS idx_messages_room_timestamp
            ON messages(room_id, timestamp);
        """
        if DATABASE_URL:
            schema = schema.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
            schema = schema.replace("job_id INTEGER NOT NULL REFERENCES", "job_id BIGINT NOT NULL REFERENCES")
            schema = schema.replace("TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP", "TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP")
            schema = schema.replace("TEXT DEFAULT CURRENT_TIMESTAMP", "TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP")
        db.executescript(schema)
        # Backward-compatible migrations for existing databases.
        if DATABASE_URL:
            job_columns = {
                row["column_name"] for row in db.execute(
                    "SELECT column_name FROM information_schema.columns WHERE table_name='jobs'"
                ).fetchall()
            }
            if "employment_type" not in job_columns:
                db.execute("ALTER TABLE jobs ADD COLUMN employment_type TEXT NOT NULL DEFAULT 'Full-time'")
            if "work_mode" not in job_columns:
                db.execute("ALTER TABLE jobs ADD COLUMN work_mode TEXT NOT NULL DEFAULT 'On-site'")
        else:
            job_columns = {row["name"] for row in db.execute("PRAGMA table_info(jobs)").fetchall()}
            if "employment_type" not in job_columns:
                db.execute("ALTER TABLE jobs ADD COLUMN employment_type TEXT NOT NULL DEFAULT 'Full-time'")
            if "work_mode" not in job_columns:
                db.execute("ALTER TABLE jobs ADD COLUMN work_mode TEXT NOT NULL DEFAULT 'On-site'")
        # Backward-compatible owner-column migration for existing databases.
        if DATABASE_URL:
            owner_column = db.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name='users' AND column_name='is_owner'"
            ).fetchone()
            if not owner_column:
                db.execute("ALTER TABLE users ADD COLUMN is_owner INTEGER NOT NULL DEFAULT 0")
        else:
            user_columns = {row["name"] for row in db.execute("PRAGMA table_info(users)").fetchall()}
            if "is_owner" not in user_columns:
                db.execute("ALTER TABLE users ADD COLUMN is_owner INTEGER NOT NULL DEFAULT 0")
        admin_name = os.environ.get("UTE_ADMIN_USERNAME")
        admin_password = os.environ.get("UTE_ADMIN_PASSWORD")
        if admin_name and admin_password:
            if (not re.fullmatch(r"[A-Za-z0-9_-]{3,32}", admin_name)
                    or len(admin_password) < 16 or len(admin_password) > 256):
                raise RuntimeError("UTE_ADMIN_USERNAME must be 3–32 safe characters and UTE_ADMIN_PASSWORD must be 16–256 characters.")
            existing = db.execute(
                "SELECT id, is_admin FROM users WHERE username=?", (admin_name,)
            ).fetchone()
            if existing and not existing["is_admin"]:
                raise RuntimeError("UTE_ADMIN_USERNAME already belongs to a non-admin account. Choose a dedicated admin username.")
            if existing:
                # Treat the configured Render credentials as the source of truth.
                # This also repairs an admin password changed after the first DB initialization.
                db.execute(
                    """UPDATE users SET passcode=?, role='admin', is_admin=1, is_owner=1,
                    is_verified_business=1 WHERE username=?""",
                    (generate_password_hash(admin_password), admin_name),
                )
            else:
                db.execute(
                    """INSERT INTO users
                    (username,email,passcode,role,is_admin,is_owner,is_verified_business)
                    VALUES (?,?,?,?,1,1,1)""",
                    (admin_name, os.environ.get("UTE_ADMIN_EMAIL", "admin@localhost"),
                     generate_password_hash(admin_password), "admin"),
                )

init_db()

@app.after_request
def security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    if is_production:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if session.get("username"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
    return response

@app.route("/healthz")
def health_check():
    """Minimal readiness probe: confirm the application can query its database."""
    try:
        with database() as db:
            db.execute("SELECT 1").fetchone()
    except Exception:
        # Keep connection details and exception text out of the public response.
        app.logger.error("Health check failed: database unavailable")
        return jsonify(status="unavailable"), 503
    return jsonify(status="ok"), 200


@app.errorhandler(500)
def report_internal_server_error(error):
    """Record a minimized server-error alert without exposing exception details."""
    endpoint = request.endpoint or "unknown-endpoint"
    bucket = int(time.time() // 300)
    try:
        create_system_alert(
            f"server-error:{endpoint}:{bucket}", "SYSTEM", "HIGH",
            "Application server error",
            "An unhandled server error occurred. Review protected server logs using the incident time and endpoint.",
            f"Endpoint: {endpoint}; path: {request.path[:160]}",
        )
    except Exception:
        app.logger.error("Unable to persist the server-error alert")
    return jsonify(error="Internal server error"), 500

def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("username"):
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped

def owner_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("username"):
            return redirect(url_for("login"))
        if not session.get("is_owner"):
            with database() as db:
                db.execute(
                    "INSERT INTO security_logs(username,action,details) VALUES(?,?,?)",
                    (session.get("username"), "UNAUTHORIZED_OWNER_ACTION", request.path),
                )
            abort(403)
        return fn(*args, **kwargs)
    return wrapped

def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("username"):
            return redirect(url_for("login"))
        if not session.get("is_admin"):
            with database() as db:
                db.execute(
                    "INSERT INTO security_logs(username,action,details) VALUES(?,?,?)",
                    (session.get("username"), "UNAUTHORIZED_ADMIN_ACCESS", request.path),
                )
            abort(403)
        return fn(*args, **kwargs)
    return wrapped

@app.route("/")
def portal():
    return render_template("portal.html")

@app.route("/terms", methods=["GET", "POST"])
def terms():
    if request.method == "POST":
        if request.form.get("accept_terms") != "yes":
            flash("Please confirm that you agree to the account terms.")
            return redirect(url_for("terms"))
        session["terms_accepted_version"] = TERMS_VERSION
        selected_role = session.pop("registration_role", "employee")
        return redirect(url_for("register", role=selected_role))
    requested_role = request.args.get("role", "")
    if requested_role in ("employee", "employer"):
        session["registration_role"] = requested_role
    return render_template("terms.html", terms_version=TERMS_VERSION)

@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("terms_accepted_version") != TERMS_VERSION:
        return redirect(url_for("terms"))
    if request.method == "POST":
        if rate_limit_exceeded("register", 3, 60):
            abort(429, description="Too many registration attempts. Please try again later.")
        record_auth_attempt("register")
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        role = request.form.get("role", "employee")
        if role not in ("employee", "employer"):
            role = "employee"
        if (not re.fullmatch(r"[A-Za-z0-9_-]{3,32}", username)
                or len(email) > 254
                or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
                or not 12 <= len(password) <= 256):
            flash("Use a 3–32 character username, valid email, and password of 12–256 characters.")
            return redirect(url_for("register"))
        if len(request.form.get("contacts", "")) > 40 or len(request.form.get("business_reg_no", "")) > 80:
            flash("One or more account fields are too long.")
            return redirect(url_for("register"))
        with database() as db:
            inserted = db.execute(
                """INSERT INTO users
                (username,email,contacts,passcode,role,business_reg_no)
                VALUES (?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
                (username, email, request.form.get("contacts", ""),
                 generate_password_hash(password), role,
                 request.form.get("business_reg_no", "")),
            )
            if inserted.rowcount == 0:
                flash("That username or email is already registered.")
                return redirect(url_for("register"))
            db.execute(
                "INSERT INTO policy_acceptances(username,policy_version) VALUES(?,?)",
                (username, TERMS_VERSION),
            )
        session.pop("terms_accepted_version", None)
        flash("Account created. You can now log in.")
        return redirect(url_for("login"))
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        identifier = request.form.get("username", "").strip()
        if rate_limit_exceeded("login", 5, 15):
            abort(429, description="Too many sign-in attempts. Please wait 15 minutes and try again.")
        # Accept the exact username or an email address (email matching is case-insensitive).
        with database() as db:
            user = db.execute(
                "SELECT * FROM users WHERE username=? OR LOWER(email)=LOWER(?)",
                (identifier, identifier),
            ).fetchone()
        password = request.form.get("password", "")
        if user and len(password) <= 256 and check_password_hash(user["passcode"], password):
            clear_auth_attempts("login")
            session.clear()
            session.permanent = True
            session["username"] = user["username"]
            session["role"] = user["role"]
            session["is_admin"] = bool(user["is_admin"])
            session["is_owner"] = bool(user["is_owner"])
            return redirect(url_for("dashboard"))
        record_auth_attempt("login", identifier)
        check_login_failure_alert()
        flash("Invalid username or password.")
        return redirect(url_for("login"))
    return render_template("login.html")

@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("portal"))

@app.route("/dashboard")
@login_required
def dashboard():
    q = request.args.get("q", "").strip()
    with database() as db:
        if q:
            jobs = db.execute(
                """SELECT * FROM jobs WHERE status='active'
                AND (title LIKE ? OR skills_required LIKE ? OR location LIKE ?)
                ORDER BY created_at DESC""", (f"%{q}%", f"%{q}%", f"%{q}%")
            ).fetchall()
        else:
            jobs = db.execute(
                "SELECT * FROM jobs WHERE status='active' ORDER BY created_at DESC"
            ).fetchall()
        user = db.execute("SELECT * FROM users WHERE username=?",
                          (session["username"],)).fetchone()
    return render_template("dashboard.html", jobs=jobs, user=user, q=q)

@app.route("/jobs")
@login_required
def jobs():
    title = request.args.get("q", "").strip()[:120]
    location = request.args.get("location", "").strip()[:120]
    skill = request.args.get("skill", "").strip()[:120]
    employment_type = request.args.get("employment_type", "").strip()
    work_mode = request.args.get("work_mode", "").strip()
    min_salary_raw = request.args.get("min_salary", "").strip()
    max_salary_raw = request.args.get("max_salary", "").strip()
    filters = ["status='active'"]
    params = []
    if title:
        filters.append("(title LIKE ? OR description LIKE ?)")
        params.extend([f"%{title}%", f"%{title}%"])
    if location:
        filters.append("location LIKE ?")
        params.append(f"%{location}%")
    if skill:
        filters.append("skills_required LIKE ?")
        params.append(f"%{skill}%")
    if employment_type:
        if employment_type not in EMPLOYMENT_TYPES:
            flash("Choose a valid employment type.")
            return redirect(url_for("jobs"))
        filters.append("employment_type=?")
        params.append(employment_type)
    if work_mode:
        if work_mode not in WORK_MODES:
            flash("Choose a valid work arrangement.")
            return redirect(url_for("jobs"))
        filters.append("work_mode=?")
        params.append(work_mode)
    try:
        if min_salary_raw:
            minimum = float(min_salary_raw)
            if not math.isfinite(minimum) or minimum < 0:
                raise ValueError
            filters.append("salary >= ?")
            params.append(minimum)
        if max_salary_raw:
            maximum = float(max_salary_raw)
            if not math.isfinite(maximum) or maximum < 0:
                raise ValueError
            filters.append("salary <= ?")
            params.append(maximum)
        if min_salary_raw and max_salary_raw and minimum > maximum:
            raise ValueError
    except ValueError:
        flash("Enter a valid salary range.")
        return redirect(url_for("jobs"))
    query = "SELECT * FROM jobs WHERE " + " AND ".join(filters) + " ORDER BY created_at DESC LIMIT 100"  # nosec B608: only fixed SQL fragments are joined; all user values remain bound parameters.
    with database() as db:
        listings = db.execute(query, tuple(params)).fetchall()
    return render_template(
        "jobs.html", jobs=listings,
        filters={"q": title, "location": location, "skill": skill,
                 "employment_type": employment_type, "work_mode": work_mode,
                 "min_salary": min_salary_raw, "max_salary": max_salary_raw},
        employment_types=EMPLOYMENT_TYPES, work_modes=WORK_MODES,
    )

@app.route("/employer/jobs/<int:job_id>/<action>", methods=["POST"])
@login_required
def manage_employer_job(job_id, action):
    status_by_action = {"pause": "paused", "close": "closed", "reopen": "active"}
    if action not in status_by_action:
        abort(404)
    if session.get("role") != "employer" and not session.get("is_admin"):
        abort(403)
    with database() as db:
        job = db.execute(
            "SELECT id, poster, status FROM jobs WHERE id=?", (job_id,)
        ).fetchone()
        if not job:
            abort(404)
        if job["poster"] != session.get("username") and not session.get("is_admin"):
            abort(403)
        new_status = status_by_action[action]
        if job["status"] == new_status:
            flash("This vacancy already has that status.")
        else:
            db.execute("UPDATE jobs SET status=? WHERE id=?", (new_status, job_id))
            db.execute(
                "INSERT INTO security_logs(username,action,details) VALUES(?,?,?)",
                (session["username"], "JOB_STATUS_UPDATED",
                 f"Job {job_id}: {new_status}"),
            )
            flash(f"Vacancy {new_status}.")
    return redirect(url_for("employer_recruitment"))

@app.route("/employer/recruitment")
@login_required
def employer_recruitment():
    if session.get("role") != "employer" and not session.get("is_admin"):
        abort(403)
    with database() as db:
        listings = db.execute(
            """SELECT j.id, j.title, j.status, j.created_at, j.deadline,
            COUNT(a.id) AS total_applicants,
            SUM(CASE WHEN a.status='Pending' THEN 1 ELSE 0 END) AS pending_count,
            SUM(CASE WHEN a.status IN ('Reviewing','Shortlisted') THEN 1 ELSE 0 END) AS review_count,
            SUM(CASE WHEN a.status='Interview' THEN 1 ELSE 0 END) AS interview_count,
            SUM(CASE WHEN a.status IN ('Accepted','Offered') THEN 1 ELSE 0 END) AS offer_count,
            SUM(CASE WHEN a.status='Hired' THEN 1 ELSE 0 END) AS hired_count
            FROM jobs j LEFT JOIN applications a ON a.job_id=j.id
            WHERE j.poster=? GROUP BY j.id
            ORDER BY j.created_at DESC LIMIT 100""",
            (session["username"],),
        ).fetchall()
    return render_template("employer_recruitment.html", jobs=listings)

@app.route("/save_job/<int:job_id>", methods=["POST"])
@login_required
def save_job(job_id):
    if session.get("role") != "employee":
        abort(403)
    with database() as db:
        job = db.execute(
            "SELECT id FROM jobs WHERE id=? AND status='active'", (job_id,)
        ).fetchone()
        if not job:
            abort(404)
        db.execute(
            "INSERT INTO saved_jobs(username,job_id) VALUES(?,?) ON CONFLICT(username,job_id) DO NOTHING",
            (session["username"], job_id),
        )
    flash("Job saved to your shortlist.")
    return redirect(request.referrer if request.referrer and urlsplit(request.referrer).netloc == urlsplit(request.host_url).netloc else url_for("saved_jobs"))

@app.route("/unsave_job/<int:job_id>", methods=["POST"])
@login_required
def unsave_job(job_id):
    if session.get("role") != "employee":
        abort(403)
    with database() as db:
        db.execute(
            "DELETE FROM saved_jobs WHERE username=? AND job_id=?",
            (session["username"], job_id),
        )
    flash("Job removed from your saved list.")
    return redirect(url_for("saved_jobs"))

@app.route("/saved_jobs")
@login_required
def saved_jobs():
    if session.get("role") != "employee":
        abort(403)
    with database() as db:
        listings = db.execute(
            """SELECT j.*, s.created_at AS saved_at FROM saved_jobs s
            JOIN jobs j ON j.id=s.job_id
            WHERE s.username=? AND j.status='active'
            ORDER BY s.created_at DESC""",
            (session["username"],),
        ).fetchall()
    return render_template("saved_jobs.html", jobs=listings)

@app.route("/my_applications")
@login_required
def my_applications():
    if session.get("role") != "employee":
        abort(403)
    with database() as db:
        applications = db.execute(
            """SELECT a.id, a.status, a.timestamp, a.full_name,
            j.id AS job_id, j.title AS job_title, j.poster AS employer,
            j.location AS job_location
            FROM applications a JOIN jobs j ON j.id=a.job_id
            WHERE a.applicant_username=?
            ORDER BY a.timestamp DESC""",
            (session["username"],),
        ).fetchall()
    return render_template("my_applications.html", applications=applications)

@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    with database() as db:
        if request.method == "POST":
            location = request.form.get("location", "").strip()
            bio = request.form.get("bio_or_company", "").strip()
            skills = request.form.get("skills", "").strip()
            if len(location) > 160 or len(bio) > 5000 or len(skills) > 3000:
                flash("Profile fields exceed the allowed length.")
                return redirect(url_for("profile"))
            previous_profile = db.execute(
                "SELECT location,bio_or_company,skills FROM users WHERE username=?",
                (session["username"],),
            ).fetchone()
            changed_fields = [
                field for field, value in (
                    ("location", location), ("bio_or_company", bio), ("skills", skills)
                )
                if previous_profile and previous_profile[field] != value
            ]
            db.execute(
                "UPDATE users SET location=?,bio_or_company=?,skills=? WHERE username=?",
                (location, bio, skills, session["username"]),
            )
            if changed_fields:
                # Record field names only; never copy profile contents into the audit log.
                db.execute(
                    "INSERT INTO security_logs(username,action,details) VALUES(?,?,?)",
                    (session["username"], "PROFILE_UPDATED", ",".join(changed_fields)),
                )
            flash("Profile updated.")
            return redirect(url_for("profile"))
        user = db.execute("SELECT * FROM users WHERE username=?",
                          (session["username"],)).fetchone()
    return render_template("profile.html", user=user)

@app.route("/post_job", methods=["GET", "POST"])
@login_required
def post_job():
    if session.get("role") != "employer" and not session.get("is_admin"):
        abort(403)
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        location = request.form.get("location", "").strip()
        skills_required = request.form.get("skills_required", "").strip()
        employment_type = request.form.get("employment_type", "Full-time")
        work_mode = request.form.get("work_mode", "On-site")
        if employment_type not in EMPLOYMENT_TYPES or work_mode not in WORK_MODES:
            flash("Choose a valid employment type and work arrangement.")
            return redirect(url_for("post_job"))
        if not title or len(title) > 120 or len(description) > 10000 or len(location) > 160 or len(skills_required) > 2000:
            flash("Please check the job title and ensure all job details are within the allowed length.")
            return redirect(url_for("post_job"))
        if not title:
            flash("A job title is required.")
            return redirect(url_for("post_job"))
        try:
            salary = float(request.form.get("salary") or 0)
            if not math.isfinite(salary) or salary < 0 or salary > 1_000_000_000:
                raise ValueError
        except ValueError:
            flash("Enter a valid, non-negative salary amount.")
            return redirect(url_for("post_job"))
        with database() as db:
            db.execute(
                """INSERT INTO jobs
                (title,description,salary,poster,location,skills_required,employment_type,work_mode,deadline,job_contacts)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (title, description, salary, session["username"],
                 location, skills_required, employment_type, work_mode,
                 request.form.get("deadline", ""), request.form.get("job_contacts", "")),
            )
            db.execute(
                "INSERT INTO security_logs(username,action,details) VALUES(?,?,?)",
                (session["username"], "JOB_POSTED", "New job listing created"),
            )
        flash("Job posted.")
        return redirect(url_for("dashboard"))
    return render_template("post_job.html")

@app.route("/apply/<int:job_id>", methods=["GET", "POST"])
@login_required
def apply_job(job_id):
    if session.get("role") != "employee":
        abort(403)
    with database() as db:
        job = db.execute("SELECT * FROM jobs WHERE id=? AND status='active'",
                         (job_id,)).fetchone()
        if not job:
            abort(404)
        if request.method == "POST":
            full_name = request.form.get("full_name", "").strip()
            age_value = request.form.get("age", "").strip()
            document_url = request.form.get("documents_url", "").strip()
            applicant_user = db.execute(
                "SELECT email FROM users WHERE username=?",
                (session["username"],),
            ).fetchone()
            applicant_email = applicant_user["email"]
            if (not full_name or len(full_name) > 120 or len(request.form.get("phone", "")) > 40
                    or len(request.form.get("skills", "")) > 3000
                    or not valid_https_url(document_url)):
                flash("Please check your application details. Document links must use HTTPS.")
                return redirect(url_for("apply_job", job_id=job_id))
            try:
                age = int(age_value)
                if not 16 <= age <= 100:
                    raise ValueError
                inserted = db.execute(
                    """INSERT INTO applications
                    (job_id,applicant_username,full_name,age,gender,phone,email,photo_url,skills,documents_url)
                    VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(job_id, applicant_username) DO NOTHING""",
                    (job_id, session["username"], full_name,
                     age, request.form.get("gender", ""),
                     request.form.get("phone", ""), applicant_email,
                     "", request.form.get("skills", ""),
                     document_url),
                )
                if inserted.rowcount == 0:
                    flash("You have already applied for this job.")
                    return redirect(url_for("dashboard"))
                db.execute("UPDATE users SET skills=? WHERE username=?",
                           (request.form.get("skills", ""), session["username"]))
            except ValueError:
                flash("Enter a valid age.")
                return redirect(url_for("apply_job", job_id=job_id))
        else:
            return render_template("apply_job.html", job=job)
    return redirect(url_for("apply_success"))

@app.route("/view_applicants/<int:job_id>")
@login_required
def view_applicants(job_id):
    with database() as db:
        job = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not job:
            abort(404)
        if job["poster"] != session.get("username") and not session.get("is_admin"):
            abort(403)
        applicants = [
            dict(row) for row in db.execute(
                "SELECT * FROM applications WHERE job_id=? ORDER BY timestamp DESC",
                (job_id,),
            ).fetchall()
        ]
        for applicant in applicants:
            if not valid_https_url(applicant.get("documents_url", "")):
                applicant["documents_url"] = ""
    return render_template("view_applicants.html", job=job, applicants=applicants)

@app.route("/handle_applicant/<int:application_id>/<action>", methods=["POST"])
@login_required
def handle_applicant(application_id, action):
    status_by_action = {
        "review": "Reviewing",
        "shortlist": "Shortlisted",
        "interview": "Interview",
        "accept": "Accepted",
        "offer": "Offered",
        "hire": "Hired",
        "reject": "Rejected",
    }
    if action not in status_by_action:
        abort(404)
    new_status = status_by_action[action]
    with database() as db:
        application = db.execute(
            """SELECT a.id, a.job_id, a.status, j.poster
            FROM applications a JOIN jobs j ON j.id=a.job_id
            WHERE a.id=?""",
            (application_id,),
        ).fetchone()
        if not application:
            abort(404)
        if application["poster"] != session.get("username") and not session.get("is_admin"):
            abort(403)
        if application["status"] in ("Rejected", "Hired"):
            flash("This application is in a closed stage and cannot be changed.")
            return redirect(url_for("view_applicants", job_id=application["job_id"]))
        db.execute(
            "UPDATE applications SET status=? WHERE id=?",
            (new_status, application_id),
        )
        db.execute(
            "INSERT INTO security_logs(username,action,details) VALUES(?,?,?)",
            (session["username"], "APPLICATION_STATUS_UPDATED",
             f"Application {application_id}: {new_status}"),
        )
    flash("Applicant status updated.")
    return redirect(url_for("view_applicants", job_id=application["job_id"]))

@app.route("/apply_success")
@login_required
def apply_success():
    return render_template("apply_success.html")

@app.route("/chat/<room_id>", methods=["GET", "POST"])
@login_required
def chat(room_id):
    if not room_id.startswith("app-") or not room_id[4:].isdigit():
        abort(404)
    application_id = int(room_id[4:])
    room_id = f"app-{application_id}"
    with database() as db:
        application = db.execute(
            """SELECT a.id, a.applicant_username, a.status, j.poster
            FROM applications a JOIN jobs j ON j.id=a.job_id
            WHERE a.id=?""",
            (application_id,),
        ).fetchone()
        if not application or application["status"] not in ("Accepted", "Offered", "Hired"):
            abort(404)
        if session["username"] not in (
            application["poster"], application["applicant_username"]
        ):
            abort(403)
        if request.method == "POST":
            message = request.form.get("message", "").strip()
            if message:
                db.execute("INSERT INTO messages(room_id,sender,text) VALUES(?,?,?)",
                           (room_id, session["username"], message[:4000]))
            return redirect(url_for("chat", room_id=room_id))
        chats = db.execute(
            "SELECT * FROM messages WHERE room_id=? ORDER BY timestamp", (room_id,)
        ).fetchall()
    return render_template("chat.html", chats=chats, room_id=room_id)

@app.route("/history")
@login_required
def history():
    with database() as db:
        transactions = db.execute(
            "SELECT * FROM transactions WHERE sender=? OR receiver=? ORDER BY timestamp DESC",
            (session["username"], session["username"]),
        ).fetchall()
    return render_template("history.html", transactions=transactions)

@app.route("/admin_chamber")
@admin_required
def admin_panel():
    with database() as db:
        users_count = db.execute("SELECT COUNT(*) AS count FROM users").fetchone()["count"]
        employee_count = db.execute("SELECT COUNT(*) AS count FROM users WHERE role='employee'").fetchone()["count"]
        employer_count = db.execute("SELECT COUNT(*) AS count FROM users WHERE role='employer'").fetchone()["count"]
        jobs_count = db.execute("SELECT COUNT(*) AS count FROM jobs").fetchone()["count"]
        active_jobs = db.execute("SELECT COUNT(*) AS count FROM jobs WHERE status='active'").fetchone()["count"]
        applications_count = db.execute("SELECT COUNT(*) AS count FROM applications").fetchone()["count"]
        transaction_summary = db.execute(
            "SELECT COUNT(*) AS count, COALESCE(SUM(amount),0) AS volume FROM transactions"
        ).fetchone()
        recent_transactions = db.execute(
            "SELECT * FROM transactions ORDER BY timestamp DESC LIMIT 20"
        ).fetchall()
        pending_businesses = db.execute(
            "SELECT * FROM users WHERE role='employer' AND is_verified_business=0 ORDER BY created_at DESC"
        ).fetchall()
        all_admins = db.execute(
            "SELECT username,email,is_owner,created_at FROM users WHERE is_admin=1 ORDER BY is_owner DESC, username"
        ).fetchall()
        security_alerts = db.execute(
            "SELECT * FROM security_logs ORDER BY timestamp DESC LIMIT 30"
        ).fetchall()
        system_alerts = db.execute(
            "SELECT * FROM system_alerts ORDER BY created_at DESC LIMIT 30"
        ).fetchall()
        # Exact repeated active-job content across different employer accounts.
        # This is a review lead only: legitimate agencies or shared templates can
        # produce matches, so no account action is taken automatically.
        duplicate_job_signals = db.execute(
            """SELECT MIN(title) AS title, MIN(location) AS location,
            COUNT(*) AS posting_count, COUNT(DISTINCT poster) AS employer_count,
            MAX(created_at) AS latest_posted
            FROM jobs
            WHERE status='active' AND LENGTH(TRIM(description)) >= 120
            GROUP BY LOWER(TRIM(title)), LOWER(TRIM(description)), LOWER(TRIM(location))
            HAVING COUNT(*) >= 2 AND COUNT(DISTINCT poster) >= 2
            ORDER BY posting_count DESC, latest_posted DESC LIMIT 10"""
        ).fetchall()
        # Posting bursts are a narrow operational signal, not proof of spam or fraud.
        if DATABASE_URL:
            posting_burst_signals = db.execute(
                """SELECT poster AS employer, COUNT(*) AS posting_count,
                MAX(created_at) AS latest_posted
                FROM jobs
                WHERE status='active'
                AND created_at >= CURRENT_TIMESTAMP - INTERVAL '1 hour'
                GROUP BY poster
                HAVING COUNT(*) >= 4
                ORDER BY posting_count DESC, latest_posted DESC LIMIT 20"""
            ).fetchall()
        else:
            posting_burst_signals = db.execute(
                """SELECT poster AS employer, COUNT(*) AS posting_count,
                MAX(created_at) AS latest_posted
                FROM jobs
                WHERE status='active'
                AND created_at >= datetime('now', '-1 hour')
                GROUP BY poster
                HAVING COUNT(*) >= 4
                ORDER BY posting_count DESC, latest_posted DESC LIMIT 20"""
            ).fetchall()
        # Deterministic early-warning signal: repeated failed sign-ins from one
        # network address. This is a review queue, not proof of malicious activity.
        if DATABASE_URL:
            login_risk_signals = db.execute(
                """SELECT ip_address, COUNT(*) AS attempts,
                COUNT(DISTINCT username) AS accounts_targeted,
                MAX(created_at) AS latest_attempt
                FROM auth_attempts
                WHERE action='login'
                AND created_at >= CURRENT_TIMESTAMP - INTERVAL '15 minutes'
                GROUP BY ip_address
                HAVING COUNT(*) >= 5
                ORDER BY attempts DESC LIMIT 20"""
            ).fetchall()
        else:
            login_risk_signals = db.execute(
                """SELECT ip_address, COUNT(*) AS attempts,
                COUNT(DISTINCT username) AS accounts_targeted,
                MAX(created_at) AS latest_attempt
                FROM auth_attempts
                WHERE action='login'
                AND created_at >= datetime('now', '-15 minutes')
                GROUP BY ip_address
                HAVING COUNT(*) >= 5
                ORDER BY attempts DESC LIMIT 20"""
            ).fetchall()
    return render_template(
        "admin_pannel.html", users_count=users_count, employee_count=employee_count,
        employer_count=employer_count, jobs_count=jobs_count, active_jobs=active_jobs,
        applications_count=applications_count, transaction_summary=transaction_summary,
        recent_transactions=recent_transactions, pending_businesses=pending_businesses,
        all_admins=all_admins, security_alerts=security_alerts,
        system_alerts=system_alerts,
        login_risk_signals=login_risk_signals,
        duplicate_job_signals=duplicate_job_signals,
        posting_burst_signals=posting_burst_signals,
    )

@app.route("/admin/grant_admin_access", methods=["POST"])
@owner_required
def grant_admin_access():
    username = request.form.get("username", "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,32}", username):
        flash("Enter a valid existing UTE username.")
        return redirect(url_for("admin_panel"))
    with database() as db:
        target = db.execute(
            "SELECT username,is_admin,is_owner FROM users WHERE username=?", (username,)
        ).fetchone()
        if not target:
            flash("That account does not exist. Ask the person to register first.")
        elif target["is_admin"]:
            flash("That account already has administrator access.")
        else:
            db.execute("UPDATE users SET is_admin=1 WHERE username=?", (username,))
            db.execute(
                "INSERT INTO security_logs(username,action,details) VALUES(?,?,?)",
                (session["username"], "ADMIN_ACCESS_GRANTED", username),
            )
            flash("Administrator access granted. The new admin must sign in again.")
    return redirect(url_for("admin_panel"))

@app.route("/admin/dismantle_admin/<target_user>", methods=["POST"])
@owner_required
def dismantle_admin(target_user):
    if target_user == session.get("username"):
        flash("The owner cannot remove their own access here.")
        return redirect(url_for("admin_panel"))
    with database() as db:
        target = db.execute(
            "SELECT username,is_admin,is_owner FROM users WHERE username=?", (target_user,)
        ).fetchone()
        if not target or not target["is_admin"]:
            flash("Administrator account not found.")
        elif target["is_owner"]:
            flash("The founder/owner account is protected.")
        else:
            db.execute("UPDATE users SET is_admin=0 WHERE username=?", (target_user,))
            db.execute(
                "INSERT INTO security_logs(username,action,details) VALUES(?,?,?)",
                (session["username"], "ADMIN_ACCESS_REVOKED", target_user),
            )
            flash("Administrator access revoked.")
    return redirect(url_for("admin_panel"))

@app.route("/admin/verify_business/<int:user_id>", methods=["POST"])
@admin_required
def verify_business(user_id):
    flash("Business verification remains locked until supporting documents and a formal human-review workflow are implemented.")
    return redirect(url_for("admin_panel"))

@app.route("/admin/delete_user/<target_user>", methods=["POST"])
@admin_required
def delete_user(target_user):
    flash("Account deletion remains locked until privacy-compliant export, retention and deletion safeguards are implemented.")
    return redirect(url_for("admin_panel"))

@app.errorhandler(403)
def forbidden(_error):
    return "You do not have permission to access this page.", 403

@app.errorhandler(429)
def too_many_requests(_error):
    return "Too many attempts. Please wait and try again later.", 429

if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 5000)), debug=False)
