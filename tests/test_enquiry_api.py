import io
import json
import sqlite3
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import server


class EnquiryApiTests(unittest.TestCase):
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

    def post_enquiry(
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
            "PATH_INFO": "/api/enquiries",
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
            "company": "",
            "product_interest": "vehicle",
            "category": "electric_vehicle",
            "message": "I would like to learn more about the vehicle.",
            "privacy_consent": True,
            "submission_key": str(uuid.uuid4()),
            "website": "",
        }
        data.update(overrides)
        return data

    def stored_enquiries(self):
        with closing(sqlite3.connect(server.DB_PATH)) as connection:
            return connection.execute(
                "SELECT reference, product_interest, category, status, created_at "
                "FROM enquiries ORDER BY rowid"
            ).fetchall()

    def test_vehicle_enquiry_is_persisted_with_reference_and_status(self):
        meta, response = self.post_enquiry(self.payload())

        self.assertTrue(meta["status"].startswith("201"))
        self.assertTrue(response["ok"])
        self.assertRegex(response["reference"], r"^WREN-\d{6}-[A-F0-9]{16}$")
        self.assertTrue(response["created_at"].endswith("Z"))
        self.assertEqual(
            self.stored_enquiries()[0][1:4],
            ("vehicle", "electric_vehicle", "new"),
        )
        self.assertNotIn("email", response)
        self.assertNotIn("full_name", response)

    def test_shock_absorber_and_business_partnership_are_stored(self):
        shock_meta, _ = self.post_enquiry(
            self.payload(
                email="shock@example.com",
                product_interest="shock_absorber",
                category="regenerative_shock_absorber",
            )
        )
        business_meta, _ = self.post_enquiry(
            self.payload(
                email="partner@example.com",
                company="Example Mobility",
                product_interest="both",
                category="business_partnership",
            )
        )

        self.assertTrue(shock_meta["status"].startswith("201"))
        self.assertTrue(business_meta["status"].startswith("201"))
        self.assertEqual(
            [row[1:3] for row in self.stored_enquiries()],
            [
                ("shock_absorber", "regenerative_shock_absorber"),
                ("both", "business_partnership"),
            ],
        )

    def test_all_enquiry_categories_are_accepted(self):
        for index, category in enumerate(sorted(server.ENQUIRY_CATEGORIES)):
            with self.subTest(category=category):
                meta, _ = self.post_enquiry(
                    self.payload(
                        email=f"visitor{index}@example.com",
                        category=category,
                    )
                )
                self.assertTrue(meta["status"].startswith("201"))

    def test_invalid_email_missing_fields_and_missing_consent_are_rejected(self):
        invalid_payloads = (
            self.payload(email="not-an-email"),
            self.payload(full_name=""),
            self.payload(message=""),
            self.payload(privacy_consent=False),
            self.payload(category="unsupported"),
            self.payload(mobile="not a phone"),
            self.payload(full_name="N" * 101),
            self.payload(company="C" * 161),
            self.payload(message="M" * 3001),
        )
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                meta, response = self.post_enquiry(payload)
                self.assertTrue(meta["status"].startswith("422"))
                self.assertFalse(response["ok"])
        self.assertEqual(self.stored_enquiries(), [])

    def test_request_body_limit_rejects_excessive_json(self):
        meta, response = self.post_enquiry(
            self.payload(extra_field="x" * server.MAX_BODY_BYTES)
        )

        self.assertTrue(meta["status"].startswith("400"))
        self.assertIn("too large", response["message"])
        self.assertEqual(self.stored_enquiries(), [])

    def test_replayed_submission_key_returns_same_reference_without_duplicate(self):
        payload = self.payload()
        first_meta, first_response = self.post_enquiry(payload)
        replay_meta, replay_response = self.post_enquiry(payload)

        self.assertTrue(first_meta["status"].startswith("201"))
        self.assertTrue(replay_meta["status"].startswith("200"))
        self.assertEqual(first_response["reference"], replay_response["reference"])
        self.assertTrue(replay_response["duplicate"])
        self.assertEqual(len(self.stored_enquiries()), 1)

    def test_concurrent_replayed_submission_stores_one_enquiry_and_event(self):
        payload = self.payload(submission_key=str(uuid.uuid4()))

        def submit(address):
            return self.post_enquiry(payload, remote_addr=address)

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(
                executor.map(submit, ("198.51.100.20", "198.51.100.21"))
            )

        self.assertEqual(
            sorted(meta["status"].split()[0] for meta, _ in responses),
            ["200", "201"],
        )
        self.assertEqual(len({body["reference"] for _, body in responses}), 1)
        self.assertEqual(len(self.stored_enquiries()), 1)
        with closing(sqlite3.connect(server.DB_PATH)) as connection:
            event_count = connection.execute(
                "SELECT COUNT(*) FROM email_events"
            ).fetchone()[0]
        self.assertEqual(event_count, 1)

    def test_honeypot_and_cross_origin_requests_are_rejected(self):
        honeypot_meta, _ = self.post_enquiry(self.payload(website="bot-filled"))
        origin_meta, _ = self.post_enquiry(
            self.payload(email="cross-origin@example.com"),
            origin="https://attacker.example",
        )

        self.assertTrue(honeypot_meta["status"].startswith("422"))
        self.assertTrue(origin_meta["status"].startswith("403"))
        self.assertEqual(self.stored_enquiries(), [])

    def test_rate_limit_blocks_sixth_request_in_window(self):
        statuses = [
            self.post_enquiry(
                self.payload(
                    email=f"visitor{index}@example.com",
                    submission_key=str(uuid.uuid4()),
                ),
                remote_addr="192.0.2.42",
            )[0]["status"]
            for index in range(server.ENQUIRY_RATE_LIMIT + 1)
        ]

        self.assertTrue(all(status.startswith("201") for status in statuses[:-1]))
        self.assertTrue(statuses[-1].startswith("429"))

    def test_database_write_failure_returns_service_unavailable(self):
        with patch.object(
            server,
            "create_enquiry",
            side_effect=sqlite3.OperationalError("test-only database failure"),
        ):
            meta, response = self.post_enquiry(self.payload())

        self.assertTrue(meta["status"].startswith("503"))
        self.assertFalse(response["ok"])
        self.assertIn("could not save", response["message"])

    def test_enquiry_records_have_no_public_listing_route(self):
        environ = {
            "REQUEST_METHOD": "GET",
            "PATH_INFO": "/api/enquiries",
            "QUERY_STRING": "",
            "wsgi.url_scheme": "http",
        }
        response_meta = {}

        def start_response(status, headers):
            response_meta["status"] = status

        server.application(environ, start_response)
        self.assertTrue(response_meta["status"].startswith("404"))


if __name__ == "__main__":
    unittest.main()
