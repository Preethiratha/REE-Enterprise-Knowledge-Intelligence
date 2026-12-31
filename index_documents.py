
import os
import json
import shutil
import uuid
import faiss

from backend.core.config import settings
from create_embeddings import (
    generate_embeddings,
    load_documents,
    create_chunks
)


# ---------------------------------
# CONFIGURATION
# ---------------------------------

INDEX_PATH = settings.INDEX_PATH
METADATA_PATH = settings.METADATA_PATH


def save_index_artifacts(index, chunks, index_path=None, metadata_path=None):
    """Stage index and metadata files, then restore the prior pair on errors."""
    index_path = index_path or INDEX_PATH
    metadata_path = metadata_path or METADATA_PATH
    token = uuid.uuid4().hex
    staged_index = f"{index_path}.{token}.tmp"
    staged_metadata = f"{metadata_path}.{token}.tmp"
    backup_index = f"{index_path}.{token}.bak"
    backup_metadata = f"{metadata_path}.{token}.bak"

    for output_path in (index_path, metadata_path):
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

    index_existed = os.path.exists(index_path)
    metadata_existed = os.path.exists(metadata_path)
    index_committed = False
    metadata_committed = False
    preserve_backups = False

    try:
        faiss.write_index(index, staged_index)
        with open(staged_metadata, "w", encoding="utf-8") as file:
            json.dump(chunks, file, indent=4, ensure_ascii=False)

        if index_existed:
            shutil.copy2(index_path, backup_index)
        if metadata_existed:
            shutil.copy2(metadata_path, backup_metadata)

        os.replace(staged_index, index_path)
        index_committed = True
        os.replace(staged_metadata, metadata_path)
        metadata_committed = True

    except Exception as error:
        rollback_errors = []
        for committed, existed, target, backup in (
            (index_committed, index_existed, index_path, backup_index),
            (metadata_committed, metadata_existed, metadata_path, backup_metadata),
        ):
            if not committed:
                continue
            try:
                if existed:
                    os.replace(backup, target)
                elif os.path.exists(target):
                    os.remove(target)
            except OSError as rollback_error:
                rollback_errors.append(rollback_error)

        if rollback_errors:
            preserve_backups = True
            raise RuntimeError(
                "Index commit failed and automatic rollback was incomplete. "
                "A backup file was retained for recovery."
            ) from error
        raise

    finally:
        for path in (staged_index, staged_metadata):
            if os.path.exists(path):
                os.remove(path)
        if not preserve_backups:
            for path in (backup_index, backup_metadata):
                if os.path.exists(path):
                    os.remove(path)


# ---------------------------------
# BUILD FAISS INDEX
# ---------------------------------

def build_index(document_folder=None, index_path=None, metadata_path=None):

    print("\nLoading company documents...")

    documents = load_documents(document_folder)

    if not documents:
        raise ValueError("No readable documents found.")

    print("Documents loaded:", len(documents))

    print("\nCreating document chunks...")

    chunks = create_chunks(documents)

    if not chunks:
        raise ValueError("No document chunks generated.")

    print("Chunks generated:", len(chunks))

    print("\nGenerating embeddings...")

    embeddings = generate_embeddings(chunks)

    dimension = embeddings.shape[1]

    print("\nCreating FAISS index...")

    index = faiss.IndexFlatIP(dimension)

    index.add(embeddings)

    save_index_artifacts(index, chunks, index_path, metadata_path)

    print("\n================================")
    print("FAISS INDEX CREATED SUCCESSFULLY")
    print("================================")

    print("Total documents:", len(documents))
    print("Total chunks:", len(chunks))
    print("Vector dimensions:", dimension)
    print("FAISS vectors:", index.ntotal)

    print("\nSaved files:")
    print(index_path or INDEX_PATH)
    print(metadata_path or METADATA_PATH)

    return index, chunks


# ---------------------------------
# EXECUTION
# ---------------------------------

if __name__ == "__main__":

    build_index()
