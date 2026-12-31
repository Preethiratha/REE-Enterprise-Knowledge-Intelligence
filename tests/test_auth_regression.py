"""Isolated authentication, authorization, and session regression tests."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import database
from backend.api import main
from backend.core.config import settings
from backend.services import auth_service
from backend.services import document_service
from backend.ui import auth_pages


class AuthenticationRegressionTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory(prefix="ree-auth-regression-")
        self.previous_database_path = database.DATABASE_PATH
        database.DATABASE_PATH = Path(self.tempdir.name) / "auth.sqlite3"
        database.initialize_database()
        self.admin = auth_service.create_first_administrator(
            "Test Admin", "admin@example.test", "a secure test passphrase 2026"
        )
        self.client = TestClient(main.app)
        response = self.client.post(
            "/auth/login",
            json={"email": "ADMIN@example.test", "password": "a secure test passphrase 2026"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.admin_csrf = self.client.cookies.get(settings.AUTH_CSRF_COOKIE)
        self.client.headers.update({"X-CSRF-Token": self.admin_csrf})

    def tearDown(self):
        self.client.close()
        database.DATABASE_PATH = self.previous_database_path
        self.tempdir.cleanup()

    def _register(self, **overrides):
        data = {
            "full_name": "  Pending User  ",
            "email": "  pending@example.test ",
            "password": "a long secure passphrase",
            "confirm_password": "a long secure passphrase",
            "department": " Research ",
            "terms_accepted": True,
            "privacy_accepted": True,
        }
        data.update(overrides)
        return self.client.post("/auth/register", json=data)

    def test_registration_normalizes_email_and_activates_standard_user_immediately(self):
        response = self._register()
        self.assertEqual(response.status_code, 201, response.text)
        user = response.json()["user"]
        self.assertEqual(user["full_name"], "Pending User")
        self.assertEqual(user["email"], "pending@example.test")
        self.assertEqual(user["department"], "Research")
        self.assertEqual(user["role"], "user")
        self.assertEqual(user["account_status"], "active")
        row = database.get_connection()
        try:
            stored = row.execute("SELECT password_hash FROM users WHERE id=?", (user["id"],)).fetchone()[0]
        finally:
            row.close()
        self.assertTrue(stored.startswith("$argon2id$"))
        self.assertNotEqual(stored, "a long secure passphrase")

        user_client = TestClient(main.app)
        signed_in = user_client.post(
            "/auth/login",
            json={"email": user["email"], "password": "a long secure passphrase"},
        )
        self.assertEqual(signed_in.status_code, 200)
        self.assertEqual(user_client.get("/auth/me").json()["user"]["id"], user["id"])
        self.assertEqual(user_client.get("/auth/me").json()["user"]["role"], "user")
        user_client.close()

        duplicate = self._register(email="PENDING@example.test")
        self.assertEqual(duplicate.status_code, 409)

    def test_registration_form_redirects_to_login_and_public_copy_has_no_approval_message(self):
        client = TestClient(main.app, follow_redirects=False)
        response = client.post(
            "/auth/register",
            headers={"Origin": settings.STREAMLIT_BASE_URL},
            data={
                "full_name": "Form Registered User",
                "email": "form-user@example.test",
                "password": "a long secure passphrase",
                "confirm_password": "a long secure passphrase",
                "terms_accepted": "true",
                "privacy_accepted": "true",
            },
        )
        self.assertEqual(response.status_code, 303)
        self.assertIn("auth_page=login", response.headers["location"])
        self.assertIn("auth_notice=registration_complete", response.headers["location"])
        client.close()

        for page in ("landing", "signup", "login"):
            with self.subTest(page=page):
                rendered, _ = auth_pages.render(page, settings.API_BASE_URL)
                self.assertNotIn("approval", rendered.casefold())

    def test_registration_rejects_invalid_fields_and_policy_omission(self):
        cases = [
            ({"email": "not-an-email"}, "invalid_email"),
            ({"password": "short", "confirm_password": "short"}, "weak_password"),
            ({"confirm_password": "a different secure passphrase"}, "password_mismatch"),
            ({"full_name": "A"}, "invalid_name"),
            ({"terms_accepted": False}, "policies_required"),
        ]
        for override, expected in cases:
            with self.subTest(expected=expected):
                data = {"email": f"{expected}@example.test"}
                data.update(override)
                response = self._register(**data)
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["code"], expected)

    def test_existing_pending_activation_is_password_verified_and_one_time(self):
        user = self._register().json()["user"]
        connection = database.get_connection()
        try:
            connection.execute("UPDATE users SET account_status='pending' WHERE id=?", (user["id"],))
            connection.commit()
        finally:
            connection.close()
        with self.assertRaises(auth_service.AuthError) as wrong_password:
            auth_service.activate_pending_account(user["email"], "wrong password")
        self.assertEqual(wrong_password.exception.code, "invalid_credentials")
        activated = auth_service.activate_pending_account(user["email"], "a long secure passphrase")
        self.assertEqual(activated["account_status"], "active")
        self.assertEqual(activated["role"], "user")
        with self.assertRaises(auth_service.AuthError) as repeated:
            auth_service.activate_pending_account(user["email"], "a long secure passphrase")
        self.assertEqual(repeated.exception.code, "account_already_active")
        connection = database.get_connection()
        try:
            connection.execute("UPDATE users SET account_status='suspended' WHERE id=?", (user["id"],))
            connection.commit()
        finally:
            connection.close()
        with self.assertRaises(auth_service.AuthError) as suspended:
            auth_service.activate_pending_account(user["email"], "a long secure passphrase")
        self.assertEqual(suspended.exception.code, "account_unavailable")

    def test_login_rate_limit_and_generic_invalid_credentials(self):
        for _ in range(settings.AUTH_LOGIN_FAILURE_LIMIT):
            response = self.client.post(
                "/auth/login",
                json={"email": "admin@example.test", "password": "incorrect password"},
            )
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.json()["code"], "invalid_credentials")
        limited = self.client.post(
            "/auth/login",
            json={"email": "admin@example.test", "password": "incorrect password"},
        )
        self.assertEqual(limited.status_code, 429)
        self.assertIn("Retry-After", limited.headers)

    def test_protected_routes_require_authentication_and_csrf(self):
        anonymous = TestClient(main.app)
        self.assertEqual(anonymous.get("/auth/me").status_code, 401)
        self.assertEqual(anonymous.get("/profile").status_code, 401)
        self.assertEqual(anonymous.post("/ask", json={"question": "policy?"}).status_code, 401)
        self.assertEqual(
            anonymous.post("/upload", files={"files": ("x.txt", b"text", "text/plain")}).status_code,
            401,
        )
        anonymous.close()

        no_csrf = TestClient(main.app)
        login_response = no_csrf.post(
            "/auth/login",
            json={"email": "admin@example.test", "password": "a secure test passphrase 2026"},
        )
        self.assertEqual(login_response.status_code, 200)
        response = no_csrf.put("/profile", json={"name": "Updated Admin", "department": "IT"})
        self.assertEqual(response.status_code, 403)
        no_csrf.close()

    def test_admin_approval_scoped_profile_and_user_permissions(self):
        registration = self._register()
        user_id = registration.json()["user"]["id"]
        connection = database.get_connection()
        try:
            connection.execute("UPDATE users SET account_status='pending' WHERE id=?", (user_id,))
            connection.commit()
        finally:
            connection.close()
        approved = self.client.post(f"/auth/admin/users/{user_id}/approve")
        self.assertEqual(approved.status_code, 200, approved.text)

        user_client = TestClient(main.app)
        response = user_client.post(
            "/auth/login",
            json={"email": "pending@example.test", "password": "a long secure passphrase"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        user_csrf = user_client.cookies.get(settings.AUTH_CSRF_COOKIE)
        user_client.headers.update({"X-CSRF-Token": user_csrf})
        self.assertEqual(user_client.get("/auth/me").json()["user"]["role"], "user")

        profile = user_client.get("/profile").json()
        self.assertEqual(profile["name"], "Pending User")
        self.assertEqual(profile["email"], "pending@example.test")
        self.assertEqual(user_client.put("/profile", json={"name": "Changed Name", "department": "QA"}).status_code, 200)
        self.assertEqual(user_client.get("/profile").json()["name"], "Changed Name")

        previous_workspace = settings.USER_WORKSPACE_FOLDER
        settings.USER_WORKSPACE_FOLDER = str(Path(self.tempdir.name) / "user-workspaces")
        try:
            user_upload = user_client.post(
                "/upload", files={"files": ("x.txt", b"private test document in one workspace", "text/plain")}
            )
        finally:
            settings.USER_WORKSPACE_FOLDER = previous_workspace
        self.assertEqual(user_upload.status_code, 200, user_upload.text)
        denied_delete = user_client.delete("/documents/anything.txt")
        self.assertEqual(denied_delete.status_code, 403)

        from backend.services.rag_service import RAGServiceError
        with patch.object(main, "ask_question", return_value={"success": True, "answer": "ok", "sources": []}):
            self.assertEqual(user_client.post("/ask", json={"question": "What is the policy?"}).status_code, 200)
        user_client.close()

    def test_private_workspace_upload_retrieval_and_cross_user_isolation(self):
        first = self._register(full_name="Private User One", email="one@example.test").json()["user"]
        second = self._register(full_name="Private User Two", email="two@example.test").json()["user"]
        previous_workspace = settings.USER_WORKSPACE_FOLDER
        settings.USER_WORKSPACE_FOLDER = str(Path(self.tempdir.name) / "user-workspaces")
        clients = []
        try:
            user_client = TestClient(main.app)
            clients.append(user_client)
            response = user_client.post("/auth/login", json={"email": first["email"], "password": "a long secure passphrase"})
            self.assertEqual(response.status_code, 200)
            user_client.headers.update({"X-CSRF-Token": user_client.cookies.get(settings.AUTH_CSRF_COOKIE)})
            content = b"Private evaluation code is silver-orbit-482. This sentence supports exact citation verification."
            uploaded = user_client.post("/upload", files={"files": ("private.txt", content, "text/plain")})
            self.assertEqual(uploaded.status_code, 200, uploaded.text)
            shared_vectors_before = main.rag_engine.get_knowledge_status()["vectors"]

            with patch("rag_engine.call_ollama") as generate:
                generate.return_value = {
                    "answer": "The private evaluation code is silver-orbit-482.",
                    "evidence": [{"source": "private.txt", "quote": "Private evaluation code is silver-orbit-482."}],
                }
                answer = user_client.post("/ask", json={"question": "Which evaluation code appears in the uploaded document?"})
            self.assertEqual(answer.status_code, 200, answer.text)
            self.assertEqual(answer.json()["sources"], ["private.txt"])
            self.assertIn("silver-orbit-482", answer.json()["answer"])
            self.assertEqual(main.rag_engine.get_knowledge_status()["vectors"], shared_vectors_before)

            other_client = TestClient(main.app)
            clients.append(other_client)
            response = other_client.post("/auth/login", json={"email": second["email"], "password": "a long secure passphrase"})
            self.assertEqual(response.status_code, 200)
            other_client.headers.update({"X-CSRF-Token": other_client.cookies.get(settings.AUTH_CSRF_COOKIE)})
            self.assertEqual(other_client.get("/auth/me").json()["user"]["role"], "user")
            answer = other_client.post("/ask", json={"question": "Which evaluation code appears in the uploaded document?"})
            self.assertEqual(answer.status_code, 200, answer.text)
            self.assertEqual(answer.json()["sources"], [])
            self.assertNotIn("silver-orbit-482", answer.json()["answer"])
        finally:
            settings.USER_WORKSPACE_FOLDER = previous_workspace
            for client in clients:
                client.close()

    def test_session_expiry_and_logout_revoke_sessions(self):
        self.assertEqual(self.client.get("/auth/me").status_code, 200)
        session_id = self.client.get("/auth/sessions").json()["sessions"][0]["id"]
        connection = database.get_connection()
        try:
            connection.execute("UPDATE auth_sessions SET expires_at='2000-01-01T00:00:00+00:00' WHERE id=?", (session_id,))
            connection.commit()
        finally:
            connection.close()
        self.assertEqual(self.client.get("/auth/me").status_code, 401)

        # A fresh login creates a new session; logout revokes it.
        login = self.client.post("/auth/login", json={"email": "admin@example.test", "password": "a secure test passphrase 2026"})
        self.assertEqual(login.status_code, 200)
        self.client.headers.update({"X-CSRF-Token": self.client.cookies.get(settings.AUTH_CSRF_COOKIE)})
        signed_out = self.client.post("/auth/logout", json={})
        self.assertEqual(signed_out.status_code, 200)
        self.assertEqual(self.client.get("/auth/me").status_code, 401)

    def test_password_change_and_single_use_reset(self):
        changed = self.client.post(
            "/auth/change-password",
            json={"current_password": "wrong current password", "new_password": "another secure long passphrase", "confirm_password": "another secure long passphrase"},
        )
        self.assertEqual(changed.status_code, 400)

        valid = self.client.post(
            "/auth/change-password",
            json={"current_password": "a secure test passphrase 2026", "new_password": "another secure long passphrase", "confirm_password": "another secure long passphrase"},
        )
        self.assertEqual(valid.status_code, 200, valid.text)
        wrong_login = self.client.post("/auth/login", json={"email": "admin@example.test", "password": "a secure test passphrase 2026"})
        self.assertEqual(wrong_login.status_code, 401)

        with patch.object(settings, "SMTP_HOST", "smtp.example.test"), patch.object(settings, "SMTP_FROM", "ree@example.test"), patch.object(auth_service, "_send_reset_email") as send_email:
            self.client.post("/auth/forgot-password", json={"email": "admin@example.test"})
            token = send_email.call_args.args[2]
            auth_service.reset_password(token, "a reset secure long passphrase", "a reset secure long passphrase")
            with self.assertRaises(auth_service.AuthError):
                auth_service.reset_password(token, "another reset secure passphrase", "another reset secure passphrase")
        good_login = self.client.post("/auth/login", json={"email": "admin@example.test", "password": "a reset secure long passphrase"})
        self.assertEqual(good_login.status_code, 200)

    def test_password_reset_reports_unconfigured_smtp(self):
        with patch.object(settings, "SMTP_HOST", ""), patch.object(settings, "SMTP_FROM", ""):
            response = self.client.post("/auth/forgot-password", json={"email": "admin@example.test"})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "smtp_unavailable")

    def test_last_active_administrator_cannot_be_suspended(self):
        with self.assertRaises(auth_service.AuthError) as caught:
            auth_service.set_user_status(self.admin["id"], "suspended")
        self.assertEqual(caught.exception.code, "last_administrator")

    def test_document_delete_is_admin_only_and_rebuilds_an_isolated_index(self):
        with tempfile.TemporaryDirectory(prefix="ree-admin-delete-") as workspace:
            original_folder = document_service.DOCUMENT_FOLDER
            document_service.DOCUMENT_FOLDER = workspace
            first = Path(workspace) / "first.txt"
            second = Path(workspace) / "second.txt"
            first.write_text("first source", encoding="utf-8")
            second.write_text("second source", encoding="utf-8")
            try:
                with patch.object(document_service, "rebuild_knowledge_index", return_value={"total_vectors": 1}), patch(
                    "rag_engine.reload_knowledge_base", return_value={"ready": True}
                ) as reload_index:
                    response = self.client.delete("/documents/first.txt")
                self.assertEqual(response.status_code, 200, response.text)
                self.assertFalse(first.exists())
                self.assertTrue(second.exists())
                reload_index.assert_called_once()

                with patch.object(document_service, "rebuild_knowledge_index", return_value={"total_vectors": 1}), patch(
                    "rag_engine.reload_knowledge_base", return_value={"ready": True}
                ):
                    last = self.client.delete("/documents/second.txt")
                self.assertEqual(last.status_code, 409)
                self.assertTrue(second.exists())
            finally:
                document_service.DOCUMENT_FOLDER = original_folder


if __name__ == "__main__":
    unittest.main(verbosity=2)
