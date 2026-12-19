import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Import the ASGI app only after explicitly isolating its configuration and DB.
BOOTSTRAP = tempfile.TemporaryDirectory()
os.environ.update({
    "DATABASE_URL": "sqlite:///" + str(Path(BOOTSTRAP.name) / "bootstrap.db"),
    "ADMIN_USERNAME": "test-admin",
    "ADMIN_PASSWORD": "test-only-password-12345",
    "ADMIN_SESSION_TTL_SECONDS": "3600",
    "FRONTEND_ORIGIN": "http://localhost:3000",
})
from app.auth import load_admin_settings
from app.database import Base, get_db
from app.main import app
from app.models import AdminSession


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        def database():
            with self.sessions() as session:
                yield session
        app.dependency_overrides[get_db] = database
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.clear()
        self.engine.dispose()

    def login(self):
        response = self.client.post("/auth/login", json={"username": "test-admin", "password": "test-only-password-12345"})
        self.assertEqual(response.status_code, 200)
        return response.json()["access_token"]

    def auth(self, token=None):
        return {"Authorization": "Bearer " + (token or self.login())}

    def feedback(self):
        response = self.client.post("/feedback", json={"title": "Example feedback", "message": "Synthetic test message"})
        self.assertEqual(response.status_code, 201)
        return response.json()

    def test_explicit_credentials_required(self):
        with self.assertRaises(RuntimeError):
            load_admin_settings({})

    def test_placeholder_credentials_rejected(self):
        with self.assertRaises(RuntimeError):
            load_admin_settings({"ADMIN_USERNAME": "admin", "ADMIN_PASSWORD": "your-admin-password"})

    def test_invalid_session_lifetime_rejected(self):
        for ttl in ("invalid", "0", "999999"):
            with self.subTest(ttl=ttl), self.assertRaises(RuntimeError):
                load_admin_settings({"ADMIN_USERNAME": "admin", "ADMIN_PASSWORD": "test-password-123", "ADMIN_SESSION_TTL_SECONDS": ttl})

    def test_health_is_public(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})

    def test_list_and_update_require_authentication(self):
        self.assertEqual(self.client.get("/feedback").status_code, 401)
        self.assertEqual(self.client.patch("/feedback/1/status", json={"status": "resolved"}).status_code, 401)

    def test_legacy_static_token_rejected(self):
        self.assertEqual(self.client.get("/feedback", headers=self.auth("change-this-local-admin-token")).status_code, 401)

    def test_incorrect_password_rejected(self):
        response = self.client.post("/auth/login", json={"username": "test-admin", "password": "wrong"})
        self.assertEqual(response.status_code, 401)

    def test_distinct_sessions_store_no_raw_tokens(self):
        first, second = self.login(), self.login()
        self.assertNotEqual(first, second)
        with self.sessions() as db:
            records = db.query(AdminSession).all()
            self.assertEqual(len(records), 2)
            self.assertTrue(all(row.token_digest not in {first, second} for row in records))
        self.assertEqual(self.client.get("/feedback", headers=self.auth(first)).status_code, 200)

    def test_expired_session_rejected(self):
        with patch("app.auth.now", return_value=1000):
            token = self.login()
        with patch("app.auth.now", return_value=4600):
            self.assertEqual(self.client.get("/feedback", headers=self.auth(token)).status_code, 401)

    def test_logout_revokes_only_current_session(self):
        first, second = self.login(), self.login()
        self.assertEqual(self.client.post("/auth/logout", headers=self.auth(first)).status_code, 204)
        self.assertEqual(self.client.get("/feedback", headers=self.auth(first)).status_code, 401)
        self.assertEqual(self.client.get("/feedback", headers=self.auth(second)).status_code, 200)

    def test_feedback_create_list_and_status_flow(self):
        feedback = self.feedback()
        self.assertEqual(feedback["status"], "submitted")
        headers = self.auth()
        self.assertEqual(len(self.client.get("/feedback", headers=headers).json()), 1)
        for status in ("in_review", "resolved"):
            result = self.client.patch(f"/feedback/{feedback['id']}/status", json={"status": status}, headers=headers)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["status"], status)

    def test_invalid_status_rejected(self):
        feedback = self.feedback()
        response = self.client.patch(f"/feedback/{feedback['id']}/status", json={"status": "invalid"}, headers=self.auth())
        self.assertEqual(response.status_code, 422)

    def test_unknown_feedback_returns_not_found(self):
        response = self.client.patch("/feedback/999/status", json={"status": "resolved"}, headers=self.auth())
        self.assertEqual(response.status_code, 404)

    def test_invalid_and_blank_feedback_rejected(self):
        for payload in ({"title": "   ", "message": "valid message"}, {"title": "valid title", "message": "     "}, {"title": "x"*151, "message": "valid message"}):
            with self.subTest(payload=payload):
                self.assertEqual(self.client.post("/feedback", json=payload).status_code, 422)

    def test_allowed_frontend_origin(self):
        result = self.client.options("/feedback", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"})
        self.assertEqual(result.headers["access-control-allow-origin"], "http://localhost:3000")


if __name__ == "__main__":
    unittest.main()
