"""Small WSGI website and lead API backed by SQLite."""

from __future__ import annotations

import hashlib
import hmac
import csv
import io
import json
import logging
import mimetypes
import os
import re
import secrets
import sqlite3
import time
import uuid
from admin_passwords import is_valid_password_hash, verify_admin_password
from datetime import datetime, timedelta, timezone
from email_service import build_message, configured_sender, deliver, render_email
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
from wsgiref.simple_server import make_server


ROOT = Path(__file__).resolve().parent
SCHEMA_PATH = ROOT / "schema.sql"
MAX_BODY_BYTES = 12_000
RATE_WINDOW_SECONDS = 15 * 60
RATE_LIMIT = 8
DATABASE_INITIALIZED = False
EMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+"
    r"[A-Za-z]{2,63}$"
)
PRODUCT_OPTIONS = {"vehicle", "shock_absorber", "both"}
ENQUIRY_CATEGORIES = {
    "electric_vehicle",
    "regenerative_shock_absorber",
    "business_partnership",
    "manufacturer_collaboration",
    "research_development",
    "dealership_distribution",
    "general",
}
ENQUIRY_RATE_LIMIT = 5
ADMIN_LOGIN_LIMIT = 5
ADMIN_ACCOUNT_LOGIN_LIMIT = 20
ADMIN_SESSION_SECONDS = 8 * 60 * 60
ADMIN_IDLE_SECONDS = 30 * 60
ADMIN_SESSION_COOKIE = "wren_admin_session"
WAITLIST_STATUSES = {
    "new",
    "contacted",
    "interested",
    "follow_up_required",
    "closed",
}
ADMIN_ENQUIRY_STATUSES = {
    "new",
    "under_review",
    "contacted",
    "in_progress",
    "resolved",
    "closed",
}
LOCAL_RATE_LIMIT_SECRET = secrets.token_bytes(32)


def load_local_env():
    """Read simple KEY=value pairs for local development; process env wins."""
    env_path = ROOT / ".env"
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key and key.replace("_", "").isalnum():
            os.environ.setdefault(key, value)


load_local_env()
APP_ENV = os.environ.get("APP_ENV", "development").lower()
DB_PATH = Path(os.environ.get("DATABASE_PATH", "data/wren-leads.sqlite3"))
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "")
ADMIN_PASSWORD_HASH = os.environ.get("ADMIN_PASSWORD_HASH", "")
ADMIN_SESSION_SECRET = os.environ.get("ADMIN_SESSION_SECRET", "")
if not DB_PATH.is_absolute():
    DB_PATH = ROOT / DB_PATH
RATE_LIMIT_SECRET = os.environ.get("RATE_LIMIT_SECRET", "")
if not RATE_LIMIT_SECRET:
    RATE_LIMIT_SECRET = LOCAL_RATE_LIMIT_SECRET.hex()
EMAIL_ENABLED = os.environ.get(
    "EMAIL_ENABLED", "false" if APP_ENV == "production" else "true"
).lower() in {"1", "true", "yes", "on"}
EMAIL_PROVIDER = os.environ.get(
    "EMAIL_PROVIDER", "smtp" if APP_ENV == "production" else "test"
).lower()
ADMIN_NOTIFICATION_EMAIL = os.environ.get("ADMIN_NOTIFICATION_EMAIL", "").strip()
PUBLIC_SITE_URL = os.environ.get("PUBLIC_SITE_URL", "").strip().rstrip("/")
EMAIL_MAX_RETRIES = 5
EMAIL_SENDING_TIMEOUT_SECONDS = 5 * 60
EMAIL_PREVIEW_DIR = ROOT / "data" / "email-preview"


def validate_startup_configuration():
    if APP_ENV != "production":
        return
    secret = os.environ.get("RATE_LIMIT_SECRET", "")
    if len(secret) < 32 or secret.startswith("replace-"):
        raise RuntimeError("Production requires a RATE_LIMIT_SECRET of at least 32 characters.")
    if (
        not ADMIN_USERNAME
        or len(ADMIN_USERNAME) > 120
        or not is_valid_password_hash(ADMIN_PASSWORD_HASH)
        or len(ADMIN_SESSION_SECRET) < 32
        or ADMIN_SESSION_SECRET.startswith("replace-")
    ):
        raise RuntimeError(
            "Production requires ADMIN_USERNAME, a valid ADMIN_PASSWORD_HASH, "
            "and an ADMIN_SESSION_SECRET of at least 32 characters."
        )


validate_startup_configuration()


def connect_database():
    DB_PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    try:
        os.chmod(DB_PATH, 0o600)
    except OSError:
        connection.close()
        raise
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def initialize_database():
    connection = connect_database()
    try:
        connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        migrations = (
            (
                "waitlist",
                "reference",
                "ALTER TABLE waitlist ADD COLUMN reference TEXT NOT NULL DEFAULT ''",
            ),
            (
                "waitlist",
                "follow_up_status",
                "ALTER TABLE waitlist ADD COLUMN follow_up_status TEXT NOT NULL "
                "DEFAULT 'new' CHECK (follow_up_status IN "
                "('new', 'contacted', 'interested', 'follow_up_required', 'closed'))",
            ),
            (
                "enquiries",
                "admin_status",
                "ALTER TABLE enquiries ADD COLUMN admin_status TEXT NOT NULL "
                "DEFAULT 'new' CHECK (admin_status IN "
                "('new', 'under_review', 'contacted', 'in_progress', 'resolved', 'closed'))",
            ),
        )
        added_columns = set()
        for table, column, statement in migrations:
            columns = {
                row["name"] for row in connection.execute(f"PRAGMA table_info({table})")
            }
            if column not in columns:
                connection.execute(statement)
                added_columns.add((table, column))
        if ("waitlist", "reference") in added_columns:
            rows = connection.execute(
                "SELECT id FROM waitlist WHERE reference = ''"
            ).fetchall()
            for row in rows:
                connection.execute(
                    "UPDATE waitlist SET reference = ? WHERE id = ?",
                    (f"WREN-WL-{row['id'].upper()}", row["id"]),
                )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_waitlist_reference ON waitlist(reference)"
        )
        connection.execute(
            """
            UPDATE email_events SET status = 'failed',
              last_error = 'Delivery process interrupted before completion.'
            WHERE status = 'sending'
            """
        )
        if ("enquiries", "admin_status") in added_columns:
            connection.execute(
                """
                UPDATE enquiries
                SET admin_status = CASE status
                  WHEN 'responded' THEN 'contacted'
                  ELSE status
                END
                """
            )
        connection.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_waitlist_admin_status
              ON waitlist(follow_up_status, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_enquiries_admin_status
              ON enquiries(admin_status, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_admin_audit_created_at
              ON admin_audit_log(created_at DESC);
            """
        )
    finally:
        connection.close()


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def normalize_email(value):
    return value.strip().lower()


def clean_text(value, maximum, minimum=0):
    if not isinstance(value, str):
        return None
    value = value.strip()
    if len(value) < minimum or len(value) > maximum:
        return None
    if any(ord(character) < 32 and character not in "\t\n" for character in value):
        return None
    return value


def valid_email(value):
    if not isinstance(value, str) or len(value) > 254:
        return False
    email = value.strip()
    if email.count("@") != 1 or not EMAIL_PATTERN.fullmatch(email):
        return False
    local_part = email.rsplit("@", 1)[0]
    return (
        len(local_part) <= 64
        and not local_part.startswith(".")
        and not local_part.endswith(".")
        and ".." not in local_part
    )


def valid_mobile(value):
    if value in (None, ""):
        return True
    if not isinstance(value, str) or len(value) > 32:
        return False
    if not re.fullmatch(r"[+0-9().\-\s]{7,32}", value.strip()):
        return False
    return sum(character.isdigit() for character in value) >= 7


def validate_waitlist(data):
    errors = {}
    name = clean_text(data.get("full_name"), 100, 2)
    email = data.get("email")
    city = clean_text(data.get("city"), 100, 2)
    mobile = data.get("mobile", "")
    product = data.get("product_interest")
    message = clean_text(data.get("message", ""), 1000)
    updates_consent = data.get("updates_consent")

    if name is None:
        errors["full_name"] = "Enter your full name (2 to 100 characters)."
    if not valid_email(email):
        errors["email"] = "Enter a valid email address."
    if city is None:
        errors["city"] = "Enter your city (2 to 100 characters)."
    if not valid_mobile(mobile):
        errors["mobile"] = "Enter a valid mobile number or leave it blank."
    if not isinstance(product, str) or product not in PRODUCT_OPTIONS:
        errors["product_interest"] = "Choose a product of interest."
    if message is None:
        errors["message"] = "The optional message is too long."
    if not isinstance(updates_consent, bool):
        errors["updates_consent"] = "Choose whether to receive product updates."
    if not isinstance(data.get("website", ""), str) or data.get("website", ""):
        errors["website"] = "Invalid form submission."

    if errors:
        return None, errors
    return {
        "full_name": name,
        "email": email.strip(),
        "email_normalized": normalize_email(email),
        "mobile": mobile.strip() if mobile else "",
        "city": city,
        "product_interest": product,
        "message": message,
        "updates_consent": int(updates_consent),
    }, {}


def validate_enquiry(data):
    errors = {}
    name = clean_text(data.get("full_name"), 100, 2)
    email = data.get("email")
    mobile = data.get("mobile", "")
    company = clean_text(data.get("company", ""), 160)
    product = data.get("product_interest")
    category = data.get("category")
    message = clean_text(data.get("message"), 3000, 2)
    submission_key = data.get("submission_key")
    privacy_consent = data.get("privacy_consent")

    if name is None:
        errors["full_name"] = "Enter your full name (2 to 100 characters)."
    if not valid_email(email):
        errors["email"] = "Enter a valid email address."
    if not valid_mobile(mobile):
        errors["mobile"] = "Enter a valid mobile number or leave it blank."
    if company is None:
        errors["company"] = "Company or organization must be 160 characters or fewer."
    if not isinstance(product, str) or product not in PRODUCT_OPTIONS:
        errors["product_interest"] = "Choose a product of interest."
    if not isinstance(category, str) or category not in ENQUIRY_CATEGORIES:
        errors["category"] = "Choose an enquiry category."
    if message is None:
        errors["message"] = "Enter a message of 2 to 3,000 characters."
    try:
        parsed_key = uuid.UUID(submission_key)
        if parsed_key.version != 4 or str(parsed_key) != submission_key:
            raise ValueError
    except (AttributeError, TypeError, ValueError):
        errors["submission_key"] = "Refresh the page and try again."
    if privacy_consent is not True:
        errors["privacy_consent"] = "Please agree to the privacy notice."
    if not isinstance(data.get("website", ""), str) or data.get("website", ""):
        errors["website"] = "Invalid form submission."

    if errors:
        return None, errors
    return {
        "full_name": name,
        "email": email.strip(),
        "email_normalized": normalize_email(email),
        "mobile": mobile.strip() if mobile else "",
        "company": company,
        "product_interest": product,
        "category": category,
        "message": message,
        "privacy_consent": 1,
        "submission_key": submission_key,
    }, {}


def security_headers():
    headers = [
        ("X-Content-Type-Options", "nosniff"),
        ("X-Frame-Options", "DENY"),
        ("Referrer-Policy", "no-referrer"),
        ("Permissions-Policy", "camera=(), microphone=(), geolocation=()"),
        (
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; script-src 'self'; "
            "connect-src 'self'; object-src 'none'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'",
        ),
    ]
    if APP_ENV == "production":
        headers.append(("Strict-Transport-Security", "max-age=31536000; includeSubDomains"))
    return headers


def respond(start_response, status, body=b"", content_type="application/json; charset=utf-8", extra=()):
    status_line = f"{status} {HTTPStatus(status).phrase}"
    headers = security_headers() + [
        ("Content-Type", content_type),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
    ]
    headers.extend(extra)
    start_response(status_line, headers)
    return [body if isinstance(body, bytes) else body.encode("utf-8")]


def json_response(start_response, status, payload, extra=()):
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return respond(start_response, status, body, extra=extra)


def request_json(environ):
    content_type = environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        return None, "Send form data as JSON."
    try:
        content_length = int(environ.get("CONTENT_LENGTH", "0"))
    except (TypeError, ValueError):
        return None, "Invalid request size."
    if content_length < 0 or content_length > MAX_BODY_BYTES:
        return None, "Request is too large."
    try:
        raw = environ["wsgi.input"].read(content_length)
        payload = json.loads(raw.decode("utf-8"))
    except (KeyError, UnicodeDecodeError, json.JSONDecodeError):
        return None, "The request could not be read."
    if not isinstance(payload, dict):
        return None, "The request format is invalid."
    return payload, None


def same_origin(environ):
    origin = environ.get("HTTP_ORIGIN", "")
    host = environ.get("HTTP_HOST", "")
    if not origin or not host:
        return False
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return False
    same_host = (
        parsed.netloc.lower() == host.lower()
        and not parsed.username
        and not parsed.password
    )
    return (
        parsed.scheme in {"http", "https"}
        and (APP_ENV != "production" or parsed.scheme == "https")
        and same_host
    )


def address_digest(environ):
    address = environ.get("REMOTE_ADDR", "unknown")
    return hmac.new(
        RATE_LIMIT_SECRET.encode("utf-8"),
        address.encode("utf-8", "replace"),
        hashlib.sha256,
    ).hexdigest()


def take_rate_limit(connection, environ, action, limit=RATE_LIMIT):
    now = int(time.time())
    bucket = now // RATE_WINDOW_SECONDS * RATE_WINDOW_SECONDS
    digest = address_digest(environ)
    connection.execute("BEGIN IMMEDIATE")
    connection.execute("DELETE FROM rate_limits WHERE bucket_start < ?", (now - 86400,))
    row = connection.execute(
        "SELECT bucket_start, hits FROM rate_limits WHERE action = ? AND address_hash = ?",
        (action, digest),
    ).fetchone()
    hits = row["hits"] if row and row["bucket_start"] == bucket else 0
    if hits >= limit:
        connection.rollback()
        return False
    connection.execute(
        """
        INSERT INTO rate_limits(action, address_hash, bucket_start, hits)
        VALUES (?, ?, ?, 1)
        ON CONFLICT(action, address_hash) DO UPDATE SET
          bucket_start = excluded.bucket_start,
          hits = CASE
            WHEN rate_limits.bucket_start = excluded.bucket_start THEN rate_limits.hits + 1
            ELSE 1
          END
        """,
        (action, digest, bucket),
    )
    connection.commit()
    return True


def admin_configuration_ready():
    return (
        bool(ADMIN_USERNAME)
        and len(ADMIN_USERNAME) <= 120
        and is_valid_password_hash(ADMIN_PASSWORD_HASH)
        and len(ADMIN_SESSION_SECRET) >= 32
        and not ADMIN_SESSION_SECRET.startswith("replace-")
    )


def admin_secret_digest(purpose, value):
    return hmac.new(
        ADMIN_SESSION_SECRET.encode("utf-8"),
        f"{purpose}\0{value}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def admin_credential_fingerprint():
    return admin_secret_digest("credential", f"{ADMIN_USERNAME}\0{ADMIN_PASSWORD_HASH}")


def admin_csrf_token(session_token):
    return admin_secret_digest("csrf", session_token)


def admin_session_cookie(value, clear=False):
    max_age = 0 if clear else ADMIN_SESSION_SECONDS
    cookie = (
        f"{ADMIN_SESSION_COOKIE}={value}; Path=/; HttpOnly; "
        f"SameSite=Strict; Max-Age={max_age}"
    )
    if APP_ENV == "production":
        cookie += "; Secure"
    return cookie


def request_admin_session(environ):
    if APP_ENV == "production" and environ.get("wsgi.url_scheme") != "https":
        return None
    try:
        cookies = SimpleCookie()
        cookies.load(environ.get("HTTP_COOKIE", ""))
        morsel = cookies.get(ADMIN_SESSION_COOKIE)
        token = morsel.value if morsel else ""
    except (CookieError, TypeError, ValueError):
        return None
    if not token or len(token) > 128:
        return None

    now = int(time.time())
    token_hash = admin_secret_digest("session", token)
    connection = connect_database()
    try:
        row = connection.execute(
            """
            SELECT username, credential_fingerprint, last_seen_at,
                   idle_expires_at, expires_at
            FROM admin_sessions WHERE token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
        if row is None:
            return None
        fingerprint = admin_credential_fingerprint()
        valid = (
            row["expires_at"] > now
            and row["idle_expires_at"] > now
            and hmac.compare_digest(
                row["username"].encode("utf-8"), ADMIN_USERNAME.encode("utf-8")
            )
            and hmac.compare_digest(row["credential_fingerprint"], fingerprint)
        )
        if not valid:
            connection.execute(
                "DELETE FROM admin_sessions WHERE token_hash = ?", (token_hash,)
            )
            return None
        if now - row["last_seen_at"] >= 60:
            idle_expires_at = min(now + ADMIN_IDLE_SECONDS, row["expires_at"])
            connection.execute(
                """
                UPDATE admin_sessions
                SET last_seen_at = ?, idle_expires_at = ?
                WHERE token_hash = ?
                """,
                (now, idle_expires_at, token_hash),
            )
        return {
            "username": row["username"],
            "expires_at": row["expires_at"],
            "csrf_token": admin_csrf_token(token),
            "token_hash": token_hash,
        }
    finally:
        connection.close()


def record_admin_action(connection, username, action, entity_type, entity_id=""):
    connection.execute(
        """
        INSERT INTO admin_audit_log (
          id, admin_username, action, entity_type, entity_id, created_at
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (str(uuid.uuid4()), username, action, entity_type, entity_id, now_iso()),
    )


def create_admin_session(username):
    now = int(time.time())
    token = secrets.token_urlsafe(32)
    connection = connect_database()
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "DELETE FROM admin_sessions WHERE expires_at <= ? OR idle_expires_at <= ?",
            (now, now),
        )
        connection.execute(
            """
            INSERT INTO admin_sessions (
              token_hash, credential_fingerprint, username, created_at,
              last_seen_at, idle_expires_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                admin_secret_digest("session", token),
                admin_credential_fingerprint(),
                username,
                now,
                now,
                now + ADMIN_IDLE_SECONDS,
                now + ADMIN_SESSION_SECONDS,
            ),
        )
        record_admin_action(connection, username, "login", "session")
        connection.commit()
    except sqlite3.Error:
        connection.rollback()
        raise
    finally:
        connection.close()
    return token, admin_csrf_token(token)


def admin_login_rate_limited(environ, username):
    connection = connect_database()
    try:
        if not take_rate_limit(connection, environ, "admin_login_ip", ADMIN_LOGIN_LIMIT):
            return True
        username_digest = hmac.new(
            RATE_LIMIT_SECRET.encode("utf-8"),
            username.strip().casefold().encode("utf-8", "replace"),
            hashlib.sha256,
        ).hexdigest()
        scoped_environ = dict(environ)
        scoped_environ["REMOTE_ADDR"] = username_digest
        return not take_rate_limit(
            connection,
            scoped_environ,
            "admin_login_account",
            ADMIN_ACCOUNT_LOGIN_LIMIT,
        )
    finally:
        connection.close()


def valid_admin_csrf(environ, session):
    supplied = environ.get("HTTP_X_CSRF_TOKEN", "")
    if not isinstance(supplied, str) or len(supplied) > 128:
        return False
    try:
        return hmac.compare_digest(
            supplied.encode("utf-8"), session["csrf_token"].encode("utf-8")
        )
    except UnicodeError:
        return False


def insert_email_event(
    connection,
    event_type,
    entity_type,
    entity_id,
    reference,
    category,
    recipient,
):
    event_id = str(uuid.uuid4())
    event_key = f"{entity_type}:{entity_id}:{event_type}"
    connection.execute(
        """
        INSERT OR IGNORE INTO email_events (
          id, event_key, event_type, entity_type, entity_id, reference,
          category, recipient, status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
        """,
        (
            event_id,
            event_key,
            event_type,
            entity_type,
            entity_id,
            reference,
            category,
            recipient,
            now_iso(),
        ),
    )
    row = connection.execute(
        "SELECT id FROM email_events WHERE event_key = ?", (event_key,)
    ).fetchone()
    return row["id"]


def queue_lead_emails(
    connection, entity_type, entity_id, reference, recipient, category=""
):
    is_waitlist = entity_type == "waitlist"
    event_ids = [
        insert_email_event(
            connection,
            "waitlist_confirmation" if is_waitlist else "enquiry_confirmation",
            entity_type,
            entity_id,
            reference,
            category,
            recipient,
        )
    ]
    if ADMIN_NOTIFICATION_EMAIL and valid_email(ADMIN_NOTIFICATION_EMAIL):
        event_ids.append(
            insert_email_event(
                connection,
                "admin_waitlist_notification" if is_waitlist else "admin_enquiry_notification",
                entity_type,
                entity_id,
                reference,
                category,
                ADMIN_NOTIFICATION_EMAIL,
            )
        )
    return event_ids


def create_waitlist(data):
    connection = connect_database()
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT id, reference FROM waitlist WHERE email_normalized = ?",
            (data["email_normalized"],),
        ).fetchone()
        if existing:
            connection.commit()
            return existing["reference"], False, []

        record_id = str(uuid.uuid4())
        reference = f"WREN-WL-{record_id.upper()}"
        created_at = now_iso()
        connection.execute(
            """
            INSERT INTO waitlist (
              id, reference, full_name, email, email_normalized, mobile, city,
              product_interest, message, updates_consent, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                reference,
                data["full_name"],
                data["email"],
                data["email_normalized"],
                data["mobile"],
                data["city"],
                data["product_interest"],
                data["message"],
                data["updates_consent"],
                created_at,
            ),
        )
        event_ids = queue_lead_emails(
            connection, "waitlist", record_id, reference, data["email"]
        )
        connection.commit()
        return reference, True, event_ids
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def create_enquiry(data):
    connection = connect_database()
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT reference, created_at FROM enquiries WHERE submission_key = ?",
            (data["submission_key"],),
        ).fetchone()
        if existing:
            connection.commit()
            return existing["reference"], existing["created_at"], True, []

        created = datetime.now(timezone.utc)
        created_at = created.isoformat(timespec="seconds").replace("+00:00", "Z")
        reference = f"WREN-{created:%y%m%d}-{secrets.token_hex(8).upper()}"
        record_id = str(uuid.uuid4())
        connection.execute(
            """
            INSERT INTO enquiries (
              id, reference, submission_key, full_name, email,
              email_normalized, mobile, company, product_interest, category,
              message, privacy_consent, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?)
            """,
            (
                record_id,
                reference,
                data["submission_key"],
                data["full_name"],
                data["email"],
                data["email_normalized"],
                data["mobile"],
                data["company"],
                data["product_interest"],
                data["category"],
                data["message"],
                data["privacy_consent"],
                created_at,
            ),
        )
        event_ids = queue_lead_emails(
            connection,
            "enquiries",
            record_id,
            reference,
            data["email"],
            data["category"],
        )
        connection.commit()
        return reference, created_at, False, event_ids
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def unsubscribe_token(record_id):
    return hmac.new(
        RATE_LIMIT_SECRET.encode("utf-8"),
        f"wren-unsubscribe\0{record_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def load_email_context(connection, event):
    table = "waitlist" if event["entity_type"] == "waitlist" else "enquiries"
    row = connection.execute(
        f"SELECT * FROM {table} WHERE id = ?", (event["entity_id"],)
    ).fetchone()
    if row is None:
        raise ValueError("Related lead record is unavailable.")
    context = dict(row)
    if event["entity_type"] == "waitlist" and context["updates_consent"]:
        context["unsubscribe_token"] = unsubscribe_token(event["entity_id"])
    return context


def deliver_email_event(event_id, retry=False):
    if not EMAIL_ENABLED:
        return "pending", "Email delivery is disabled."
    if EMAIL_PROVIDER not in {"test", "smtp"}:
        return "pending", "Email provider configuration is invalid."

    connection = connect_database()
    try:
        connection.execute("BEGIN IMMEDIATE")
        event = connection.execute(
            "SELECT * FROM email_events WHERE id = ?", (event_id,)
        ).fetchone()
        if event is None:
            connection.rollback()
            return "missing", "Email event was not found."
        failed_retry = retry and event["status"] == "failed"
        if retry:
            if not failed_retry and not (
                event["status"] == "pending" and event["attempt_count"] == 0
            ):
                connection.rollback()
                return event["status"], "Only pending or failed notifications can be retried."
            if failed_retry and event["retry_count"] >= EMAIL_MAX_RETRIES:
                connection.rollback()
                return "failed", "The retry limit has been reached."
        elif event["status"] != "pending":
            connection.rollback()
            return event["status"], "This notification has already been attempted."

        context = load_email_context(connection, event)
        subject, html_body, text_body = render_email(
            event, context, public_site_url=PUBLIC_SITE_URL
        )
        attempt_time = now_iso()
        connection.execute(
            """
            UPDATE email_events SET status = 'sending', attempt_count = attempt_count + 1,
              retry_count = retry_count + ?, last_attempt_at = ?, last_error = ''
            WHERE id = ?
            """,
            (1 if failed_retry else 0, attempt_time, event_id),
        )
        connection.commit()
        event = dict(event)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    try:
        sender = configured_sender(EMAIL_PROVIDER)
        message = build_message(sender, event["recipient"], event_id, subject, html_body, text_body)
        result_status = deliver(
            message,
            event_id,
            EMAIL_PROVIDER,
            {
                "preview_dir": str(EMAIL_PREVIEW_DIR),
                "smtp_host": os.environ.get("SMTP_HOST", ""),
                "smtp_port": int(os.environ.get("SMTP_PORT", "587")),
                "smtp_user": os.environ.get("SMTP_USER", ""),
                "smtp_password": os.environ.get("SMTP_PASSWORD", ""),
                "smtp_ssl": os.environ.get("SMTP_SSL", "").lower() in {"1", "true", "yes"},
                "smtp_starttls": os.environ.get("SMTP_STARTTLS", "true").lower()
                in {"1", "true", "yes", "on"},
                "timeout": 10,
            },
        )
        error_message = ""
    except Exception as error:
        logging.error("Email delivery failed (%s).", type(error).__name__)
        result_status = "failed"
        error_message = "Email transport failed; review server configuration."

    connection = connect_database()
    try:
        connection.execute(
            "UPDATE email_events SET status = ?, transport = ?, last_error = ? WHERE id = ?",
            (result_status, EMAIL_PROVIDER, error_message, event_id),
        )
    finally:
        connection.close()
    return result_status, error_message


def dispatch_email_events(event_ids):
    for event_id in event_ids:
        try:
            deliver_email_event(event_id)
        except Exception as error:
            logging.error("Email event processing failed (%s).", type(error).__name__)


def list_admin_email_events(limit=200):
    connection = connect_database()
    try:
        stale_before = (
            datetime.now(timezone.utc)
            - timedelta(seconds=EMAIL_SENDING_TIMEOUT_SECONDS)
        ).isoformat(timespec="seconds").replace("+00:00", "Z")
        connection.execute(
            """
            UPDATE email_events
            SET status = 'failed',
                last_error = 'Delivery attempt ended without a recorded result.'
            WHERE status = 'sending' AND last_attempt_at <> '' AND last_attempt_at < ?
            """,
            (stale_before,),
        )
        rows = connection.execute(
            """
            SELECT id, event_type, reference, category, recipient, status, transport,
              attempt_count, retry_count, created_at, last_attempt_at
            FROM email_events ORDER BY created_at DESC, id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["retry_available"] = (
                EMAIL_ENABLED
                and EMAIL_PROVIDER in {"test", "smtp"}
                and (
                    (
                        item["status"] == "failed"
                        and item["retry_count"] < EMAIL_MAX_RETRIES
                    )
                    or (
                        item["status"] == "pending"
                        and item["attempt_count"] == 0
                    )
                )
            )
            items.append(item)
        return {"ok": True, "items": items}
    finally:
        connection.close()


def handle_admin_email_retry(start_response, event_id, session):
    record_id = validate_admin_record_id(event_id)
    if not record_id:
        return json_error(start_response, 404, "Email notification not found.")
    try:
        status, message = deliver_email_event(record_id, retry=True)
        not_attempted_messages = {
            "Only pending or failed notifications can be retried.",
            "The retry limit has been reached.",
        }
        if status in {"sent", "captured", "failed"} and message not in not_attempted_messages:
            connection = connect_database()
            try:
                connection.execute("BEGIN IMMEDIATE")
                record_admin_action(
                    connection,
                    session["username"],
                    "email_retry",
                    "email_event",
                    record_id,
                )
                connection.commit()
            finally:
                connection.close()
        if status in {"sent", "captured"} and not message:
            return json_response(
                start_response, 200, {"ok": True, "status": status}
            )
        if status == "failed":
            if "retry limit" in message:
                return json_error(start_response, 409, message)
            return json_error(
                start_response, 503, "The notification could not be sent. It remains available for a later retry."
            )
        return json_error(start_response, 409, "This notification is not ready to retry.")
    except (sqlite3.Error, OSError) as error:
        logging.error("Admin email retry failed (%s).", type(error).__name__)
        return json_error(start_response, 503, "Could not retry this notification.")


def handle_unsubscribe(environ, start_response):
    if not same_origin(environ):
        return json_error(start_response, 403, "This request could not be verified.")
    payload, request_error = request_json(environ)
    if request_error:
        return json_error(start_response, 400, request_error)
    record_id = payload.get("record")
    token = payload.get("token")
    if (
        not isinstance(record_id, str)
        or validate_admin_record_id(record_id) is None
        or not isinstance(token, str)
        or not re.fullmatch(r"[a-fA-F0-9]{64}", token)
        or not hmac.compare_digest(token, unsubscribe_token(record_id))
    ):
        return json_error(start_response, 400, "This preference link is invalid or expired.")
    try:
        connection = connect_database()
        try:
            connection.execute(
                "UPDATE waitlist SET updates_consent = 0 WHERE id = ?",
                (record_id,),
            )
        finally:
            connection.close()
        return json_response(
            start_response, 200, {"ok": True, "message": "Your product update preference has been saved."}
        )
    except (sqlite3.Error, OSError) as error:
        logging.error("Unsubscribe preference update failed (%s).", type(error).__name__)
        return json_error(start_response, 503, "Could not save this preference. Please try again.")


def json_error(start_response, status, message, errors=None):
    payload = {"ok": False, "message": message}
    if errors:
        payload["errors"] = errors
    return json_response(start_response, status, payload)


def handle_waitlist(environ, start_response):
    if not same_origin(environ):
        return json_error(start_response, 403, "This request could not be verified.")
    try:
        connection = connect_database()
        try:
            if not take_rate_limit(connection, environ, "waitlist"):
                return json_error(start_response, 429, "Too many attempts. Please try again shortly.")
        finally:
            connection.close()
    except (sqlite3.Error, OSError) as error:
        logging.error("Lead database rate-limit operation failed (%s).", type(error).__name__)
        return json_error(start_response, 503, "We could not save this request. Please try again later.")
    payload, request_error = request_json(environ)
    if request_error:
        return json_error(start_response, 400, request_error)
    validated, errors = validate_waitlist(payload)
    if errors:
        return json_error(start_response, 422, "Please review the highlighted fields.", errors)
    try:
        reference, inserted, event_ids = create_waitlist(validated)
        if inserted:
            dispatch_email_events(event_ids)
        return json_response(start_response, 201, {
            "ok": True,
            "reference": reference,
            "duplicate": not inserted,
            "message": "Your waitlist request has been received. If this email is already registered, we will keep one entry.",
        })
    except (sqlite3.Error, OSError) as error:
        logging.error("Lead database operation failed (%s).", type(error).__name__)
        return json_error(start_response, 503, "We could not save this request. Please try again later.")


def handle_enquiry(environ, start_response):
    if not same_origin(environ):
        return json_error(start_response, 403, "This request could not be verified.")
    try:
        connection = connect_database()
        try:
            if not take_rate_limit(
                connection, environ, "enquiry", limit=ENQUIRY_RATE_LIMIT
            ):
                return json_error(
                    start_response, 429, "Too many attempts. Please try again shortly."
                )
        finally:
            connection.close()
    except (sqlite3.Error, OSError) as error:
        logging.error("Enquiry database rate-limit operation failed (%s).", type(error).__name__)
        return json_error(
            start_response, 503, "We could not save this request. Please try again later."
        )

    payload, request_error = request_json(environ)
    if request_error:
        return json_error(start_response, 400, request_error)
    validated, errors = validate_enquiry(payload)
    if errors:
        return json_error(start_response, 422, "Please review the highlighted fields.", errors)
    try:
        reference, created_at, duplicate, event_ids = create_enquiry(validated)
        if not duplicate:
            dispatch_email_events(event_ids)
        return json_response(start_response, 200 if duplicate else 201, {
            "ok": True,
            "reference": reference,
            "created_at": created_at,
            "duplicate": duplicate,
            "message": "Your enquiry has been recorded.",
        })
    except (sqlite3.Error, OSError) as error:
        logging.error("Enquiry database operation failed (%s).", type(error).__name__)
        return json_error(
            start_response, 503, "We could not save this request. Please try again later."
        )


def parse_admin_filters(payload, kind):
    if not isinstance(payload, dict):
        return None, {"filters": "Filter values must be an object."}

    errors = {}
    try:
        page = payload.get("page", 1)
        if isinstance(page, bool):
            raise ValueError
        page = int(page)
        if page < 1 or page > 1_000_000:
            raise ValueError
    except (TypeError, ValueError):
        page = 1
        errors["page"] = "Choose a valid page."

    try:
        per_page = payload.get("per_page", 25)
        if isinstance(per_page, bool):
            raise ValueError
        per_page = int(per_page)
        if per_page not in {10, 25, 50, 100}:
            raise ValueError
    except (TypeError, ValueError):
        per_page = 25
        errors["per_page"] = "Choose a supported page size."

    query = clean_text(payload.get("q", ""), 120)
    if query is None:
        errors["q"] = "Search must be 120 characters or fewer."

    product = payload.get("product", "")
    if not isinstance(product, str) or (product and product not in PRODUCT_OPTIONS):
        errors["product"] = "Choose a valid product filter."

    category = payload.get("category", "")
    if not isinstance(category, str) or (
        category and category not in ENQUIRY_CATEGORIES
    ):
        errors["category"] = "Choose a valid enquiry category."

    statuses = WAITLIST_STATUSES if kind == "waitlist" else ADMIN_ENQUIRY_STATUSES
    status = payload.get("status", "")
    if not isinstance(status, str) or (status and status not in statuses):
        errors["status"] = "Choose a valid status filter."

    dates = {}
    for key in ("date_from", "date_to"):
        value = payload.get(key, "")
        if not value:
            dates[key] = ""
            continue
        try:
            dates[key] = datetime.strptime(value, "%Y-%m-%d").date().isoformat()
        except (TypeError, ValueError):
            errors[key] = "Use a valid date."
            dates[key] = ""
    if dates.get("date_from") and dates.get("date_to"):
        if dates["date_from"] > dates["date_to"]:
            errors["date_to"] = "End date must be on or after the start date."

    sort_options = (
        {"created_at", "full_name", "email", "city", "product_interest", "status"}
        if kind == "waitlist"
        else {"created_at", "full_name", "email", "product_interest", "category", "status"}
    )
    sort = payload.get("sort", "created_at")
    if not isinstance(sort, str) or sort not in sort_options:
        errors["sort"] = "Choose a supported sort field."
        sort = "created_at"
    direction_value = payload.get("direction", "desc")
    direction = direction_value.lower() if isinstance(direction_value, str) else ""
    if direction not in {"asc", "desc"}:
        errors["direction"] = "Choose ascending or descending order."
        direction = "desc"

    scope = payload.get("scope", "")
    allowed_scopes = {"", "vehicle", "shock_absorber", "partnerships", "general"}
    if kind != "enquiries":
        allowed_scopes = {""}
    if not isinstance(scope, str) or scope not in allowed_scopes:
        errors["scope"] = "Choose a valid enquiry section."
        scope = ""

    if errors:
        return None, errors
    return {
        "page": page,
        "per_page": per_page,
        "q": query,
        "product": product,
        "category": category,
        "status": status,
        "date_from": dates["date_from"],
        "date_to": dates["date_to"],
        "sort": sort,
        "direction": direction,
        "scope": scope,
    }, {}


def admin_where_clause(kind, filters, extra_category=""):
    conditions = []
    values = []
    if kind == "waitlist":
        table = "waitlist"
        status_column = "follow_up_status"
    else:
        table = "enquiries"
        status_column = "admin_status"

    if filters["q"]:
        pattern = f"%{filters['q']}%"
        searchable = (
            ("full_name", "email", "mobile", "city")
            if kind == "waitlist"
            else ("full_name", "email", "mobile", "company", "message", "reference")
        )
        conditions.append("(" + " OR ".join(f"{column} LIKE ?" for column in searchable) + ")")
        values.extend([pattern] * len(searchable))
    if filters["product"]:
        conditions.append("product_interest = ?")
        values.append(filters["product"])
    if kind == "enquiries" and filters["category"]:
        conditions.append("category = ?")
        values.append(filters["category"])
    if filters["status"]:
        conditions.append(f"{status_column} = ?")
        values.append(filters["status"])
    if filters["date_from"]:
        conditions.append("created_at >= ?")
        values.append(filters["date_from"] + "T00:00:00")
    if filters["date_to"]:
        end_date = datetime.strptime(filters["date_to"], "%Y-%m-%d").date()
        end_date = end_date.fromordinal(end_date.toordinal() + 1).isoformat()
        conditions.append("created_at < ?")
        values.append(end_date + "T00:00:00")

    scope = filters.get("scope", "")
    if kind == "enquiries":
        scope_categories = {
            "vehicle": ("electric_vehicle",),
            "shock_absorber": ("regenerative_shock_absorber",),
            "partnerships": (
                "business_partnership",
                "manufacturer_collaboration",
                "research_development",
                "dealership_distribution",
            ),
            "general": ("general",),
        }
        scoped_categories = scope_categories.get(scope, ())
        if extra_category:
            scoped_categories = (extra_category,)
        if scoped_categories:
            placeholders = ", ".join("?" for _ in scoped_categories)
            conditions.append(f"category IN ({placeholders})")
            values.extend(scoped_categories)
    elif extra_category == "vehicle":
        conditions.append("product_interest IN ('vehicle', 'both')")
    elif extra_category == "shock_absorber":
        conditions.append("product_interest IN ('shock_absorber', 'both')")

    return table, (" WHERE " + " AND ".join(conditions) if conditions else ""), values


def list_admin_records(kind, filters, extra_category=""):
    table, where, values = admin_where_clause(kind, filters, extra_category)
    status_column = "follow_up_status" if kind == "waitlist" else "admin_status"
    sort_columns = {
        "created_at": "created_at",
        "full_name": "full_name",
        "email": "email",
        "city": "city",
        "product_interest": "product_interest",
        "status": status_column,
        "category": "category",
    }
    order_by = sort_columns[filters["sort"]]
    columns = (
        "id, full_name, email, mobile, city, product_interest, created_at, "
        "updates_consent, follow_up_status"
        if kind == "waitlist"
        else (
            "id, reference, full_name, email, mobile, company, product_interest, "
            "category, created_at, admin_status"
        )
    )
    connection = connect_database()
    try:
        total = connection.execute(
            f"SELECT COUNT(*) FROM {table}{where}", values
        ).fetchone()[0]
        pages = max(1, (total + filters["per_page"] - 1) // filters["per_page"])
        page = min(filters["page"], pages)
        rows = connection.execute(
            f"""
            SELECT {columns} FROM {table}{where}
            ORDER BY {order_by} {filters['direction'].upper()}, id ASC
            LIMIT ? OFFSET ?
            """,
            (*values, filters["per_page"], (page - 1) * filters["per_page"]),
        ).fetchall()
        records = []
        for row in rows:
            record = dict(row)
            if kind == "waitlist":
                record["reference"] = f"WREN-WL-{record['id'].upper()}"
            records.append(record)
        return {
            "ok": True,
            "items": records,
            "pagination": {
                "page": page,
                "per_page": filters["per_page"],
                "total": total,
                "pages": pages,
            },
        }
    finally:
        connection.close()


def admin_record_detail(kind, record_id):
    table = "waitlist" if kind == "waitlist" else "enquiries"
    notes_table = "waitlist_notes" if kind == "waitlist" else "enquiry_notes"
    foreign_key = "waitlist_id" if kind == "waitlist" else "enquiry_id"
    columns = (
        "id, full_name, email, mobile, city, product_interest, message, "
        "updates_consent, follow_up_status, created_at"
        if kind == "waitlist"
        else (
            "id, reference, full_name, email, mobile, company, product_interest, "
            "category, message, privacy_consent, admin_status, created_at"
        )
    )
    connection = connect_database()
    try:
        row = connection.execute(
            f"SELECT {columns} FROM {table} WHERE id = ?", (record_id,)
        ).fetchone()
        if row is None:
            return None
        result = dict(row)
        if kind == "waitlist":
            result["reference"] = f"WREN-WL-{result['id'].upper()}"
        result["notes"] = [
            dict(note)
            for note in connection.execute(
                f"""
                SELECT admin_username, note, created_at FROM {notes_table}
                WHERE {foreign_key} = ? ORDER BY created_at DESC, id DESC
                """,
                (record_id,),
            ).fetchall()
        ]
        return result
    finally:
        connection.close()


def dashboard_overview():
    now = datetime.now(timezone.utc)
    today = now.date().isoformat()
    this_month = now.strftime("%Y-%m")
    month_keys = []
    month_index = now.year * 12 + now.month - 1
    for offset in range(5, -1, -1):
        year, month = divmod(month_index - offset, 12)
        month_keys.append(f"{year:04d}-{month + 1:02d}")
    first_month = month_keys[0]
    connection = connect_database()
    try:
        waitlist = connection.execute(
            """
            SELECT COUNT(*) AS total,
              SUM(CASE WHEN product_interest = 'vehicle' THEN 1 ELSE 0 END) AS vehicle,
              SUM(CASE WHEN product_interest = 'shock_absorber' THEN 1 ELSE 0 END) AS shock_absorber,
              SUM(CASE WHEN product_interest = 'both' THEN 1 ELSE 0 END) AS both_products,
              SUM(CASE WHEN substr(created_at, 1, 10) = ? THEN 1 ELSE 0 END) AS today,
              SUM(CASE WHEN substr(created_at, 1, 7) = ? THEN 1 ELSE 0 END) AS this_month
            FROM waitlist
            """,
            (today, this_month),
        ).fetchone()
        enquiries = connection.execute(
            """
            SELECT COUNT(*) AS total,
              SUM(CASE WHEN admin_status = 'new' THEN 1 ELSE 0 END) AS new,
              SUM(CASE WHEN category = 'business_partnership' THEN 1 ELSE 0 END) AS business_partnership,
              SUM(CASE WHEN category = 'research_development' THEN 1 ELSE 0 END) AS research_development
            FROM enquiries
            """
        ).fetchone()
        waitlist_trend = {
            row["month"]: row["count"]
            for row in connection.execute(
                """
                SELECT substr(created_at, 1, 7) AS month, COUNT(*) AS count
                FROM waitlist
                WHERE substr(created_at, 1, 7) >= ?
                GROUP BY substr(created_at, 1, 7)
                """,
                (first_month,),
            ).fetchall()
        }
        enquiry_trend = {
            row["month"]: row["count"]
            for row in connection.execute(
                """
                SELECT substr(created_at, 1, 7) AS month, COUNT(*) AS count
                FROM enquiries
                WHERE substr(created_at, 1, 7) >= ?
                GROUP BY substr(created_at, 1, 7)
                """,
                (first_month,),
            ).fetchall()
        }
    finally:
        connection.close()

    def count_value(row, name):
        return row[name] or 0

    return {
        "waitlist": {
            "total": count_value(waitlist, "total"),
            "vehicle": count_value(waitlist, "vehicle"),
            "shock_absorber": count_value(waitlist, "shock_absorber"),
            "both": count_value(waitlist, "both_products"),
            "today": count_value(waitlist, "today"),
            "this_month": count_value(waitlist, "this_month"),
        },
        "enquiries": {
            "total": count_value(enquiries, "total"),
            "new": count_value(enquiries, "new"),
            "business_partnership": count_value(enquiries, "business_partnership"),
            "research_development": count_value(enquiries, "research_development"),
        },
        "trends": [
            {
                "month": month,
                "waitlist": waitlist_trend.get(month, 0),
                "enquiries": enquiry_trend.get(month, 0),
            }
            for month in month_keys
        ],
        "as_of": now_iso(),
    }


def admin_request_filters(environ, kind, fixed_scope=""):
    query = parse_qs(environ.get("QUERY_STRING", ""), keep_blank_values=True)
    payload = {}
    for key, values in query.items():
        payload[key] = values[0] if len(values) == 1 else values
    if fixed_scope:
        payload["scope"] = fixed_scope
    return parse_admin_filters(payload, kind)


def handle_admin_login(environ, start_response):
    if APP_ENV == "production" and environ.get("wsgi.url_scheme") != "https":
        return json_error(start_response, 403, "This request could not be verified.")
    if not same_origin(environ):
        return json_error(start_response, 403, "This request could not be verified.")
    if not admin_configuration_ready():
        return json_error(start_response, 503, "Administrator access is not configured.")
    payload, request_error = request_json(environ)
    if request_error:
        return json_error(start_response, 400, request_error)

    username = payload.get("username")
    password = payload.get("password")
    username_for_limit = username[:120] if isinstance(username, str) else ""
    try:
        if admin_login_rate_limited(environ, username_for_limit):
            return json_error(start_response, 429, "Too many attempts. Try again later.")
    except (sqlite3.Error, OSError) as error:
        logging.error("Admin login rate-limit operation failed (%s).", type(error).__name__)
        return json_error(start_response, 503, "Administrator access is temporarily unavailable.")

    try:
        username_valid = (
            isinstance(username, str)
            and len(username) <= 120
            and hmac.compare_digest(
                username.encode("utf-8"), ADMIN_USERNAME.encode("utf-8")
            )
        )
    except UnicodeError:
        username_valid = False
    password_valid = (
        isinstance(password, str)
        and len(password) <= 1024
        and verify_admin_password(password, ADMIN_PASSWORD_HASH)
    )
    if not username_valid or not password_valid:
        return json_error(start_response, 401, "The username or password is incorrect.")

    try:
        token, csrf_token = create_admin_session(ADMIN_USERNAME)
        return json_response(
            start_response,
            200,
            {
                "ok": True,
                "username": ADMIN_USERNAME,
                "csrf_token": csrf_token,
                "expires_at": int(time.time()) + ADMIN_SESSION_SECONDS,
                "expires_in": ADMIN_SESSION_SECONDS,
            },
            extra=(("Set-Cookie", admin_session_cookie(token)),),
        )
    except (sqlite3.Error, OSError) as error:
        logging.error("Admin session creation failed (%s).", type(error).__name__)
        return json_error(start_response, 503, "Administrator access is temporarily unavailable.")


def handle_admin_logout(environ, start_response):
    if not same_origin(environ):
        return json_error(start_response, 403, "This request could not be verified.")
    try:
        session = request_admin_session(environ) if admin_configuration_ready() else None
        if session and not valid_admin_csrf(environ, session):
            return json_error(start_response, 403, "This request could not be verified.")
        if session:
            connection = connect_database()
            try:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(
                    "DELETE FROM admin_sessions WHERE token_hash = ?",
                    (session["token_hash"],),
                )
                record_admin_action(
                    connection, session["username"], "logout", "session"
                )
                connection.commit()
            except sqlite3.Error:
                connection.rollback()
                raise
            finally:
                connection.close()
        return json_response(
            start_response,
            200,
            {"ok": True},
            extra=(("Set-Cookie", admin_session_cookie("", clear=True)),),
        )
    except (sqlite3.Error, OSError) as error:
        logging.error("Admin logout operation failed (%s).", type(error).__name__)
        return json_error(start_response, 503, "Could not complete logout.")


def validate_admin_record_id(record_id):
    try:
        parsed = uuid.UUID(record_id)
        return str(parsed) if parsed.version == 4 else None
    except (AttributeError, TypeError, ValueError):
        return None


def handle_admin_record_update(environ, start_response, kind, record_id, session):
    if not same_origin(environ) or not valid_admin_csrf(environ, session):
        return json_error(start_response, 403, "This request could not be verified.")
    payload, request_error = request_json(environ)
    if request_error:
        return json_error(start_response, 400, request_error)

    status_key = "follow_up_status" if kind == "waitlist" else "status"
    allowed_statuses = WAITLIST_STATUSES if kind == "waitlist" else ADMIN_ENQUIRY_STATUSES
    status = payload.get(status_key)
    note = payload.get("note")
    if status is None and note is None:
        return json_error(start_response, 422, "Choose a status or add an internal note.")
    if status is not None and (
        not isinstance(status, str) or status not in allowed_statuses
    ):
        return json_error(
            start_response,
            422,
            "Choose a valid status.",
            {status_key: "Choose one of the available statuses."},
        )
    if note is not None:
        note = clean_text(note, 2000, 1)
        if note is None:
            return json_error(
                start_response,
                422,
                "Review the internal note.",
                {"note": "Internal notes must contain 1 to 2,000 valid characters."},
            )

    table = "waitlist" if kind == "waitlist" else "enquiries"
    notes_table = "waitlist_notes" if kind == "waitlist" else "enquiry_notes"
    foreign_key = "waitlist_id" if kind == "waitlist" else "enquiry_id"
    try:
        connection = connect_database()
        try:
            connection.execute("BEGIN IMMEDIATE")
            exists = connection.execute(
                f"SELECT 1 FROM {table} WHERE id = ?", (record_id,)
            ).fetchone()
            if exists is None:
                connection.rollback()
                return json_error(start_response, 404, "Record not found.")
            if status is not None:
                column = "follow_up_status" if kind == "waitlist" else "admin_status"
                connection.execute(
                    f"UPDATE {table} SET {column} = ? WHERE id = ?",
                    (status, record_id),
                )
            if note is not None:
                connection.execute(
                    f"""
                    INSERT INTO {notes_table} (
                      id, {foreign_key}, admin_username, note, created_at
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (str(uuid.uuid4()), record_id, session["username"], note, now_iso()),
                )
            record_admin_action(
                connection,
                session["username"],
                "record_update",
                kind,
                record_id,
            )
            connection.commit()
        except sqlite3.Error:
            connection.rollback()
            raise
        finally:
            connection.close()
        return json_response(start_response, 200, {"ok": True})
    except (sqlite3.Error, OSError) as error:
        logging.error("Admin record update failed (%s).", type(error).__name__)
        return json_error(start_response, 503, "Could not save the record update.")


def csv_safe_value(value):
    text = "" if value is None else str(value)
    if re.match(r"^[\s\ufeff]*[=+\-@]", text):
        return "'" + text
    return text


def handle_admin_export(environ, start_response, session):
    query = parse_qs(environ.get("QUERY_STRING", ""), keep_blank_values=True)
    export_type_values = query.get("type", [""])
    export_type = export_type_values[0] if len(export_type_values) == 1 else ""
    allowed_types = {
        "waitlist",
        "vehicle",
        "shock_absorber",
        "enquiries",
        "partnerships",
        "filtered",
    }
    if export_type not in allowed_types:
        return json_error(start_response, 400, "Choose a valid export type.")

    kind = "waitlist" if export_type in {"waitlist", "vehicle", "shock_absorber"} else "enquiries"
    filters, errors = admin_request_filters(environ, kind)
    if errors:
        return json_error(start_response, 422, "Review the export filters.", errors)
    extra_category = ""
    if export_type == "vehicle":
        filters["scope"] = ""
        extra_category = "vehicle"
    elif export_type == "shock_absorber":
        filters["scope"] = ""
        extra_category = "shock_absorber"
    elif export_type == "partnerships":
        filters["scope"] = "partnerships"
    elif export_type == "filtered":
        requested_kind = query.get("kind", [""])[0]
        if requested_kind not in {"waitlist", "enquiries"}:
            return json_error(start_response, 400, "Choose a valid record type.")
        kind = requested_kind
        filters, errors = admin_request_filters(environ, kind)
        if errors:
            return json_error(start_response, 422, "Review the export filters.", errors)

    connection = None
    try:
        connection = connect_database()
        table, where, values = admin_where_clause(kind, filters, extra_category)
        rows = connection.execute(
            f"SELECT * FROM {table}{where} ORDER BY created_at DESC, id ASC", values
        ).fetchall()
        if kind == "waitlist":
            fields = [
                "reference", "full_name", "email", "mobile", "city",
                "product_interest", "created_at", "updates_consent",
                "follow_up_status", "message",
            ]
        else:
            fields = [
                "reference", "full_name", "email", "mobile", "company",
                "product_interest", "category", "message", "privacy_consent",
                "created_at", "admin_status",
            ]
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            record = dict(row)
            if kind == "waitlist":
                record["reference"] = f"WREN-WL-{record['id'].upper()}"
            writer.writerow({field: csv_safe_value(record.get(field)) for field in fields})
        connection.execute("BEGIN IMMEDIATE")
        record_admin_action(
            connection,
            session["username"],
            "export",
            kind,
            export_type,
        )
        connection.commit()
    except (sqlite3.Error, OSError) as error:
        if connection is not None:
            connection.rollback()
        logging.error("Admin export failed (%s).", type(error).__name__)
        return json_error(start_response, 503, "Could not prepare the export.")
    finally:
        if connection is not None:
            connection.close()

    filename = f"wren-{export_type}-{datetime.now(timezone.utc):%Y%m%d}.csv"
    return respond(
        start_response,
        200,
        output.getvalue().encode("utf-8-sig"),
        "text/csv; charset=utf-8",
        extra=(("Content-Disposition", f'attachment; filename="{filename}"'),),
    )


def handle_admin_api(environ, start_response, path, method):
    if path == "/api/admin/login" and method == "POST":
        return handle_admin_login(environ, start_response)
    if path == "/api/admin/logout" and method == "POST":
        return handle_admin_logout(environ, start_response)
    if not admin_configuration_ready():
        return json_error(start_response, 503, "Administrator access is not configured.")
    try:
        session = request_admin_session(environ)
    except (sqlite3.Error, OSError) as error:
        logging.error("Admin session lookup failed (%s).", type(error).__name__)
        return json_error(start_response, 503, "Administrator access is temporarily unavailable.")
    if session is None:
        return json_error(start_response, 401, "Administrator authentication is required.")
    if method not in {"GET", "HEAD"}:
        if not same_origin(environ) or not valid_admin_csrf(environ, session):
            return json_error(start_response, 403, "This request could not be verified.")

    if path == "/api/admin/session" and method in {"GET", "HEAD"}:
        return json_response(
            start_response,
            200,
            {
                "ok": True,
                "username": session["username"],
                "csrf_token": session["csrf_token"],
                "expires_at": session["expires_at"],
            },
        )
    if path == "/api/admin/overview" and method in {"GET", "HEAD"}:
        try:
            return json_response(
                start_response, 200, {"ok": True, "overview": dashboard_overview()}
            )
        except (sqlite3.Error, OSError) as error:
            logging.error("Admin overview query failed (%s).", type(error).__name__)
            return json_error(start_response, 503, "Could not load dashboard statistics.")
    if path == "/api/admin/email-events" and method in {"GET", "HEAD"}:
        try:
            return json_response(start_response, 200, list_admin_email_events())
        except (sqlite3.Error, OSError) as error:
            logging.error("Admin email event query failed (%s).", type(error).__name__)
            return json_error(start_response, 503, "Could not load email notifications.")
    email_retry_match = re.fullmatch(
        r"/api/admin/email-events/([0-9a-fA-F-]{36})/retry", path
    )
    if email_retry_match and method == "POST":
        return handle_admin_email_retry(
            start_response, email_retry_match.group(1), session
        )
    if path == "/api/admin/export" and method == "GET":
        return handle_admin_export(environ, start_response, session)

    if path == "/api/admin/waitlist" and method == "GET":
        filters, errors = admin_request_filters(environ, "waitlist")
        if errors:
            return json_error(start_response, 422, "Review the filters.", errors)
        try:
            return json_response(start_response, 200, list_admin_records("waitlist", filters))
        except (sqlite3.Error, OSError) as error:
            logging.error("Admin waitlist query failed (%s).", type(error).__name__)
            return json_error(start_response, 503, "Could not load waitlist records.")
    if path == "/api/admin/enquiries" and method == "GET":
        filters, errors = admin_request_filters(environ, "enquiries")
        if errors:
            return json_error(start_response, 422, "Review the filters.", errors)
        try:
            return json_response(start_response, 200, list_admin_records("enquiries", filters))
        except (sqlite3.Error, OSError) as error:
            logging.error("Admin enquiry query failed (%s).", type(error).__name__)
            return json_error(start_response, 503, "Could not load enquiry records.")

    match = re.fullmatch(
        r"/api/admin/(waitlist|enquiries)/([0-9a-fA-F-]{36})(/update)?", path
    )
    if match:
        kind, supplied_id, update_suffix = match.groups()
        record_id = validate_admin_record_id(supplied_id)
        if record_id is None:
            return json_error(start_response, 404, "Record not found.")
        if update_suffix and method == "POST":
            return handle_admin_record_update(
                environ, start_response, kind, record_id, session
            )
        if not update_suffix and method in {"GET", "HEAD"}:
            try:
                detail = admin_record_detail(kind, record_id)
                if detail is None:
                    return json_error(start_response, 404, "Record not found.")
                return json_response(start_response, 200, {"ok": True, "record": detail})
            except (sqlite3.Error, OSError) as error:
                logging.error("Admin record detail query failed (%s).", type(error).__name__)
                return json_error(start_response, 503, "Could not load this record.")
    return json_error(start_response, 404, "Not found.")


def static_response(environ, start_response, path):
    path = unquote(path)
    if path == "/admin":
        path = "/admin.html"
    if path == "/unsubscribe":
        path = "/unsubscribe.html"
    if path in {"", "/"}:
        path = "/index.html"
    candidate = (ROOT / path.lstrip("/")).resolve()
    try:
        relative = candidate.relative_to(ROOT)
    except ValueError:
        return json_error(start_response, 404, "Not found.")
    allowed_suffixes = {
        ".html", ".css", ".js", ".jpg", ".jpeg", ".png", ".webp", ".svg",
        ".ico", ".mp4", ".webm", ".pdf", ".woff", ".woff2",
    }
    if (
        not candidate.is_file()
        or any(part.startswith(".") for part in relative.parts)
        or relative.parts[0] in {"data", "tests", "__pycache__"}
        or candidate.suffix.lower() not in allowed_suffixes
    ):
        return json_error(start_response, 404, "Not found.")
    try:
        body = candidate.read_bytes()
    except OSError:
        return json_error(start_response, 404, "Not found.")
    content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
    if content_type.startswith("text/") or content_type in {
        "application/javascript", "application/json", "image/svg+xml"
    }:
        content_type += "; charset=utf-8"
    return respond(start_response, 200, body, content_type)


def application(environ, start_response):
    global DATABASE_INITIALIZED
    if not DATABASE_INITIALIZED:
        try:
            initialize_database()
            DATABASE_INITIALIZED = True
        except (sqlite3.Error, OSError) as error:
            logging.error("Lead database initialization failed (%s).", type(error).__name__)
            return json_error(start_response, 503, "The waitlist service is temporarily unavailable.")

    method = environ.get("REQUEST_METHOD", "GET").upper()
    path = environ.get("PATH_INFO", "/")

    if path == "/api/waitlist" and method == "POST":
        return handle_waitlist(environ, start_response)
    if path == "/api/enquiries" and method == "POST":
        return handle_enquiry(environ, start_response)
    if path == "/api/unsubscribe" and method == "POST":
        return handle_unsubscribe(environ, start_response)
    if path.startswith("/api/admin/"):
        return handle_admin_api(environ, start_response, path, method)
    if path.startswith("/api/"):
        return json_error(start_response, 404, "Not found.")
    if method not in {"GET", "HEAD"}:
        return json_error(start_response, 405, "Method not allowed.")
    response = static_response(environ, start_response, path)
    if method == "HEAD" and response:
        return [b""]
    return response


def main():
    validate_startup_configuration()
    initialize_database()
    global DATABASE_INITIALIZED
    DATABASE_INITIALIZED = True
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    print(f"Wren website and API listening on http://{host}:{port}")
    with make_server(host, port, application) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nStopping local Wren server.")


if __name__ == "__main__":
    main()
