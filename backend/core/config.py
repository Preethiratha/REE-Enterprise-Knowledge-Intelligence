"""Environment-backed configuration for the REE workspace."""

import os
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"
ENV_FILE = Path(os.getenv("REE_ENV_FILE", DEFAULT_ENV_FILE))
if ENV_FILE.is_file():
    load_dotenv(ENV_FILE, override=False)


def _integer(name, default, minimum=1, maximum=None):
    raw_value = os.getenv(name)
    try:
        value = int(raw_value) if raw_value is not None else default
    except ValueError as error:
        raise ValueError(f"{name} must be an integer.") from error

    if value < minimum or (maximum is not None and value > maximum):
        upper_bound = f" and at most {maximum}" if maximum is not None else ""
        raise ValueError(f"{name} must be at least {minimum}{upper_bound}.")
    return value


def _number(name, default, minimum=0.0, maximum=None):
    raw_value = os.getenv(name)
    try:
        value = float(raw_value) if raw_value is not None else default
    except ValueError as error:
        raise ValueError(f"{name} must be a number.") from error

    if value < minimum or (maximum is not None and value > maximum):
        upper_bound = f" and at most {maximum}" if maximum is not None else ""
        raise ValueError(f"{name} must be at least {minimum}{upper_bound}.")
    return value


class Settings:
    APP_NAME = os.getenv("REE_APP_NAME", "REE")
    APP_DESCRIPTION = "Enterprise Knowledge Intelligence"
    VERSION = "1.0.0"
    ENVIRONMENT = os.getenv("REE_ENVIRONMENT", "development").strip() or "development"

    API_BASE_URL = os.getenv("REE_API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    OLLAMA_BASE_URL = os.getenv("REE_OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    OLLAMA_MODEL = os.getenv("REE_OLLAMA_MODEL", "llama3.2:3b").strip()
    OLLAMA_TIMEOUT_SECONDS = _integer("REE_OLLAMA_TIMEOUT_SECONDS", 180, minimum=1)
    OLLAMA_KEEP_ALIVE = os.getenv("REE_OLLAMA_KEEP_ALIVE", "30m").strip() or "30m"
    OLLAMA_NUM_PREDICT = _integer("REE_OLLAMA_NUM_PREDICT", 768, minimum=32, maximum=4096)
    OLLAMA_SUMMARY_NUM_PREDICT = _integer(
        "REE_OLLAMA_SUMMARY_NUM_PREDICT", 1536, minimum=128, maximum=4096
    )
    RAG_SUMMARY_REQUEST_TIMEOUT_SECONDS = _integer(
        "REE_RAG_SUMMARY_REQUEST_TIMEOUT_SECONDS", 900, minimum=60, maximum=7200
    )
    RAG_OUTPUT_RETRIES = _integer("REE_RAG_OUTPUT_RETRIES", 1, minimum=0, maximum=2)

    EMBEDDING_MODEL = os.getenv("REE_EMBEDDING_MODEL", "all-MiniLM-L6-v2").strip()
    RAG_TOP_K = _integer("REE_RAG_TOP_K", 15, minimum=1, maximum=100)
    RAG_MAX_CONTEXT_CHUNKS = _integer("REE_RAG_MAX_CONTEXT_CHUNKS", 12, minimum=1, maximum=100)
    RAG_MAX_CHUNKS_PER_DOCUMENT = _integer(
        "REE_RAG_MAX_CHUNKS_PER_DOCUMENT", 8, minimum=1, maximum=100
    )
    RAG_MAX_CONTEXT_CHARS = _integer("REE_RAG_MAX_CONTEXT_CHARS", 8000, minimum=500)
    RAG_SIMILARITY_THRESHOLD = _number(
        "REE_RAG_SIMILARITY_THRESHOLD", 0.30, minimum=0.0, maximum=1.0
    )
    MAX_QUESTION_CHARS = _integer("REE_MAX_QUESTION_CHARS", 8000, minimum=1)
    READINESS_TIMEOUT_SECONDS = _number("REE_READINESS_TIMEOUT_SECONDS", 2.0, minimum=0.1, maximum=30.0)

    STREAMLIT_BASE_URL = os.getenv(
        "REE_STREAMLIT_BASE_URL", "http://127.0.0.1:8502"
    ).rstrip("/")
    AUTH_SESSION_COOKIE = os.getenv("REE_AUTH_SESSION_COOKIE", "ree_session").strip() or "ree_session"
    AUTH_CSRF_COOKIE = os.getenv("REE_AUTH_CSRF_COOKIE", "ree_csrf").strip() or "ree_csrf"
    AUTH_SESSION_HOURS = _integer("REE_AUTH_SESSION_HOURS", 12, minimum=1, maximum=168)
    AUTH_REMEMBER_DAYS = _integer("REE_AUTH_REMEMBER_DAYS", 30, minimum=1, maximum=90)
    AUTH_LOGIN_FAILURE_LIMIT = _integer("REE_AUTH_LOGIN_FAILURE_LIMIT", 5, minimum=1, maximum=100)
    AUTH_LOGIN_WINDOW_MINUTES = _integer("REE_AUTH_LOGIN_WINDOW_MINUTES", 15, minimum=1, maximum=1440)
    AUTH_PASSWORD_RESET_MINUTES = _integer(
        "REE_AUTH_PASSWORD_RESET_MINUTES", 30, minimum=5, maximum=1440
    )
    AUTH_TERMS_VERSION = os.getenv("REE_AUTH_TERMS_VERSION", "2026-01").strip() or "2026-01"
    AUTH_PRIVACY_VERSION = os.getenv("REE_AUTH_PRIVACY_VERSION", "2026-01").strip() or "2026-01"
    _cookie_secure_raw = os.getenv("REE_AUTH_COOKIE_SECURE")
    AUTH_COOKIE_SECURE = (
        _cookie_secure_raw.strip().lower() in {"1", "true", "yes", "on"}
        if _cookie_secure_raw is not None
        else ENVIRONMENT.lower() not in {"development", "dev", "local", "test"}
    )

    SMTP_HOST = os.getenv("REE_SMTP_HOST", "").strip()
    SMTP_PORT = _integer("REE_SMTP_PORT", 587, minimum=1, maximum=65535)
    SMTP_USERNAME = os.getenv("REE_SMTP_USERNAME", "").strip()
    SMTP_PASSWORD = os.getenv("REE_SMTP_PASSWORD", "")
    SMTP_FROM = os.getenv("REE_SMTP_FROM", "").strip()
    SMTP_USE_STARTTLS = os.getenv("REE_SMTP_USE_STARTTLS", "true").strip().lower() in {
        "1", "true", "yes", "on"
    }
    SMTP_TIMEOUT_SECONDS = _number("REE_SMTP_TIMEOUT_SECONDS", 10.0, minimum=1.0, maximum=120.0)

    DOCUMENT_FOLDER = os.getenv("REE_DOCUMENT_FOLDER", "documents").strip() or "documents"
    USER_WORKSPACE_FOLDER = os.getenv(
        "REE_USER_WORKSPACE_FOLDER",
        str(PROJECT_ROOT / "user_workspaces"),
    ).strip() or str(PROJECT_ROOT / "user_workspaces")
    INDEX_PATH = os.getenv("REE_INDEX_PATH", "company_index.faiss").strip() or "company_index.faiss"
    METADATA_PATH = os.getenv("REE_METADATA_PATH", "metadata.json").strip() or "metadata.json"
    DATABASE_PATH = Path(
        os.getenv(
            "REE_DATABASE_PATH",
            str(PROJECT_ROOT / "backend" / "database" / "ree_workspace.sqlite3"),
        )
    )
    MAX_UPLOAD_SIZE_BYTES = _integer(
        "REE_MAX_UPLOAD_SIZE_BYTES", 50 * 1024 * 1024, minimum=1
    )
    OCR_TESSERACT_PATH = os.getenv(
        "REE_OCR_TESSERACT_PATH",
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    ).strip()
    OCR_LANGUAGE = os.getenv("REE_OCR_LANGUAGE", "eng").strip() or "eng"
    OCR_CONFIG = os.getenv("REE_OCR_CONFIG", "--psm 6").strip() or "--psm 6"


settings = Settings()
