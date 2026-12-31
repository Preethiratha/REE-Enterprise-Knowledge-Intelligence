
import numpy as np

from chunk_documents import load_documents, create_chunks
from backend.core.config import settings
from backend.services.model_registry import get_embedding_model


# =========================================
# CONFIGURATION
# =========================================

MODEL_NAME = settings.EMBEDDING_MODEL


# =========================================
# LOAD EMBEDDING MODEL
# =========================================

model = get_embedding_model(MODEL_NAME)


# =========================================
# GENERATE DOCUMENT EMBEDDINGS
# =========================================

def generate_embeddings(chunks):

    if not chunks:
        raise ValueError("No document chunks available.")

    # Use document title + section + content
    texts = [
        chunk["embedding_text"]
        for chunk in chunks
    ]

    print("\nGenerating context-aware embeddings...")

    embeddings = model.encode(
        texts,
        normalize_embeddings=True,
        show_progress_bar=True,
        convert_to_numpy=True
    )

    embeddings = np.asarray(
        embeddings,
        dtype="float32"
    )

    return embeddings


# =========================================
# TEST EMBEDDING ENGINE
# =========================================

if __name__ == "__main__":

    documents = load_documents()

    chunks = create_chunks(documents)

    embeddings = generate_embeddings(chunks)

    print("\n================================")
    print("CONTEXT-AWARE EMBEDDINGS SUCCESSFUL")
    print("================================")

    print("Total documents:", len(documents))
    print("Total chunks:", len(chunks))

    print("Embedding shape:", embeddings.shape)

    print("Embedding dimensions:", embeddings.shape[1])

    print("\nFirst embedding preview:")
    print(embeddings[0][:5])
