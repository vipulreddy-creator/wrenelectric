import io
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import server


class WaitlistApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.previous_db_path = server.DB_PATH
        self.previous_secret = server.RATE_LIMIT_SECRET
        self.previous_email_enabled = server.EMAIL_ENABLED
        server.DB_PATH = Path(self.temp_dir.name) / "test-leads.sqlite3"
        server.RATE_LIMIT_SECRET = "test-only-rate-limit-secret"
        server.EMAIL_ENABLED = False
        server.initialize_database()
        self.ip_counter = 0

    def tearDown(self):
        server.DB_PATH = self.previous_db_path
        server.RATE_LIMIT_SECRET = self.previous_secret
        server.EMAIL_ENABLED = self.previous_email_enabled
        self.temp_dir.cleanup()

    def post_waitlist(
        self,
        payload,
        *,
        origin="http://127.0.0.1:8000",
        remote_addr=None,
    ):
        self.ip_counter += 1
        body = json.dumps(payload).encode("utf-8")
        environ = {
            "REQUEST_METHOD": "POST",
            "PATH_INFO": "/api/waitlist",
            "QUERY_STRING": "",
            "CONTENT_TYPE": "application/json",
            "CONTENT_LENGTH": str(len(body)),
            "HTTP_HOST": "127.0.0.1:8000",
            "HTTP_ORIGIN": origin,
            "REMOTE_ADDR": remote_addr or f"192.0.2.{self.ip_counter}",
            "wsgi.url_scheme": "http",
            "wsgi.input": io.BytesIO(body),
        }
        response_meta = {}

        def start_response(status, headers):
            response_meta["status"] = status
            response_meta["headers"] = dict(headers)

        response_body = b"".join(server.application(environ, start_response))
        return response_meta, json.loads(response_body)

    def payload(self, **overrides):
        data = {
            "full_name": "Test Visitor",
            "email": "visitor@example.com",
            "mobile": "",
            "city": "Test City",
            "product_interest": "vehicle",
            "message": "",
            "updates_consent": True,
            "website": "",
        }
        data.update(overrides)
        return data

    def count_waitlist(self):
        with closing(sqlite3.connect(server.DB_PATH)) as connection:
            return connection.execute("SELECT COUNT(*) FROM waitlist").fetchone()[0]

    def test_valid_registration_is_persisted(self):
        meta, response = self.post_waitlist(self.payload())

        self.assertTrue(meta["status"].startswith("201"))
        self.assertTrue(response["ok"])
        self.assertEqual(self.count_waitlist(), 1)
        with closing(sqlite3.connect(server.DB_PATH)) as connection:
            row = connection.execute(
                "SELECT full_name, email_normalized, city, product_interest, updates_consent "
                "FROM waitlist"
            ).fetchone()
        self.assertEqual(
            row,
            ("Test Visitor", "visitor@example.com", "Test City", "vehicle", 1),
        )

    def test_invalid_email_is_rejected_without_storage(self):
        meta, response = self.post_waitlist(self.payload(email="not-an-email"))

        self.assertTrue(meta["status"].startswith("422"))
        self.assertIn("email", response["errors"])
        self.assertEqual(self.count_waitlist(), 0)

    def test_invalid_mobile_and_excessive_fields_are_rejected(self):
        invalid_payloads = (
            self.payload(full_name=""),
            self.payload(mobile="not a phone"),
            self.payload(full_name="A" * 101),
            self.payload(city="C" * 101),
            self.payload(message="M" * 1001),
        )
        for payload in invalid_payloads:
            with self.subTest(payload_length=len(json.dumps(payload))):
                meta, response = self.post_waitlist(payload)
                self.assertTrue(meta["status"].startswith("422"))
                self.assertFalse(response["ok"])
        self.assertEqual(self.count_waitlist(), 0)

    def test_request_body_limit_rejects_excessive_json(self):
        meta, response = self.post_waitlist(
            self.payload(extra_field="x" * server.MAX_BODY_BYTES)
        )

        self.assertTrue(meta["status"].startswith("400"))
        self.assertIn("too large", response["message"])
        self.assertEqual(self.count_waitlist(), 0)

    def test_duplicate_email_is_case_insensitive_and_not_reinserted(self):
        first_meta, _ = self.post_waitlist(self.payload())
        second_meta, second_response = self.post_waitlist(
            self.payload(
                full_name="Different Visitor",
                email="VISITOR@EXAMPLE.COM",
                city="Different City",
                product_interest="both",
                updates_consent=False,
            )
        )

        self.assertTrue(first_meta["status"].startswith("201"))
        self.assertTrue(second_meta["status"].startswith("201"))
        self.assertTrue(second_response["ok"])
        self.assertEqual(self.count_waitlist(), 1)
        with closing(sqlite3.connect(server.DB_PATH)) as connection:
            stored = connection.execute(
                "SELECT full_name, city, product_interest, updates_consent "
                "FROM waitlist"
            ).fetchone()
        self.assertEqual(stored, ("Test Visitor", "Test City", "vehicle", 1))

    def test_concurrent_duplicate_registrations_store_one_record_and_event(self):
        payload = self.payload(email="concurrent@example.com")

        def submit(address):
            return self.post_waitlist(payload, remote_addr=address)

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(
                executor.map(submit, ("198.51.100.10", "198.51.100.11"))
            )

        self.assertTrue(all(meta["status"].startswith("201") for meta, _ in responses))
        self.assertEqual(self.count_waitlist(), 1)
        with closing(sqlite3.connect(server.DB_PATH)) as connection:
            event_count = connection.execute(
                "SELECT COUNT(*) FROM email_events"
            ).fetchone()[0]
        self.assertEqual(event_count, 1)

    def test_invalid_product_and_malformed_consent_are_rejected(self):
        for invalid_fields in (
            {"product_interest": ["vehicle"]},
            {"updates_consent": "yes"},
        ):
            with self.subTest(invalid_fields=invalid_fields):
                meta, response = self.post_waitlist(self.payload(**invalid_fields))
                self.assertTrue(meta["status"].startswith("422"))
                self.assertFalse(response["ok"])
        self.assertEqual(self.count_waitlist(), 0)

    def test_waitlist_registration_allows_declining_optional_product_updates(self):
        meta, response = self.post_waitlist(self.payload(updates_consent=False))

        self.assertTrue(meta["status"].startswith("201"))
        self.assertTrue(response["ok"])
        with closing(sqlite3.connect(server.DB_PATH)) as connection:
            stored_consent = connection.execute(
                "SELECT updates_consent FROM waitlist"
            ).fetchone()[0]
        self.assertEqual(stored_consent, 0)

    def test_database_write_failure_returns_service_unavailable(self):
        with patch.object(
            server,
            "create_waitlist",
            side_effect=sqlite3.OperationalError("test-only database failure"),
        ):
            meta, response = self.post_waitlist(self.payload())

        self.assertTrue(meta["status"].startswith("503"))
        self.assertFalse(response["ok"])
        self.assertIn("could not save", response["message"])
        self.assertEqual(self.count_waitlist(), 0)

    def test_honeypot_and_cross_origin_requests_are_rejected(self):
        honey_meta, _ = self.post_waitlist(self.payload(website="bot-filled"))
        origin_meta, _ = self.post_waitlist(
            self.payload(email="another@example.com"),
            origin="https://attacker.example",
        )

        self.assertTrue(honey_meta["status"].startswith("422"))
        self.assertTrue(origin_meta["status"].startswith("403"))
        self.assertEqual(self.count_waitlist(), 0)

    def test_rate_limit_blocks_ninth_attempt_in_window(self):
        statuses = [
            self.post_waitlist(
                self.payload(),
                remote_addr="192.0.2.42",
            )[0]["status"]
            for _ in range(server.RATE_LIMIT + 1)
        ]

        self.assertTrue(all(status.startswith("201") for status in statuses[:-1]))
        self.assertTrue(statuses[-1].startswith("429"))
        self.assertEqual(self.count_waitlist(), 1)

    def test_private_files_are_not_served_and_admin_api_is_gated(self):
        for path in (
            "/server.py",
            "/schema.sql",
            "/api/admin/leads",
            "/../.env",
            "/%2e%2e%2f.env",
            "/data/email-preview/message.eml",
        ):
            with self.subTest(path=path):
                environ = {
                    "REQUEST_METHOD": "GET",
                    "PATH_INFO": path,
                    "QUERY_STRING": "",
                    "wsgi.url_scheme": "http",
                }
                response_meta = {}

                def start_response(status, headers):
                    response_meta["status"] = status

                server.application(environ, start_response)
                expected = ("401", "404", "503") if path.startswith("/api/admin/") else ("404",)
                self.assertTrue(response_meta["status"].startswith(expected))


if __name__ == "__main__":
    unittest.main()
