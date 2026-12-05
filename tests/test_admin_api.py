import csv
import io
import json
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import server
from admin_passwords import hash_admin_password


class AdminApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password = "Fictional-Test-Admin-Password-2026"
        cls.password_hash = hash_admin_password(cls.password)

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.previous = {
            "DB_PATH": server.DB_PATH,
            "RATE_LIMIT_SECRET": server.RATE_LIMIT_SECRET,
            "ADMIN_USERNAME": server.ADMIN_USERNAME,
            "ADMIN_PASSWORD_HASH": server.ADMIN_PASSWORD_HASH,
            "ADMIN_SESSION_SECRET": server.ADMIN_SESSION_SECRET,
            "DATABASE_INITIALIZED": server.DATABASE_INITIALIZED,
        }
        server.DB_PATH = Path(self.temp_dir.name) / "admin-test.sqlite3"
        server.RATE_LIMIT_SECRET = "test-only-admin-rate-secret"
        server.ADMIN_USERNAME = "test-admin"
        server.ADMIN_PASSWORD_HASH = self.password_hash
        server.ADMIN_SESSION_SECRET = "test-only-admin-session-secret-0123456789"
        server.DATABASE_INITIALIZED = False
        server.initialize_database()
        server.DATABASE_INITIALIZED = True
        self.ip_counter = 1

    def tearDown(self):
        for name, value in self.previous.items():
            setattr(server, name, value)
        self.temp_dir.cleanup()

    def request(
        self,
        path,
        *,
        method="GET",
        payload=None,
        cookie="",
        csrf="",
        query="",
        origin="http://127.0.0.1:8000",
        remote_addr=None,
    ):
        body = json.dumps(payload).encode("utf-8") if payload is not None else b""
        environ = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "QUERY_STRING": query,
            "CONTENT_TYPE": "application/json",
            "CONTENT_LENGTH": str(len(body)),
            "HTTP_HOST": "127.0.0.1:8000",
            "HTTP_ORIGIN": origin,
            "HTTP_COOKIE": cookie,
            "HTTP_X_CSRF_TOKEN": csrf,
            "REMOTE_ADDR": remote_addr or f"192.0.2.{self.ip_counter}",
            "wsgi.url_scheme": "http",
            "wsgi.input": io.BytesIO(body),
        }
        self.ip_counter += 1
        meta = {}

        def start_response(status, headers):
            meta["status"] = status
            meta["headers"] = dict(headers)

        body_bytes = b"".join(server.application(environ, start_response))
        if meta["headers"].get("Content-Type", "").startswith("application/json"):
            response = json.loads(body_bytes or b"{}")
        else:
            response = body_bytes
        return meta, response

    def login(self):
        meta, payload = self.request(
            "/api/admin/login",
            method="POST",
            payload={"username": "test-admin", "password": self.password},
        )
        self.assertTrue(meta["status"].startswith("200"))
        return meta["headers"]["Set-Cookie"].split(";", 1)[0], payload["csrf_token"]

    def add_waitlist(self, name="Fictional Visitor", product="vehicle", email="visitor@example.test"):
        return server.create_waitlist(
            {
                "full_name": name,
                "email": email,
                "email_normalized": email.lower(),
                "mobile": "+1 555 010 2040",
                "city": "Example City",
                "product_interest": product,
                "message": "",
                "updates_consent": 1,
            }
        )

    def add_enquiry(self, category="business_partnership"):
        return server.create_enquiry(
            {
                "submission_key": str(uuid.uuid4()),
                "full_name": "Fictional Partner",
                "email": "partner@example.test",
                "email_normalized": "partner@example.test",
                "mobile": "",
                "company": "Example Organization",
                "product_interest": "both",
                "category": category,
                "message": "Fictional enquiry for admin tests.",
                "privacy_consent": 1,
            }
        )

    def test_login_invalid_password_and_unauthorized_data_api(self):
        meta, _ = self.request("/api/admin/overview")
        self.assertTrue(meta["status"].startswith("401"))

        meta, _ = self.request(
            "/api/admin/login",
            method="POST",
            payload={"username": "test-admin", "password": "not-the-password"},
        )
        self.assertTrue(meta["status"].startswith("401"))

        cookie, csrf = self.login()
        meta, payload = self.request("/api/admin/session", cookie=cookie)
        self.assertTrue(meta["status"].startswith("200"))
        self.assertEqual(payload["username"], "test-admin")
        self.assertEqual(payload["csrf_token"], csrf)

    def test_admin_route_and_export_require_authentication(self):
        meta = {}

        def start_response(status, headers):
            meta["status"] = status
            meta["headers"] = dict(headers)

        body = b"".join(server.static_response({}, start_response, "/admin"))
        self.assertTrue(meta["status"].startswith("200"))
        self.assertEqual(meta["headers"]["Cache-Control"], "no-store")
        self.assertEqual(meta["headers"]["X-Frame-Options"], "DENY")
        self.assertIn(b'id="login-form"', body)
        self.assertIn(b'id="admin-app"', body)
        self.assertIn(b'name="robots" content="noindex, nofollow"', body)

        meta, _ = self.request(
            "/api/admin/export",
            query="type=waitlist",
        )
        self.assertTrue(meta["status"].startswith("401"))
        self.assertEqual(meta["headers"]["Cache-Control"], "no-store")

    def test_production_login_rejects_non_https_requests(self):
        previous_environment = server.APP_ENV
        server.APP_ENV = "production"
        try:
            meta, _ = self.request(
                "/api/admin/login",
                method="POST",
                payload={"username": "test-admin", "password": self.password},
                origin="https://127.0.0.1:8000",
            )
        finally:
            server.APP_ENV = previous_environment
        self.assertTrue(meta["status"].startswith("403"))

    def test_existing_phase_6_database_migrates_additively(self):
        original_path = server.DB_PATH
        legacy_path = Path(self.temp_dir.name) / "legacy-leads.sqlite3"
        server.DB_PATH = legacy_path
        connection = sqlite3.connect(legacy_path)
        try:
            connection.executescript(
                """
                CREATE TABLE waitlist (
                  id TEXT PRIMARY KEY,
                  full_name TEXT NOT NULL,
                  email TEXT NOT NULL,
                  email_normalized TEXT NOT NULL UNIQUE,
                  mobile TEXT NOT NULL DEFAULT '',
                  city TEXT NOT NULL,
                  product_interest TEXT NOT NULL,
                  message TEXT NOT NULL DEFAULT '',
                  updates_consent INTEGER NOT NULL,
                  created_at TEXT NOT NULL
                );
                CREATE TABLE enquiries (
                  id TEXT PRIMARY KEY,
                  reference TEXT NOT NULL UNIQUE,
                  submission_key TEXT NOT NULL UNIQUE,
                  full_name TEXT NOT NULL,
                  email TEXT NOT NULL,
                  email_normalized TEXT NOT NULL,
                  mobile TEXT NOT NULL DEFAULT '',
                  company TEXT NOT NULL DEFAULT '',
                  product_interest TEXT NOT NULL,
                  category TEXT NOT NULL,
                  message TEXT NOT NULL,
                  privacy_consent INTEGER NOT NULL,
                  status TEXT NOT NULL,
                  created_at TEXT NOT NULL
                );
                """
            )
            connection.execute(
                """
                INSERT INTO waitlist (
                  id, full_name, email, email_normalized, city, product_interest,
                  updates_consent, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    "Legacy Visitor",
                    "legacy@example.test",
                    "legacy@example.test",
                    "Example City",
                    "vehicle",
                    1,
                    "2026-01-01T00:00:00Z",
                ),
            )
            connection.execute(
                """
                INSERT INTO enquiries (
                  id, reference, submission_key, full_name, email, email_normalized,
                  product_interest, category, message, privacy_consent, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    "WREN-260101-LEGACY0000000000",
                    str(uuid.uuid4()),
                    "Legacy Enquirer",
                    "legacy-enquiry@example.test",
                    "legacy-enquiry@example.test",
                    "vehicle",
                    "electric_vehicle",
                    "Legacy message",
                    1,
                    "responded",
                    "2026-01-01T00:00:00Z",
                ),
            )
            connection.commit()
        finally:
            connection.close()
        try:
            server.initialize_database()
            migrated = server.connect_database()
            try:
                waitlist_status = migrated.execute(
                    "SELECT follow_up_status FROM waitlist"
                ).fetchone()["follow_up_status"]
                enquiry_status = migrated.execute(
                    "SELECT admin_status FROM enquiries"
                ).fetchone()["admin_status"]
                self.assertEqual(waitlist_status, "new")
                self.assertEqual(enquiry_status, "contacted")
                tables = {
                    row["name"]
                    for row in migrated.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    ).fetchall()
                }
                self.assertTrue({"admin_sessions", "admin_audit_log", "enquiry_notes"} <= tables)
            finally:
                migrated.close()
        finally:
            server.DB_PATH = original_path

    def test_login_rate_limit_blocks_sixth_attempt(self):
        statuses = []
        for _ in range(server.ADMIN_LOGIN_LIMIT + 1):
            meta, _ = self.request(
                "/api/admin/login",
                method="POST",
                payload={"username": "test-admin", "password": "incorrect"},
                remote_addr="192.0.2.77",
            )
            statuses.append(meta["status"])
        self.assertTrue(all(status.startswith("401") for status in statuses[:-1]))
        self.assertTrue(statuses[-1].startswith("429"))

    def test_login_account_limit_applies_across_source_addresses(self):
        with patch.object(server, "verify_admin_password", return_value=False):
            for index in range(server.ADMIN_ACCOUNT_LOGIN_LIMIT):
                meta, _ = self.request(
                    "/api/admin/login",
                    method="POST",
                    payload={"username": "test-admin", "password": "incorrect"},
                    remote_addr=f"198.51.100.{index + 1}",
                )
                self.assertTrue(meta["status"].startswith("401"))
            meta, _ = self.request(
                "/api/admin/login",
                method="POST",
                payload={"username": "test-admin", "password": "incorrect"},
                remote_addr="203.0.113.99",
            )
        self.assertTrue(meta["status"].startswith("429"))

    def test_lists_search_filters_pagination_updates_and_notes(self):
        self.add_waitlist(email="vehicle@example.test")
        self.add_waitlist(
            "Fictional Shock Lead",
            product="shock_absorber",
            email="shock@example.test",
        )
        enquiry_result = self.add_enquiry()
        general_result = self.add_enquiry(category="general")
        connection = server.connect_database()
        try:
            enquiry_id = connection.execute(
                "SELECT id FROM enquiries WHERE reference = ?", (enquiry_result[0],)
            ).fetchone()["id"]
            general_id = connection.execute(
                "SELECT id FROM enquiries WHERE reference = ?", (general_result[0],)
            ).fetchone()["id"]
        finally:
            connection.close()
        cookie, csrf = self.login()

        meta, payload = self.request(
            "/api/admin/waitlist",
            cookie=cookie,
            query="q=Shock&page=1&per_page=10",
        )
        self.assertTrue(meta["status"].startswith("200"))
        self.assertEqual(len(payload["items"]), 1)
        self.assertEqual(payload["items"][0]["full_name"], "Fictional Shock Lead")
        waitlist_id = payload["items"][0]["id"]

        meta, payload = self.request(
            "/api/admin/enquiries",
            cookie=cookie,
            query="scope=partnerships&category=business_partnership",
        )
        self.assertTrue(meta["status"].startswith("200"))
        self.assertEqual(len(payload["items"]), 1)
        self.assertEqual(payload["items"][0]["reference"], enquiry_result[0])
        meta, payload = self.request(
            "/api/admin/enquiries", cookie=cookie, query="scope=general"
        )
        self.assertTrue(meta["status"].startswith("200"))
        self.assertEqual([item["id"] for item in payload["items"]], [general_id])

        meta, _ = self.request(
            f"/api/admin/waitlist/{waitlist_id}/update",
            method="POST",
            cookie=cookie,
            csrf=csrf,
            payload={"follow_up_status": "interested", "note": "Fictional follow-up note."},
        )
        self.assertTrue(meta["status"].startswith("200"))
        meta, payload = self.request(
            f"/api/admin/waitlist/{waitlist_id}", cookie=cookie
        )
        self.assertTrue(meta["status"].startswith("200"))
        self.assertEqual(payload["record"]["follow_up_status"], "interested")
        self.assertEqual(payload["record"]["notes"][0]["note"], "Fictional follow-up note.")
        self.assertEqual(payload["record"]["full_name"], "Fictional Shock Lead")

        meta, _ = self.request(
            f"/api/admin/enquiries/{enquiry_id}/update",
            method="POST",
            cookie=cookie,
            csrf=csrf,
            payload={"status": "under_review", "note": "Internal review started."},
        )
        self.assertTrue(meta["status"].startswith("200"))
        _, detail = self.request(f"/api/admin/enquiries/{enquiry_id}", cookie=cookie)
        self.assertEqual(detail["record"]["admin_status"], "under_review")
        self.assertEqual(detail["record"]["message"], "Fictional enquiry for admin tests.")
        self.assertEqual(detail["record"]["notes"][0]["note"], "Internal review started.")

    def test_dashboard_statistics_and_csv_formula_injection_protection(self):
        self.add_waitlist(
            "=HYPERLINK(\"https://example.test\",\"test\")",
            product="both",
            email="formula@example.test",
        )
        self.add_waitlist("Fictional Vehicle Lead", email="vehicle@example.test")
        self.add_enquiry("business_partnership")
        self.add_enquiry("research_development")
        cookie, _ = self.login()

        meta, payload = self.request("/api/admin/overview", cookie=cookie)
        self.assertTrue(meta["status"].startswith("200"))
        overview = payload["overview"]
        self.assertEqual(overview["waitlist"]["total"], 2)
        self.assertEqual(overview["waitlist"]["both"], 1)
        self.assertEqual(overview["waitlist"]["vehicle"], 1)
        self.assertEqual(overview["enquiries"]["total"], 2)
        self.assertEqual(overview["enquiries"]["business_partnership"], 1)
        self.assertEqual(overview["enquiries"]["research_development"], 1)
        self.assertEqual(len(overview["trends"]), 6)

        meta, body = self.request(
            "/api/admin/export", cookie=cookie, query="type=waitlist"
        )
        self.assertTrue(meta["status"].startswith("200"))
        rows = list(csv.DictReader(io.StringIO(body.decode("utf-8-sig"))))
        formula_row = next(row for row in rows if row["email"] == "formula@example.test")
        self.assertTrue(formula_row["full_name"].startswith("'="))
        meta, vehicle_body = self.request(
            "/api/admin/export", cookie=cookie, query="type=vehicle"
        )
        self.assertTrue(meta["status"].startswith("200"))
        vehicle_rows = list(csv.DictReader(io.StringIO(vehicle_body.decode("utf-8-sig"))))
        self.assertEqual(len(vehicle_rows), 2)

    def test_csv_formula_prefixes_after_whitespace_are_neutralized(self):
        for value in (
            "=1+1",
            "\t=1+1",
            "\u2003+1",
            "\ufeff-1",
            " @SUM(A1:A2)",
        ):
            with self.subTest(value=value):
                self.assertEqual(server.csv_safe_value(value), "'" + value)
        self.assertEqual(server.csv_safe_value("ordinary text"), "ordinary text")

    def test_pagination_and_invalid_filter_values(self):
        for index in range(11):
            self.add_waitlist(
                f"Fictional Visitor {index}",
                email=f"visitor{index}@example.test",
            )
        cookie, _ = self.login()
        meta, first = self.request(
            "/api/admin/waitlist", cookie=cookie, query="page=1&per_page=10&sort=full_name"
        )
        self.assertTrue(meta["status"].startswith("200"))
        self.assertEqual(len(first["items"]), 10)
        self.assertEqual(first["pagination"]["total"], 11)
        meta, injection_like_query = self.request(
            "/api/admin/waitlist",
            cookie=cookie,
            query="q=%27%20OR%201%3D1--",
        )
        self.assertTrue(meta["status"].startswith("200"))
        self.assertEqual(injection_like_query["items"], [])
        meta, second = self.request(
            "/api/admin/waitlist", cookie=cookie, query="page=2&per_page=10&sort=full_name"
        )
        self.assertTrue(meta["status"].startswith("200"))
        self.assertEqual(len(second["items"]), 1)
        self.assertNotEqual(first["items"][0]["id"], second["items"][0]["id"])
        meta, _ = self.request(
            "/api/admin/waitlist", cookie=cookie, query="product=%5B%5D"
        )
        self.assertTrue(meta["status"].startswith("422"))

    def test_csrf_expiration_and_logout(self):
        cookie, csrf = self.login()
        _, payload = self.request("/api/admin/waitlist", cookie=cookie)
        self.assertEqual(payload["pagination"]["total"], 0)
        meta, _ = self.request(
            "/api/admin/logout", method="POST", cookie=cookie, payload={}
        )
        self.assertTrue(meta["status"].startswith("403"))

        meta, _ = self.request(
            "/api/admin/logout",
            method="POST",
            cookie=cookie,
            csrf=csrf,
            payload={},
        )
        self.assertTrue(meta["status"].startswith("200"))
        meta, _ = self.request("/api/admin/overview", cookie=cookie)
        self.assertTrue(meta["status"].startswith("401"))

        expired_cookie, _ = self.login()
        token = expired_cookie.split("=", 1)[1]
        token_hash = server.admin_secret_digest("session", token)
        connection = server.connect_database()
        try:
            connection.execute(
                "UPDATE admin_sessions SET expires_at = 1 WHERE token_hash = ?",
                (token_hash,),
            )
        finally:
            connection.close()
        meta, _ = self.request("/api/admin/session", cookie=expired_cookie)
        self.assertTrue(meta["status"].startswith("401"))


if __name__ == "__main__":
    unittest.main()
