import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import faiss
import numpy as np
from fastapi.testclient import TestClient

from backend import database
from backend.api import main
from backend.core.config import settings
from backend.services.model_registry import get_embedding_model
from backend.services import document_service
from backend.services.rag_service import RAGServiceError
from backend.services import auth_service
import index_documents
import rag_engine


class BackendRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.workspace = tempfile.TemporaryDirectory(prefix="ree-existing-api-tests-")
        cls.original_database_path = database.DATABASE_PATH
        database.DATABASE_PATH = Path(cls.workspace.name) / "test_accounts.sqlite3"
        database.initialize_database()
        auth_service.create_first_administrator(
            "Regression Admin", "admin@example.test", "a secure regression passphrase"
        )
        cls.client = TestClient(main.app)
        response = cls.client.post(
            "/auth/login",
            json={"email": "admin@example.test", "password": "a secure regression passphrase"},
        )
        if response.status_code != 200:
            raise RuntimeError(f"Unable to establish isolated test admin: {response.text}")
        cls.client.headers.update({"X-CSRF-Token": cls.client.cookies.get(main.settings.AUTH_CSRF_COOKIE)})

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        database.DATABASE_PATH = cls.original_database_path
        cls.workspace.cleanup()

    def test_health_and_readiness_reports_all_services(self):
        tags = Mock(status_code=200)
        tags.json.return_value = {"models": [{"name": main.settings.OLLAMA_MODEL}]}
        process_list = Mock(status_code=200)
        process_list.json.return_value = {"models": []}

        with patch.object(main.requests, "get", side_effect=[tags, process_list]):
            response = self.client.get("/ready")

        self.assertEqual(response.status_code, 200)
        report = response.json()
        self.assertEqual(report["status"], "ready")
        for service in ("fastapi", "ollama", "model", "embedding", "faiss", "sqlite"):
            self.assertTrue(report["checks"][service]["ready"], service)
        self.assertFalse(report["checks"]["model"]["loaded"])

    def test_readiness_returns_503_when_configured_model_is_missing(self):
        tags = Mock(status_code=200)
        tags.json.return_value = {"models": []}
        process_list = Mock(status_code=200)
        process_list.json.return_value = {"models": []}
        with patch.object(main.requests, "get", side_effect=[tags, process_list]):
            response = self.client.get("/ready")
        self.assertEqual(response.status_code, 503)
        report = response.json()["detail"]
        self.assertFalse(report["checks"]["model"]["ready"])
        self.assertTrue(report["checks"]["faiss"]["ready"])
        self.assertTrue(report["checks"]["sqlite"]["ready"])

    def test_ask_validation_and_compatible_success_shape(self):
        self.assertEqual(self.client.post("/ask", json={"question": "   "}).status_code, 400)
        self.assertEqual(self.client.post("/ask", json={}).status_code, 422)
        self.assertEqual(
            self.client.post("/ask", json={"question": "x" * (main.settings.MAX_QUESTION_CHARS + 1)}).status_code,
            422,
        )

        with patch.object(main, "ask_question", return_value={
            "success": True,
            "answer": "Grounded test answer.",
            "sources": ["policy.pdf"],
        }):
            response = self.client.post("/ask", json={"question": "What is in the policy?"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"success", "answer", "sources"})
        self.assertEqual(response.json()["sources"], ["policy.pdf"])

    def test_ask_maps_ai_service_failures_to_http_status(self):
        with patch.object(main, "ask_question", side_effect=RAGServiceError(503, "Ollama unavailable")):
            response = self.client.post("/ask", json={"question": "A valid question"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("Ollama unavailable", response.json()["detail"])

    def test_embedding_model_is_cached_once_per_process(self):
        first = get_embedding_model(settings.EMBEDDING_MODEL)
        second = get_embedding_model(settings.EMBEDDING_MODEL)
        self.assertIs(first, second)

    def test_ollama_request_uses_keep_alive_and_bounded_output(self):
        response = Mock(status_code=200)
        response.json.return_value = {"response": '{"answer":"ok"}'}
        with patch.object(rag_engine.requests, "post", return_value=response) as post:
            self.assertEqual(rag_engine.call_ollama("test prompt"), {"answer": "ok"})
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["keep_alive"], settings.OLLAMA_KEEP_ALIVE)
        self.assertEqual(payload["options"]["num_predict"], settings.OLLAMA_NUM_PREDICT)

    def test_profile_validation_and_sqlite_persistence_in_temp_db(self):
        original_path = database.DATABASE_PATH
        with tempfile.TemporaryDirectory(prefix="ree-profile-regression-") as workspace:
            database.DATABASE_PATH = Path(workspace) / "profile.sqlite3"
            database.initialize_database()
            auth_service.create_first_administrator(
                "Profile Admin", "admin@example.test", "a secure profile passphrase"
            )
            client = TestClient(main.app)
            login = client.post(
                "/auth/login",
                json={"email": "admin@example.test", "password": "a secure profile passphrase"},
            )
            self.assertEqual(login.status_code, 200)
            client.headers.update({"X-CSRF-Token": client.cookies.get(main.settings.AUTH_CSRF_COOKIE)})
            try:
                initial = client.get("/profile")
                self.assertEqual(initial.status_code, 200)
                payload = {
                    "name": "  Regression User  ",
                    "email": "admin@example.test",
                    "department": " QA ",
                    "job_title": " Reviewer ",
                }
                updated = client.put("/profile", json=payload)
                expected = {
                    "name": "Regression User",
                    "email": "admin@example.test",
                    "department": "QA",
                    "job_title": "Reviewer",
                }
                self.assertEqual(updated.status_code, 200)
                saved_profile = client.get("/profile").json()
                self.assertEqual({key: saved_profile[key] for key in expected}, expected)
                self.assertEqual(
                    client.put("/profile", json={**payload, "email": "other@example.test"}).status_code,
                    422,
                )
                saved_profile = client.get("/profile").json()
                self.assertEqual({key: saved_profile[key] for key in expected}, expected)
                legacy = database.get_connection()
                try:
                    self.assertEqual(
                        tuple(legacy.execute("SELECT name,email,department,job_title FROM workspace_profile WHERE id=1").fetchone()),
                        ("Preethi", "", "", "Administrator"),
                    )
                finally:
                    legacy.close()
            finally:
                client.close()
                database.DATABASE_PATH = original_path

    def test_upload_success_duplicate_and_invalid_files_in_temp_folder(self):
        content = b"Regression upload policy content for isolated indexing.\n"
        original_cwd = os.getcwd()
        original_document_folder = document_service.DOCUMENT_FOLDER
        with tempfile.TemporaryDirectory(prefix="ree-upload-regression-") as workspace:
            os.chdir(workspace)
            document_service.DOCUMENT_FOLDER = "documents"
            try:
                success = self.client.post(
                    "/upload",
                    files=[("files", ("policy.txt", content, "text/plain"))],
                )
                duplicate = self.client.post(
                    "/upload",
                    files=[("files", ("same.txt", content, "text/plain"))],
                )
                unsupported = self.client.post(
                    "/upload",
                    files=[("files", ("bad.exe", content, "application/octet-stream"))],
                )
                empty = self.client.post(
                    "/upload",
                    files=[("files", ("empty.txt", b"", "text/plain"))],
                )

                self.assertEqual(success.status_code, 200)
                self.assertEqual(success.json()["total_vectors"], 1)
                self.assertTrue(rag_engine.get_knowledge_status()["ready"])
                self.assertEqual(rag_engine.get_knowledge_status()["vectors"], 1)
                self.assertEqual(duplicate.status_code, 409)
                self.assertEqual(unsupported.status_code, 400)
                self.assertEqual(empty.status_code, 400)
                self.assertEqual([p.name for p in Path("documents").iterdir()], ["policy.txt"])
            finally:
                document_service.DOCUMENT_FOLDER = original_document_folder
                os.chdir(original_cwd)

    def test_existing_index_alignment_and_retrieval_sources(self):
        status = rag_engine.get_knowledge_status()
        self.assertTrue(status["ready"])
        self.assertGreaterEqual(status["vectors"], 203)
        self.assertEqual(status["vectors"], status["chunks"])
        cases = {
            "What is maternity leave policy?": "Analytix-hub- Leave Policy- 2026 (1).pdf",
            "How does WorkMind AI identify conflicts between requirements and QA?": "WorkMind_AI_Complete_Project_Proposal.docx",
            "What does REE support in PowerPoint document extraction?": "ree_upload_test.pptx",
        }
        for question, expected_source in cases.items():
            with self.subTest(question=question):
                retrieved = rag_engine.retrieve_documents(question)
                self.assertTrue(retrieved)
                self.assertEqual(retrieved[0]["source"], expected_source)

    def test_unsupported_question_abstains_without_sources(self):
        answer, sources = rag_engine.generate_answer("What color is the CEO's private car?")
        self.assertEqual(answer, rag_engine.MISSING_ANSWER)
        self.assertEqual(sources, [])

    def test_index_artifact_commit_rolls_back_in_temp_folder(self):
        original_index_path = index_documents.INDEX_PATH
        original_metadata_path = index_documents.METADATA_PATH
        with tempfile.TemporaryDirectory(prefix="ree-index-regression-") as workspace:
            index_path = str(Path(workspace) / "index.faiss")
            metadata_path = str(Path(workspace) / "metadata.json")
            index_documents.INDEX_PATH = index_path
            index_documents.METADATA_PATH = metadata_path
            try:
                prior = faiss.IndexFlatIP(2)
                prior.add(np.asarray([[1.0, 0.0]], dtype="float32"))
                faiss.write_index(prior, index_path)
                Path(metadata_path).write_text('[{"source":"prior"}]', encoding="utf-8")

                replacement = faiss.IndexFlatIP(2)
                replacement.add(np.asarray([[0.0, 1.0]], dtype="float32"))
                old_index = Path(index_path).read_bytes()
                old_metadata = Path(metadata_path).read_bytes()
                real_replace = os.replace
                failure = {"raised": False}

                def fail_once(source, target):
                    if str(source).startswith(metadata_path) and str(source).endswith(".tmp") and not failure["raised"]:
                        failure["raised"] = True
                        raise OSError("injected commit failure")
                    return real_replace(source, target)

                with patch("index_documents.os.replace", side_effect=fail_once):
                    with self.assertRaises(OSError):
                        index_documents.save_index_artifacts(replacement, [{"source": "new"}])

                self.assertEqual(Path(index_path).read_bytes(), old_index)
                self.assertEqual(Path(metadata_path).read_bytes(), old_metadata)
            finally:
                index_documents.INDEX_PATH = original_index_path
                index_documents.METADATA_PATH = original_metadata_path


if __name__ == "__main__":
    unittest.main(verbosity=2)
