import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient


BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))

os.environ.update(
    {
        "ADMIN_TOKEN": "test-admin-token",
        "ARTICLES_URL": "",
        "ORDER_WEBHOOK_URL": "",
        "SMTP_USER": "",
        "SMTP_PASSWORD": "",
        "SMTP_TO": "",
    }
)
os.environ.pop("CORS_ORIGINS", None)


class FakeDetector:
    def __init__(self):
        self.mapping = {"Test": "1000"}

    def reload_mapping(self):
        return None

    def detect(self, _frame, confidence=0.5):
        return [{"label": "Test", "confidence": confidence, "empty": False}]


detector_module = types.ModuleType("detector")
detector_module.YOLODetector = FakeDetector
sys.modules["detector"] = detector_module

numpy_module = types.ModuleType("numpy")
numpy_module.uint8 = object()
numpy_module.frombuffer = lambda raw, dtype=None: raw
sys.modules["numpy"] = numpy_module

cv2_module = types.ModuleType("cv2")
cv2_module.IMREAD_COLOR = 1
cv2_module.imdecode = lambda _data, _mode: object()
sys.modules["cv2"] = cv2_module

import main  # noqa: E402


AUTH_HEADERS = {"Authorization": "Bearer test-admin-token"}


class FakeArticleResponse:
    status = 200

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    def raise_for_status(self):
        return None

    async def json(self, content_type=None):
        return [{"ItemCode": "1000", "ItemName": "Test"}]


class FakeArticleSession:
    def __init__(self):
        self.requested_url = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    def get(self, url, **_kwargs):
        self.requested_url = url
        return FakeArticleResponse()


class RecordingSMTP:
    host = None
    port = None
    username = None
    recipient = None

    def __init__(self, host, port, timeout):
        type(self).host = host
        type(self).port = port

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def starttls(self):
        return None

    def login(self, username, _password):
        type(self).username = username

    def send_message(self, message):
        type(self).recipient = message["To"]


class SecurityBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client_context = TestClient(main.app)
        cls.client = cls.client_context.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client_context.__exit__(None, None, None)

    def test_health_remains_public_and_authorized_reload_still_works(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        response = self.client.post("/reload-mapping", headers=AUTH_HEADERS)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_every_mutating_api_rejects_anonymous_requests(self):
        cases = [
            ("/analyse", {"files": {"image": ("frame.jpg", b"jpeg", "image/jpeg")}}),
            ("/load-articles", {}),
            ("/reload-mapping", {}),
            ("/send-order", {"json": {"item_code": "1000", "item_name": "Test"}}),
            ("/send-order-email", {"json": {"orders": [{"product_code": "1000"}]}}),
        ]
        for path, kwargs in cases:
            with self.subTest(path=path):
                response = self.client.post(path, **kwargs)
                self.assertEqual(response.status_code, 401)

    def test_load_articles_ignores_attacker_url_when_server_url_is_unset(self):
        with patch.object(main, "ARTICLES_URL", "", create=True), patch.object(
            main.aiohttp, "ClientSession"
        ) as session:
            response = self.client.post(
                "/load-articles?url=http://169.254.169.254/latest/meta-data/",
                headers=AUTH_HEADERS,
            )

        self.assertEqual(response.status_code, 503)
        session.assert_not_called()

    def test_load_articles_uses_only_server_configured_url(self):
        session = FakeArticleSession()
        configured_url = "https://erp.example.test/articles"
        with patch.object(main, "ARTICLES_URL", configured_url, create=True), patch.object(
            main.aiohttp, "ClientSession", return_value=session
        ):
            response = self.client.post("/load-articles", headers=AUTH_HEADERS)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(session.requested_url, configured_url)
        self.assertEqual(response.json()["count"], 1)

    def test_order_payload_cannot_replace_server_webhook_target(self):
        session = FakeArticleSession()
        configured_url = "https://erp.example.test/order"
        with patch.object(
            main, "ORDER_WEBHOOK_URL", configured_url, create=True
        ), patch.object(main.aiohttp, "ClientSession", return_value=session):
            response = self.client.post(
                "/send-order",
                headers=AUTH_HEADERS,
                json={
                    "item_code": "http://169.254.169.254/latest/meta-data/",
                    "item_name": "Test",
                    "url": "http://127.0.0.1:8000/docs",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(session.requested_url, configured_url)

    def test_client_supplied_smtp_credentials_are_not_accepted(self):
        payload = {
            "orders": [{"product_code": "1000"}],
            "email_config": {
                "smtp_host": "attacker.example.test",
                "smtp_user": "attacker@example.test",
                "smtp_pass": "attacker-password",
                "smtp_to": "attacker@example.test",
            },
        }
        with patch.object(main, "SMTP_USER", "", create=True), patch.object(
            main, "SMTP_PASSWORD", "", create=True
        ), patch.object(main, "SMTP_TO", "", create=True), patch.object(
            main.smtplib, "SMTP", RecordingSMTP
        ):
            response = self.client.post(
                "/send-order-email", headers=AUTH_HEADERS, json=payload
            )

        self.assertEqual(response.status_code, 503)

    def test_server_smtp_configuration_preserves_legitimate_email(self):
        RecordingSMTP.host = None
        RecordingSMTP.username = None
        RecordingSMTP.recipient = None
        with patch.object(main, "SMTP_HOST", "smtp.example.test", create=True), patch.object(
            main, "SMTP_PORT", 587, create=True
        ), patch.object(main, "SMTP_USER", "server@example.test", create=True), patch.object(
            main, "SMTP_PASSWORD", "server-password", create=True
        ), patch.object(main, "SMTP_TO", "orders@example.test", create=True), patch.object(
            main.smtplib, "SMTP", RecordingSMTP
        ):
            response = self.client.post(
                "/send-order-email",
                headers=AUTH_HEADERS,
                json={"orders": [{"product_code": "1000", "product_name": "Test"}]},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(RecordingSMTP.host, "smtp.example.test")
        self.assertEqual(RecordingSMTP.username, "server@example.test")
        self.assertEqual(RecordingSMTP.recipient, "orders@example.test")

    def test_internal_email_error_is_not_returned_to_client(self):
        secret_detail = "internal-secret-detail"
        with patch.object(main, "SMTP_HOST", "smtp.example.test", create=True), patch.object(
            main, "SMTP_USER", "server@example.test", create=True
        ), patch.object(main, "SMTP_PASSWORD", "server-password", create=True), patch.object(
            main, "SMTP_TO", "orders@example.test", create=True
        ), patch.object(main.smtplib, "SMTP", side_effect=RuntimeError(secret_detail)):
            response = self.client.post(
                "/send-order-email",
                headers=AUTH_HEADERS,
                json={"orders": [{"product_code": "1000"}]},
            )

        self.assertEqual(response.status_code, 502)
        self.assertNotIn(secret_detail, response.text)

    def test_cors_does_not_fall_back_to_wildcard(self):
        response = self.client.options(
            "/health",
            headers={
                "Origin": "https://attacker.example.test",
                "Access-Control-Request-Method": "GET",
            },
        )
        self.assertNotEqual(response.headers.get("access-control-allow-origin"), "*")

    def test_repository_contains_no_embedded_make_webhook(self):
        for path in (
            REPO_ROOT / "backend" / "config.py",
            REPO_ROOT / "frontend" / "index.html",
            REPO_ROOT / "frontend" / "app.js",
        ):
            with self.subTest(path=path):
                self.assertNotIn(
                    "hook.eu1.make.celonis.com",
                    path.read_text(encoding="utf-8"),
                )

    def test_frontend_no_longer_accepts_smtp_or_outbound_url_configuration(self):
        index = (REPO_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        app_js = (REPO_ROOT / "frontend" / "app.js").read_text(encoding="utf-8")

        for element_id in (
            "smtp-user",
            "smtp-pass",
            "smtp-to",
            "webhook-url",
            "webhook-items",
        ):
            self.assertNotIn(f'id="{element_id}"', index)
        self.assertNotIn("email_config:", app_js)
        self.assertNotIn("/load-articles?url=", app_js)


if __name__ == "__main__":
    unittest.main()
