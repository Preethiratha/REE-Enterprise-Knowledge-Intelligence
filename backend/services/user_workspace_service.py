"""Per-account document storage and FAISS indexes for standard users."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

import faiss

from backend.core.config import settings
from backend.services import document_service


_workspace_lock = threading.RLock()
_index_cache: dict[tuple[str, int], tuple[tuple[int, int, int, int], object, list[dict]]] = {}


def workspace_paths(user_id: int) -> dict[str, Path]:
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id < 1:
        raise ValueError("Invalid account workspace.")
    root = Path(settings.USER_WORKSPACE_FOLDER).expanduser().resolve()
    account_root = (root / str(user_id)).resolve()
    if account_root.parent != root:
        raise ValueError("Invalid account workspace.")
    return {
        "root": account_root,
        "documents": account_root / "documents",
        "index": account_root / "company_index.faiss",
        "metadata": account_root / "metadata.json",
    }


def _artifact_signature(paths: dict[str, Path]) -> tuple[int, int, int, int] | None:
    try:
        index_stat = paths["index"].stat()
        metadata_stat = paths["metadata"].stat()
    except OSError:
        return None
    return (index_stat.st_mtime_ns, index_stat.st_size, metadata_stat.st_mtime_ns, metadata_stat.st_size)


def _load_index(user_id: int):
    paths = workspace_paths(user_id)
    cache_key = (str(paths["root"]), user_id)
    signature = _artifact_signature(paths)
    if signature is None:
        return None, []
    with _workspace_lock:
        cached = _index_cache.get(cache_key)
        if cached and cached[0] == signature:
            return cached[1], cached[2]
        index = faiss.read_index(str(paths["index"]))
        with paths["metadata"].open("r", encoding="utf-8") as file:
            chunks = json.load(file)
        if not isinstance(chunks, list) or index.ntotal != len(chunks):
            raise RuntimeError("This account's document index is unavailable or inconsistent.")
        if index.d != rag_embedding_dimension():
            raise RuntimeError("This account's document index uses an incompatible embedding model.")
        _index_cache[cache_key] = (signature, index, chunks)
        return index, chunks


def rag_embedding_dimension() -> int:
    import rag_engine

    return int(rag_engine.model.get_embedding_dimension())


def list_documents(user_id: int) -> list[str]:
    folder = workspace_paths(user_id)["documents"]
    if not folder.is_dir():
        return []
    return sorted(
        item.name for item in folder.iterdir()
        if item.is_file() and item.suffix.lower() in document_service.SUPPORTED_EXTENSIONS
    )


def knowledge_stats(user_id: int) -> tuple[int, int]:
    names = list_documents(user_id)
    _, chunks = _load_index(user_id)
    return len(names), len(chunks)


def retrieve_documents(user_id: int, question: str) -> list[dict]:
    index, chunks = _load_index(user_id)
    if index is None or index.ntotal == 0:
        return []
    import rag_engine

    return rag_engine.retrieve_documents(
        question,
        index_override=index,
        chunks_override=chunks,
    )


def authorized_chunks(user_id: int) -> list[dict]:
    """Return all chunks from exactly one authenticated user's private index."""
    _, chunks = _load_index(user_id)
    return list(chunks)


def upload_documents(user_id: int, uploaded_files: list) -> dict:
    """Save and index files strictly inside the authenticated account folder."""
    paths = workspace_paths(user_id)
    paths["documents"].mkdir(parents=True, exist_ok=True)
    if not uploaded_files:
        raise ValueError("Please select at least one document.")

    for item in uploaded_files:
        valid, message = document_service.validate_document(item.filename or "")
        if not valid:
            raise ValueError(message)

    saved = []
    with _workspace_lock:
        try:
            for item in uploaded_files:
                saved.append(document_service.save_document(item, str(paths["documents"])))
            result = document_service.rebuild_knowledge_index(
                str(paths["documents"]), str(paths["index"]), str(paths["metadata"])
            )
            _index_cache.pop((str(paths["root"]), user_id), None)
            index, chunks = _load_index(user_id)
            if index is None or index.ntotal != len(chunks):
                raise RuntimeError("Account document index did not validate after upload.")
            return {
                "success": True,
                "message": "Documents uploaded to your private workspace and indexed successfully.",
                "uploaded_documents": saved,
                "total_chunks": result["total_chunks"],
                "total_vectors": result["total_vectors"],
            }
        except Exception:
            # Keep successfully stored files for a safe retry if indexing fails.
            # They remain private to this account and are never added to the shared index.
            raise


def document_path(user_id: int, filename: str) -> Path:
    clean_name = os.path.basename((filename or "").replace("\\", "/"))
    if not clean_name or clean_name != filename or clean_name.startswith("."):
        raise FileNotFoundError("Document not found in this account workspace.")
    root = workspace_paths(user_id)["documents"].resolve()
    path = (root / clean_name).resolve()
    if path.parent != root or not path.is_file() or path.is_symlink():
        raise FileNotFoundError("Document not found in this account workspace.")
    return path
