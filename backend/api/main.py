
import os
import time
from datetime import datetime, timezone

from fastapi import FastAPI, UploadFile, File, HTTPException, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
import requests

import rag_engine

from backend.core.config import settings
from backend.core.logger import get_logger
from backend.services.rag_service import ask_question, RAGServiceError
from backend.services import auth_service
from backend.services import user_workspace_service
from backend.api.auth import router as auth_router, require_user, require_admin

from backend.services.document_service import (
    save_document,
    rebuild_knowledge_index,
    delete_document,
    validate_document,
    DuplicateDocumentError
)
from backend.database import check_database_readiness, initialize_database


# =========================================
# INITIALIZE APPLICATION
# =========================================

app = FastAPI(
    title=settings.APP_NAME,
    description=settings.APP_DESCRIPTION,
    version=settings.VERSION
)
app.include_router(auth_router)

logger = get_logger("REE.API")


@app.on_event("startup")
def initialize_auth_schema():
    initialize_database()


@app.exception_handler(auth_service.AuthError)
async def auth_error_handler(_request: Request, error: auth_service.AuthError):
    headers = {}
    if error.status_code == 429:
        headers["Retry-After"] = str(settings.AUTH_LOGIN_WINDOW_MINUTES * 60)
    return JSONResponse(
        {"detail": error.message, "code": error.code},
        status_code=error.status_code,
        headers=headers,
    )


# =========================================
# REQUEST MODEL
# =========================================

class QuestionRequest(BaseModel):
    question: str = Field(max_length=settings.MAX_QUESTION_CHARS)


class ProfileRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    department: str = Field(default="", max_length=120)
    job_title: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=254)

    @field_validator("name")
    @classmethod
    def clean_required_name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Name cannot be empty.")
        return value

    @field_validator("department")
    @classmethod
    def clean_department(cls, value):
        return value.strip()

    @field_validator("job_title")
    @classmethod
    def clean_job_title(cls, value):
        if value is None:
            return None
        return value.strip() or "User"


# =========================================
# HEALTH CHECK
# =========================================

@app.get("/")
def home():

    return {
        "application": settings.APP_NAME,
        "status": "running",
        "message": "Welcome to REE Enterprise Knowledge Intelligence"
    }


@app.get("/ready")
def readiness():
    """Report readiness of FastAPI, Ollama/model, FAISS, and SQLite."""
    timeout = settings.READINESS_TIMEOUT_SECONDS
    checks = {"fastapi": {"ready": True, "detail": "FastAPI is responding."}}

    ollama_started = time.perf_counter()
    try:
        tags_response = requests.get(
            f"{settings.OLLAMA_BASE_URL}/api/tags",
            timeout=timeout,
        )
        tags_response.raise_for_status()
        tags_payload = tags_response.json()
        installed_models = tags_payload.get("models", []) if isinstance(tags_payload, dict) else []
        available_names = {
            model.get("name") or model.get("model")
            for model in installed_models
            if isinstance(model, dict)
        }
        ollama_ready = True
        ollama_detail = "Ollama is responding."
    except (requests.RequestException, ValueError) as error:
        installed_models = []
        available_names = set()
        ollama_ready = False
        ollama_detail = f"Ollama is unavailable: {type(error).__name__}."

    checks["ollama"] = {
        "ready": ollama_ready,
        "detail": ollama_detail,
        "response_ms": round((time.perf_counter() - ollama_started) * 1000, 1),
    }

    model_available = settings.OLLAMA_MODEL in available_names
    model_loaded = False
    if ollama_ready:
        try:
            process_response = requests.get(
                f"{settings.OLLAMA_BASE_URL}/api/ps",
                timeout=timeout,
            )
            process_response.raise_for_status()
            process_payload = process_response.json()
            running_models = process_payload.get("models", []) if isinstance(process_payload, dict) else []
            model_loaded = any(
                item.get("name") == settings.OLLAMA_MODEL
                or item.get("model") == settings.OLLAMA_MODEL
                for item in running_models
                if isinstance(item, dict)
            )
        except (requests.RequestException, ValueError):
            # Model availability is required; loaded state is informative because
            # Ollama may unload it after its configured keep-alive interval.
            model_loaded = False

    checks["model"] = {
        "ready": model_available,
        "available": model_available,
        "loaded": model_loaded,
        "name": settings.OLLAMA_MODEL,
        "detail": (
            "Configured model is installed."
            if model_available
            else "Configured model is not installed in Ollama."
        ),
    }

    try:
        checks["embedding"] = rag_engine.get_embedding_status()
    except Exception:
        logger.exception("Embedding model readiness check failed")
        checks["embedding"] = {
            "ready": False,
            "loaded": False,
            "name": settings.EMBEDDING_MODEL,
            "detail": "Embedding model is unavailable.",
        }

    try:
        knowledge = rag_engine.get_knowledge_status()
        checks["faiss"] = {
            "ready": knowledge["ready"],
            "vectors": knowledge["vectors"],
            "chunks": knowledge["chunks"],
            "dimension": knowledge["dimension"],
            "detail": "FAISS vectors and metadata are aligned."
            if knowledge["ready"]
            else "FAISS vectors and metadata are not aligned.",
        }
    except Exception:
        logger.exception("FAISS readiness check failed")
        checks["faiss"] = {"ready": False, "detail": "FAISS index is unavailable."}

    checks["sqlite"] = check_database_readiness()
    ready = all(check.get("ready", False) for check in checks.values())
    report = {
        "status": "ready" if ready else "not_ready",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "checks": checks,
    }
    if not ready:
        raise HTTPException(status_code=503, detail=report)
    return report


@app.get("/profile")
def get_profile(session: dict = Depends(require_user)):
    """Return the authenticated user's account-specific profile."""
    return auth_service.get_profile(session["user_id"])


@app.put("/profile")
def update_profile(request: ProfileRequest, session: dict = Depends(require_user)):
    """Update only the authenticated account's profile fields."""
    try:
        existing = auth_service.get_profile(session["user_id"])
        if request.email is not None and request.email.strip().casefold() != existing["email"]:
            raise HTTPException(status_code=422, detail="Email address cannot be changed from profile settings.")
        return auth_service.update_profile(
            session["user_id"], request.name, request.department, request.job_title
        )
    except auth_service.AuthError:
        raise
    except HTTPException:
        raise
    except Exception:
        logger.exception("Profile update failed")
        raise HTTPException(status_code=500, detail="Unable to save profile.")


# =========================================
# AI QUESTION ANSWERING
# =========================================

@app.post("/ask")
def ask(request: QuestionRequest, _session: dict = Depends(require_user)):

    if not request.question.strip():

        raise HTTPException(
            status_code=400,
            detail="Please enter a question."
        )

    logger.info("API received a question")

    started = time.perf_counter()
    try:
        workspace_user_id = (
            _session["user"]["id"]
            if _session["user"]["role"] == "user"
            else None
        )
        result = ask_question(request.question, workspace_user_id=workspace_user_id)
        return result
    except RAGServiceError as error:
        logger.error(
            "Question answering failed status=%s elapsed_seconds=%.3f",
            error.status_code,
            time.perf_counter() - started,
        )
        raise HTTPException(
            status_code=error.status_code,
            detail=str(error),
        ) from error
    finally:
        logger.info(
            "Ask endpoint completed elapsed_seconds=%.3f",
            time.perf_counter() - started,
        )


# =========================================
# DOCUMENT UPLOAD
# =========================================

@app.post("/upload")
def upload_documents(
    files: list[UploadFile] = File(...),
    _session: dict = Depends(require_user),
):

    uploaded_names = []
    saved_paths = []

    try:

        # Validate request

        if not files:

            raise HTTPException(
                status_code=400,
                detail="Please select at least one document."
            )

        # Validate all selected files first

        for uploaded_file in files:

            if not uploaded_file.filename:

                raise HTTPException(
                    status_code=400,
                    detail="A file has no filename."
                )

            valid, message = validate_document(
                uploaded_file.filename
            )

            if not valid:

                raise HTTPException(
                    status_code=400,
                    detail=message
                )

        if _session["user"]["role"] == "user":
            result = user_workspace_service.upload_documents(
                _session["user"]["id"], files
            )
            logger.info(
                "Private documents indexed for account_id=%s count=%s",
                _session["user"]["id"],
                len(result["uploaded_documents"]),
            )
            return result

        # Save documents

        for uploaded_file in files:

            try:

                filename = save_document(uploaded_file)

                uploaded_names.append(filename)

                saved_paths.append(
                    os.path.join(settings.DOCUMENT_FOLDER, filename)
                )

            except DuplicateDocumentError as error:

                # Roll back files saved earlier in this batch

                for path in saved_paths:

                    if os.path.exists(path):
                        os.remove(path)

                logger.warning(
                    "Duplicate upload rejected: %s",
                    error
                )

                raise HTTPException(
                    status_code=409,
                    detail=str(error)
                )

            except FileExistsError as error:

                for path in saved_paths:

                    if os.path.exists(path):
                        os.remove(path)

                raise HTTPException(
                    status_code=409,
                    detail=str(error)
                )

            except ValueError as error:

                for path in saved_paths:

                    if os.path.exists(path):
                        os.remove(path)

                raise HTTPException(
                    status_code=400,
                    detail=str(error)
                )

        logger.info(
            "Documents uploaded: %s",
            uploaded_names
        )

        # Rebuild knowledge index

        logger.info("Starting knowledge indexing")

        indexing_result = rebuild_knowledge_index()

        # Refresh only the FAISS index and metadata; keep the shared embedding
        # model loaded in memory.
        knowledge = rag_engine.reload_knowledge_base()
        if not knowledge["ready"]:
            raise RuntimeError("Rebuilt FAISS index is not aligned with metadata.")

        logger.info(
            "RAG engine reloaded successfully"
        )

        return {
            "success": True,
            "message": "Documents uploaded and indexed successfully.",
            "uploaded_documents": uploaded_names,
            "total_chunks": indexing_result["total_chunks"],
            "total_vectors": indexing_result["total_vectors"]
        }

    except HTTPException:

        raise

    except DuplicateDocumentError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    except FileExistsError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    except Exception:

        logger.exception(
            "Document upload or indexing failed"
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Document upload or indexing failed. "
                "Check server logs."
            )
        )

    finally:

        for uploaded_file in files:

            uploaded_file.file.close()


@app.delete("/documents/{filename}")
def remove_document(filename: str, _session: dict = Depends(require_admin)):
    """Delete one shared document only for administrators and rebuild FAISS."""
    try:
        return delete_document(filename)
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except Exception as error:
        logger.exception("Administrator document removal failed")
        raise HTTPException(status_code=500, detail="Document removal failed; the prior document was restored when possible.") from error
