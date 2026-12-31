
import os
import hashlib
import logging
import shutil
import tempfile
import uuid

from pathlib import Path

from backend.core.config import settings

logger = logging.getLogger("REE.DOCUMENTS")


# =========================================
# CONFIGURATION
# =========================================

DOCUMENT_FOLDER = settings.DOCUMENT_FOLDER

MAX_FILE_SIZE = settings.MAX_UPLOAD_SIZE_BYTES

SUPPORTED_EXTENSIONS = {
    # Documents
    ".pdf",
    ".txt",
    ".md",
    ".docx",

    # Spreadsheets
    ".xlsx",
    ".xlsm",
    ".csv",

    # Presentations
    ".pptx",

    # Structured data
    ".json",

    # Web documents
    ".html",
    ".htm",

    # Images with OCR
    ".png",
    ".jpg",
    ".jpeg",
    ".bmp",
    ".tif",
    ".tiff"
}


# =========================================
# DOCUMENT VALIDATION
# =========================================

class DuplicateDocumentError(Exception):
    """Raised when identical document content already exists."""
    pass


def validate_document(filename):

    if not filename or not filename.strip():
        return False, "Filename cannot be empty."

    filename = os.path.basename(filename)

    extension = Path(filename).suffix.lower()

    if extension not in SUPPORTED_EXTENSIONS:
        return False, (
            f"Unsupported format: {extension or 'No extension'}. "
            f"Supported formats: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )

    if filename.startswith("."):
        return False, "Hidden filenames are not allowed."

    return True, "Document format is supported."


# =========================================
# FILE HASH GENERATION
# =========================================

def calculate_file_hash(file_content):

    return hashlib.sha256(file_content).hexdigest()


def find_duplicate_document(file_hash, document_folder=None):

    document_folder = document_folder or DOCUMENT_FOLDER
    os.makedirs(document_folder, exist_ok=True)

    for filename in os.listdir(document_folder):

        file_path = os.path.join(
            document_folder,
            filename
        )

        if not os.path.isfile(file_path):
            continue

        if Path(filename).suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue

        try:

            hasher = hashlib.sha256()

            with open(file_path, "rb") as file:

                for block in iter(
                    lambda: file.read(1024 * 1024),
                    b""
                ):
                    hasher.update(block)

            if hasher.hexdigest() == file_hash:
                return filename

        except OSError:

            logger.exception(
                "Unable to calculate hash for %s",
                filename
            )

    return None


# =========================================
# SAVE DOCUMENT
# =========================================

def save_document(uploaded_file, document_folder=None):

    document_folder = document_folder or DOCUMENT_FOLDER
    os.makedirs(document_folder, exist_ok=True)

    original_filename = uploaded_file.filename or ""

    filename = os.path.basename(
        original_filename.replace("\\", "/")
    )

    valid, message = validate_document(filename)

    if not valid:
        raise ValueError(message)

    # Read file content with a size limit.

    uploaded_file.file.seek(0)

    file_content = uploaded_file.file.read(
        MAX_FILE_SIZE + 1
    )

    uploaded_file.file.seek(0)

    if not file_content:
        raise ValueError("The uploaded document is empty.")

    if len(file_content) > MAX_FILE_SIZE:
        raise ValueError(
            "File size exceeds the maximum limit of 50 MB."
        )

    # Calculate content hash.

    file_hash = calculate_file_hash(file_content)

    # Check whether identical content already exists.

    duplicate = find_duplicate_document(file_hash, document_folder)

    if duplicate:

        logger.warning(
            "Duplicate document detected: %s",
            duplicate
        )

        raise DuplicateDocumentError(
            f"Identical document already exists: {duplicate}"
        )

    # Prevent accidental filename replacement.

    file_path = os.path.join(
        document_folder,
        filename
    )

    if os.path.exists(file_path):

        raise FileExistsError(
            f"A different document with this filename "
            f"already exists: {filename}"
        )

    # Save using a temporary file first.

    temporary_filename = (
        f".{uuid.uuid4().hex}.tmp"
    )

    temporary_path = os.path.join(
        document_folder,
        temporary_filename
    )

    try:

        with open(temporary_path, "xb") as file:
            file.write(file_content)
            file.flush()
            os.fsync(file.fileno())

        os.replace(
            temporary_path,
            file_path
        )

    except Exception:

        if os.path.exists(temporary_path):
            os.remove(temporary_path)

        raise

    logger.info(
        "Document saved successfully: %s | Size: %s bytes",
        filename,
        len(file_content)
    )

    return filename


# =========================================
# REBUILD KNOWLEDGE INDEX
# =========================================

def rebuild_knowledge_index(document_folder=None, index_path=None, metadata_path=None):

    from index_documents import build_index

    logger.info("Starting knowledge index rebuild")

    index, chunks = build_index(document_folder, index_path, metadata_path)

    logger.info(
        "Knowledge index rebuilt. Total chunks: %s",
        len(chunks)
    )

    return {
        "success": True,
        "total_chunks": len(chunks),
        "total_vectors": index.ntotal
    }


def delete_document(filename):
    """Remove one shared document and rebuild FAISS, restoring it on failure."""
    import rag_engine

    clean_name = os.path.basename((filename or "").replace("\\", "/"))
    if not clean_name or clean_name != filename or clean_name.startswith("."):
        raise ValueError("Invalid document name.")
    if Path(clean_name).suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise ValueError("Unsupported document type.")

    root = Path(DOCUMENT_FOLDER).resolve()
    original_path = root / clean_name
    if original_path.is_symlink():
        raise ValueError("Symbolic-link documents cannot be removed.")
    path = original_path.resolve()
    if path.parent != root or path.name != clean_name or not path.is_file():
        raise FileNotFoundError("Document was not found in the shared workspace.")

    readable_files = [
        item for item in root.iterdir()
        if item.is_file() and item.suffix.lower() in SUPPORTED_EXTENSIONS
    ]
    if len(readable_files) <= 1:
        raise ValueError("The final indexed document cannot be removed while the workspace requires a readable document.")

    quarantine_dir = Path(tempfile.mkdtemp(prefix="ree-document-delete-", dir=str(root.parent)))
    quarantined = quarantine_dir / clean_name
    moved = False
    preserve_quarantine = False
    try:
        os.replace(path, quarantined)
        moved = True
        result = rebuild_knowledge_index()
        knowledge = rag_engine.reload_knowledge_base()
        if not knowledge.get("ready"):
            raise RuntimeError("The rebuilt FAISS index is not aligned with its metadata.")
        quarantined.unlink()
        return {"success": True, "filename": clean_name, **result}
    except Exception:
        if moved and quarantined.exists():
            try:
                os.replace(quarantined, path)
                rebuild_knowledge_index()
                rag_engine.reload_knowledge_base()
            except Exception:
                preserve_quarantine = quarantined.exists()
                logger.exception(
                    "Unable to restore the document/index after delete failure; recovery file=%s",
                    quarantined,
                )
        raise
    finally:
        if not preserve_quarantine:
            shutil.rmtree(quarantine_dir, ignore_errors=True)
