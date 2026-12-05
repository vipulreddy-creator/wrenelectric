import io
import json
import os
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from pathlib import Path
from unittest.mock import patch

import email_service
import server
from admin_passwords import hash_admin_password


class EmailSystemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_password = "Fictional-Email-Admin-Password-2026"
        cls.admin_hash = hash_admin_password(cls.admin_password)

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.previous = {
            "DB_PATH": server.DB_PATH,
            "RATE_LIMIT_SECRET": server.RATE_LIMIT_SECRET,
            "EMAIL_ENABLED": server.EMAIL_ENABLED,
            "EMAIL_PROVIDER": server.EMAIL_PROVIDER,
            "EMAIL_PREVIEW_DIR": server.EMAIL_PREVIEW_DIR,
            "ADMIN_NOTIFICATION_EMAIL": server.ADMIN_NOTIFICATION_EMAIL,
            "PUBLIC_SITE_URL": server.PUBLIC_SITE_URL,
            "ADMIN_USERNAME": server.ADMIN_USERNAME,
            "ADMIN_PASSWORD_HASH": server.ADMIN_PASSWORD_HASH,
            "ADMIN_SESSION_SECRET": server.ADMIN_SESSION_SECRET,
            "DATABASE_INITIALIZED": server.DATABASE_INITIALIZED,
        }
        root = Path(self.temp_dir.name)
        server.DB_PATH = root / "test.sqlite3"
        server.RATE_LIMIT_SECRET = "fictional-email-test-secret"
        server.EMAIL_ENABLED = True
        server.EMAIL_PROVIDER = "test"
        server.EMAIL_PREVIEW_DIR = root / "email-preview"
        server.ADMIN_NOTIFICATION_EMAIL = ""
        server.PUBLIC_SITE_URL = "https://wren.example.test"
        server.ADMIN_USERNAME = "email-test-admin"
        server.ADMIN_PASSWORD_HASH = self.admin_hash
        server.ADMIN_SESSION_SECRET = "fictional-email-test-admin-secret-012345"
        server.DATABASE_INITIALIZED = False
        server.initialize_database()
        server.DATABASE_INITIALIZED = True
        self.request_count = 0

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
        origin="http://127.0.0.1:8000",
    ):
        body = json.dumps(payload).encode("utf-8") if payload is not None else b""
        environ = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "QUERY_STRING": "",
            "CONTENT_TYPE": "application/json",
            "CONTENT_LENGTH": str(len(body)),
            "HTTP_HOST": "127.0.0.1:8000",
            "HTTP_ORIGIN": origin,
            "HTTP_COOKIE": cookie,
            "HTTP_X_CSRF_TOKEN": csrf,
            "REMOTE_ADDR": f"192.0.2.{(self.request_count % 250) + 1}",
            "wsgi.url_scheme": "http",
            "wsgi.input": io.BytesIO(body),
        }
        self.request_count += 1
        response = {}

        def start_response(status, headers):
            response["status"] = status
            response["headers"] = dict(headers)

        data = b"".join(server.application(environ, start_response))
        return response, json.loads(data or b"{}")

    def waitlist_payload(self, **overrides):
        payload = {
            "full_name": "Fictional Visitor",
            "email": "visitor@example.test",
            "mobile": "",
            "city": "Example City",
            "product_interest": "vehicle",
            "message": "",
            "updates_consent": True,
            "website": "",
        }
        payload.update(overrides)
        return payload

    def enquiry_payload(self, **overrides):
        payload = {
            "full_name": "Fictional Enquirer",
            "email": "enquirer@example.test",
            "mobile": "",
            "company": "",
            "product_interest": "shock_absorber",
            "category": "regenerative_shock_absorber",
            "message": "Fictional test enquiry.",
            "privacy_consent": True,
            "submission_key": str(uuid.uuid4()),
            "website": "",
        }
        payload.update(overrides)
        return payload

    def email_events(self):
        connection = server.connect_database()
        try:
            return [
                dict(row)
                for row in connection.execute(
                    "SELECT * FROM email_events ORDER BY created_at, event_type"
                )
            ]
        finally:
            connection.close()

    def login(self):
        response, payload = self.request(
            "/api/admin/login",
            method="POST",
            payload={
                "username": "email-test-admin",
                "password": self.admin_password,
            },
        )
        self.assertTrue(response["status"].startswith("200"))
        cookie = response["headers"]["Set-Cookie"].split(";", 1)[0]
        return cookie, payload["csrf_token"]

    def test_waitlist_confirmation_is_personalized_and_duplicate_safe(self):
        with patch.dict(os.environ, {"EMAIL_FROM": ""}):
            first, body = self.request(
                "/api/waitlist", method="POST", payload=self.waitlist_payload()
            )
            replay, replay_body = self.request(
                "/api/waitlist",
                method="POST",
                payload=self.waitlist_payload(email="VISITOR@example.test"),
            )

        self.assertTrue(first["status"].startswith("201"))
        self.assertTrue(replay["status"].startswith("201"))
        self.assertEqual(body["reference"], replay_body["reference"])
        self.assertTrue(replay_body["duplicate"])
        events = self.email_events()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], "waitlist_confirmation")
        self.assertEqual(events[0]["status"], "captured")
        self.assertEqual(events[0]["reference"], body["reference"])

        message = BytesParser(policy=policy.default).parsebytes(
            (server.EMAIL_PREVIEW_DIR / f"{events[0]['id']}.eml").read_bytes()
        )
        self.assertEqual(message.get_content_type(), "multipart/alternative")
        self.assertIn("Fictional Visitor", message.get_body(("plain",)).get_content())
        self.assertIn("Wren Electric Vehicle", message.get_body(("html",)).get_content())
        self.assertIn("unsubscribe?", message.get_body(("plain",)).get_content())
        self.assertEqual(len(list(server.EMAIL_PREVIEW_DIR.glob("*.eml"))), 1)
        self.assertEqual(server.EMAIL_PREVIEW_DIR.stat().st_mode & 0o777, 0o700)
        self.assertEqual(
            (server.EMAIL_PREVIEW_DIR / f"{events[0]['id']}.eml").stat().st_mode & 0o777,
            0o600,
        )

    def test_waitlist_customer_journey_reaches_admin_with_notifications(self):
        server.ADMIN_NOTIFICATION_EMAIL = "team@example.test"
        submitted, body = self.request(
            "/api/waitlist",
            method="POST",
            payload=self.waitlist_payload(updates_consent=False),
        )
        self.assertTrue(submitted["status"].startswith("201"))
        self.assertTrue(body["ok"])

        events = self.email_events()
        self.assertEqual(
            {event["event_type"] for event in events},
            {"waitlist_confirmation", "admin_waitlist_notification"},
        )
        self.assertTrue(all(event["status"] == "captured" for event in events))

        cookie, csrf = self.login()
        authorized, result = self.request(
            "/api/admin/waitlist", cookie=cookie
        )
        self.assertTrue(authorized["status"].startswith("200"))
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["items"][0]["reference"], body["reference"])
        self.assertFalse(result["items"][0]["updates_consent"])

    def test_enquiry_customer_journeys_reach_admin_and_notify_team(self):
        server.ADMIN_NOTIFICATION_EMAIL = "team@example.test"
        scenarios = (
            ("vehicle", "electric_vehicle"),
            ("shock_absorber", "regenerative_shock_absorber"),
            ("both", "business_partnership"),
            ("both", "research_development"),
            ("both", "general"),
        )
        for index, (product, category) in enumerate(scenarios):
            with self.subTest(category=category):
                submitted, body = self.request(
                    "/api/enquiries",
                    method="POST",
                    payload=self.enquiry_payload(
                        email=f"enquirer{index}@example.test",
                        product_interest=product,
                        category=category,
                    ),
                )
                self.assertTrue(submitted["status"].startswith("201"))
                self.assertTrue(body["ok"])

        events = self.email_events()
        self.assertEqual(len(events), len(scenarios) * 2)
        self.assertTrue(all(event["status"] == "captured" for event in events))
        self.assertEqual(
            {
                event["category"]
                for event in events
                if event["event_type"] == "admin_enquiry_notification"
            },
            {category for _, category in scenarios},
        )

        cookie, _csrf = self.login()
        authorized, result = self.request(
            "/api/admin/enquiries", cookie=cookie
        )
        self.assertTrue(authorized["status"].startswith("200"))
        self.assertEqual(
            {record["category"] for record in result["items"]},
            {category for _, category in scenarios},
        )

    def test_enquiry_confirmation_and_replayed_key_create_one_email(self):
        payload = self.enquiry_payload()
        first, first_body = self.request("/api/enquiries", method="POST", payload=payload)
        replay, replay_body = self.request("/api/enquiries", method="POST", payload=payload)

        self.assertTrue(first["status"].startswith("201"))
        self.assertTrue(replay["status"].startswith("200"))
        self.assertEqual(first_body["reference"], replay_body["reference"])
        self.assertTrue(replay_body["duplicate"])
        events = self.email_events()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], "enquiry_confirmation")
        self.assertEqual(events[0]["category"], "regenerative_shock_absorber")
        message = BytesParser(policy=policy.default).parsebytes(
            (server.EMAIL_PREVIEW_DIR / f"{events[0]['id']}.eml").read_bytes()
        )
        self.assertIn("Fictional Enquirer", message.get_body(("plain",)).get_content())
        self.assertIn("Regenerative shock absorber enquiry", message.get_body(("plain",)).get_content())

    def test_vehicle_enquiry_confirmation_is_captured_locally(self):
        response, body = self.request(
            "/api/enquiries",
            method="POST",
            payload=self.enquiry_payload(
                product_interest="vehicle",
                category="electric_vehicle",
            ),
        )
        self.assertTrue(response["status"].startswith("201"))
        event = self.email_events()[0]
        self.assertEqual(event["status"], "captured")
        message = BytesParser(policy=policy.default).parsebytes(
            (server.EMAIL_PREVIEW_DIR / f"{event['id']}.eml").read_bytes()
        )
        plain = message.get_body(("plain",)).get_content()
        self.assertIn(body["reference"], plain)
        self.assertIn("Wren Electric Vehicle", plain)
        self.assertIn("Electric vehicle enquiry", plain)

    def test_customer_markup_is_escaped_in_confirmation_html(self):
        payload = self.enquiry_payload(
            full_name="<script>alert(1)</script>",
            message="<img src=x onerror=alert(1)>",
        )
        response, _ = self.request(
            "/api/enquiries", method="POST", payload=payload
        )
        self.assertTrue(response["status"].startswith("201"))
        event = self.email_events()[0]
        message = BytesParser(policy=policy.default).parsebytes(
            (server.EMAIL_PREVIEW_DIR / f"{event['id']}.eml").read_bytes()
        )
        html_body = message.get_body(("html",)).get_content()
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_body)
        self.assertNotIn("onerror", html_body)
        self.assertNotIn("<script>", html_body)
        self.assertNotIn("<img", html_body)

    def test_admin_alert_is_minimal_and_event_list_is_private(self):
        server.ADMIN_NOTIFICATION_EMAIL = "team@example.test"
        response, _ = self.request(
            "/api/enquiries",
            method="POST",
            payload=self.enquiry_payload(
                category="business_partnership",
                company="Fictional Organization",
            ),
        )
        self.assertTrue(response["status"].startswith("201"))
        events = self.email_events()
        self.assertEqual(
            {event["event_type"] for event in events},
            {"enquiry_confirmation", "admin_enquiry_notification"},
        )
        admin_event = next(event for event in events if event["event_type"].startswith("admin_"))
        alert = BytesParser(policy=policy.default).parsebytes(
            (server.EMAIL_PREVIEW_DIR / f"{admin_event['id']}.eml").read_bytes()
        )
        plain = alert.get_body(("plain",)).get_content()
        self.assertEqual(admin_event["recipient"], "team@example.test")
        self.assertIn(admin_event["reference"], plain)
        self.assertIn("https://wren.example.test/admin", plain)
        self.assertNotIn("Fictional Enquirer", plain)
        self.assertNotIn("Fictional Organization", plain)
        self.assertNotIn("Fictional test enquiry", plain)

        unauthorized, _ = self.request("/api/admin/email-events")
        self.assertTrue(unauthorized["status"].startswith("401"))
        cookie, csrf = self.login()
        authorized, result = self.request(
            "/api/admin/email-events", cookie=cookie
        )
        self.assertTrue(authorized["status"].startswith("200"))
        self.assertEqual(len(result["items"]), 2)
        self.assertIn("recipient", result["items"][0])

    def test_waitlist_team_alert_and_all_enquiry_categories_are_rendered(self):
        server.ADMIN_NOTIFICATION_EMAIL = "team@example.test"
        response, _ = self.request(
            "/api/waitlist", method="POST", payload=self.waitlist_payload()
        )
        self.assertTrue(response["status"].startswith("201"))
        event = next(
            event
            for event in self.email_events()
            if event["event_type"] == "admin_waitlist_notification"
        )
        alert = BytesParser(policy=policy.default).parsebytes(
            (server.EMAIL_PREVIEW_DIR / f"{event['id']}.eml").read_bytes()
        )
        text = alert.get_body(("plain",)).get_content()
        self.assertIn("Waitlist registration", text)
        self.assertIn(event["reference"], text)
        self.assertNotIn("Fictional Visitor", text)
        self.assertNotIn("visitor@example.test", text)

        for category, label in email_service.CATEGORY_LABELS.items():
            with self.subTest(category=category):
                _, html_body, text_body = email_service.render_email(
                    {
                        "event_type": "admin_enquiry_notification",
                        "reference": "WREN-TEST-REFERENCE",
                        "category": category,
                    },
                    {},
                    public_site_url=server.PUBLIC_SITE_URL,
                )
                self.assertIn(label, html_body)
                self.assertIn(label, text_body)

    def test_email_failure_does_not_fail_lead_and_admin_can_retry(self):
        with patch.object(server, "deliver", side_effect=OSError("private SMTP detail")):
            response, body = self.request(
                "/api/waitlist", method="POST", payload=self.waitlist_payload()
            )
        self.assertTrue(response["status"].startswith("201"))
        self.assertTrue(body["ok"])
        event = self.email_events()[0]
        self.assertEqual(event["status"], "failed")
        self.assertNotIn("private SMTP detail", event["last_error"])

        no_auth, _ = self.request(
            f"/api/admin/email-events/{event['id']}/retry",
            method="POST",
            payload={},
        )
        self.assertTrue(no_auth["status"].startswith("401"))

        cookie, csrf = self.login()
        no_csrf, _ = self.request(
            f"/api/admin/email-events/{event['id']}/retry",
            method="POST",
            payload={},
            cookie=cookie,
        )
        self.assertTrue(no_csrf["status"].startswith("403"))
        retried, result = self.request(
            f"/api/admin/email-events/{event['id']}/retry",
            method="POST",
            payload={},
            cookie=cookie,
            csrf=csrf,
        )
        self.assertTrue(retried["status"].startswith("200"))
        self.assertEqual(result["status"], "captured")
        stored = self.email_events()[0]
        self.assertEqual(stored["status"], "captured")
        self.assertEqual(stored["retry_count"], 1)
        self.assertEqual(stored["attempt_count"], 2)
        duplicate_retry, _ = self.request(
            f"/api/admin/email-events/{event['id']}/retry",
            method="POST",
            payload={},
            cookie=cookie,
            csrf=csrf,
        )
        self.assertTrue(duplicate_retry["status"].startswith("409"))

    def test_retry_limit_is_enforced(self):
        with patch.object(server, "deliver", side_effect=OSError("test transport failure")):
            self.request(
                "/api/waitlist", method="POST", payload=self.waitlist_payload()
            )
        event = self.email_events()[0]
        cookie, csrf = self.login()
        with patch.object(server, "deliver", side_effect=OSError("test transport failure")):
            for _ in range(server.EMAIL_MAX_RETRIES):
                response, _ = self.request(
                    f"/api/admin/email-events/{event['id']}/retry",
                    method="POST",
                    payload={},
                    cookie=cookie,
                    csrf=csrf,
                )
                self.assertTrue(response["status"].startswith("503"))
        stored = self.email_events()[0]
        self.assertEqual(stored["retry_count"], server.EMAIL_MAX_RETRIES)
        too_many, _ = self.request(
            f"/api/admin/email-events/{event['id']}/retry",
            method="POST",
            payload={},
            cookie=cookie,
            csrf=csrf,
        )
        self.assertTrue(too_many["status"].startswith("409"))

    def test_interrupted_stale_email_attempt_becomes_retryable(self):
        server.EMAIL_ENABLED = False
        response, _ = self.request(
            "/api/waitlist", method="POST", payload=self.waitlist_payload()
        )
        self.assertTrue(response["status"].startswith("201"))
        event = self.email_events()[0]
        stale_time = (
            datetime.now(timezone.utc)
            - timedelta(seconds=server.EMAIL_SENDING_TIMEOUT_SECONDS + 60)
        ).isoformat(timespec="seconds").replace("+00:00", "Z")
        connection = server.connect_database()
        try:
            connection.execute(
                """
                UPDATE email_events
                SET status = 'sending', attempt_count = 1, last_attempt_at = ?
                WHERE id = ?
                """,
                (stale_time, event["id"]),
            )
        finally:
            connection.close()

        server.EMAIL_ENABLED = True
        cookie, csrf = self.login()
        listed, result = self.request(
            "/api/admin/email-events", cookie=cookie
        )
        self.assertTrue(listed["status"].startswith("200"))
        recovered = next(item for item in result["items"] if item["id"] == event["id"])
        self.assertEqual(recovered["status"], "failed")
        self.assertTrue(recovered["retry_available"])
        retried, result = self.request(
            f"/api/admin/email-events/{event['id']}/retry",
            method="POST",
            payload={},
            cookie=cookie,
            csrf=csrf,
        )
        self.assertTrue(retried["status"].startswith("200"))
        self.assertEqual(result["status"], "captured")

    def test_signed_unsubscribe_changes_only_marketing_preference(self):
        server.EMAIL_ENABLED = False
        response, _ = self.request(
            "/api/waitlist", method="POST", payload=self.waitlist_payload()
        )
        self.assertTrue(response["status"].startswith("201"))
        connection = server.connect_database()
        try:
            record = connection.execute(
                "SELECT id, updates_consent FROM waitlist"
            ).fetchone()
        finally:
            connection.close()
        valid = {
            "record": record["id"],
            "token": server.unsubscribe_token(record["id"]),
        }
        rejected, _ = self.request(
            "/api/unsubscribe",
            method="POST",
            payload={**valid, "token": "0" * 64},
        )
        self.assertTrue(rejected["status"].startswith("400"))
        accepted, body = self.request(
            "/api/unsubscribe", method="POST", payload=valid
        )
        self.assertTrue(accepted["status"].startswith("200"))
        self.assertTrue(body["ok"])
        duplicate, duplicate_body = self.request(
            "/api/waitlist",
            method="POST",
            payload=self.waitlist_payload(updates_consent=True),
        )
        self.assertTrue(duplicate["status"].startswith("201"))
        self.assertTrue(duplicate_body["duplicate"])
        self.assertEqual(len(self.email_events()), 1)
        event = self.email_events()[0]
        connection = server.connect_database()
        try:
            self.assertEqual(
                connection.execute(
                    "SELECT updates_consent FROM waitlist WHERE id = ?",
                    (record["id"],),
                ).fetchone()[0],
                0,
            )
        finally:
            connection.close()
        server.EMAIL_ENABLED = True
        result, _ = server.deliver_email_event(event["id"], retry=True)
        self.assertEqual(result, "captured")
        message = BytesParser(policy=policy.default).parsebytes(
            (server.EMAIL_PREVIEW_DIR / f"{event['id']}.eml").read_bytes()
        )
        text_body = message.get_body(("plain",)).get_content()
        self.assertIn("Optional product updates are switched off", text_body)
        self.assertNotIn("Manage product updates:", text_body)

    def test_disabled_delivery_keeps_a_pending_event_and_lead_successful(self):
        server.EMAIL_ENABLED = False
        response, _ = self.request(
            "/api/enquiries",
            method="POST",
            payload=self.enquiry_payload(product_interest="vehicle", category="electric_vehicle"),
        )
        self.assertTrue(response["status"].startswith("201"))
        event = self.email_events()[0]
        self.assertEqual(event["status"], "pending")
        self.assertEqual(event["attempt_count"], 0)
        self.assertEqual(list(server.EMAIL_PREVIEW_DIR.glob("*.eml")), [])

    def test_smtp_transport_uses_starttls_without_contacting_a_real_server(self):
        calls = []

        class FakeSMTP:
            def __init__(self, host, port, timeout):
                calls.append(("connect", host, port, timeout))

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def ehlo(self):
                calls.append(("ehlo",))

            def starttls(self, context):
                calls.append(("starttls", context))

            def login(self, username, password):
                calls.append(("login", username, password))

            def send_message(self, message):
                calls.append(("send", message["To"], message["Subject"]))

        message = email_service.build_message(
            "WREN Electric <sender@example.test>",
            "visitor@example.test",
            str(uuid.uuid4()),
            "Fictional test",
            "<p>Fictional</p>",
            "Fictional",
        )
        with patch.object(email_service.smtplib, "SMTP", FakeSMTP):
            result = email_service.deliver(
                message,
                "event-test",
                "smtp",
                {
                    "smtp_host": "smtp.example.test",
                    "smtp_port": 587,
                    "smtp_user": "fictional-user",
                    "smtp_password": "fictional-password",
                    "smtp_ssl": False,
                    "smtp_starttls": True,
                    "timeout": 10,
                },
            )
        self.assertEqual(result, "sent")
        self.assertEqual(calls[0], ("connect", "smtp.example.test", 587, 10))
        self.assertEqual(calls[-1], ("send", "visitor@example.test", "Fictional test"))
        self.assertTrue(any(call[0] == "starttls" for call in calls))

    def test_smtp_sender_requires_a_valid_explicit_address(self):
        with patch.dict(os.environ, {"EMAIL_FROM": "", "APP_ENV": "production"}):
            with self.assertRaises(ValueError):
                email_service.configured_sender("smtp")
        with patch.dict(
            os.environ,
            {"EMAIL_FROM": "sender@example.test\r\nBcc: victim@example.test"},
        ):
            with self.assertRaises(ValueError):
                email_service.configured_sender("smtp")


if __name__ == "__main__":
    unittest.main()
