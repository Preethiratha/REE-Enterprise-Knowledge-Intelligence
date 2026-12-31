
import json
import os
import faiss
import numpy as np

from sentence_transformers import SentenceTransformer


# =========================================
# REE - VECTOR SEARCH
# =========================================

MODEL_NAME = "all-MiniLM-L6-v2"

INDEX_PATH = "company_index.faiss"
METADATA_PATH = "metadata.json"

TOP_K = 5
SIMILARITY_THRESHOLD = 0.30


# =========================================
# LOAD MODEL
# =========================================

print("\nLoading embedding model...")
model = SentenceTransformer(MODEL_NAME)
print("Embedding model loaded successfully!")


# =========================================
# LOAD FAISS INDEX AND METADATA
# =========================================

if not os.path.exists(INDEX_PATH):
    raise FileNotFoundError(f"FAISS index not found: {INDEX_PATH}")

if not os.path.exists(METADATA_PATH):
    raise FileNotFoundError(f"Metadata file not found: {METADATA_PATH}")

index = faiss.read_index(INDEX_PATH)

with open(METADATA_PATH, "r", encoding="utf-8") as file:
    chunks = json.load(file)

if index.ntotal != len(chunks):
    raise ValueError(
        f"Index and metadata mismatch: "
        f"{index.ntotal} vectors but {len(chunks)} chunks."
    )

print("FAISS index loaded:", index.ntotal)
print("Metadata chunks loaded:", len(chunks))


# =========================================
# SEARCH DOCUMENTS
# =========================================

def search_documents(question, top_k=TOP_K):

    if not question or not question.strip():
        return []

    if index.ntotal == 0:
        return []

    # Convert user question into a normalized embedding
    query_embedding = model.encode(
        [question.strip()],
        normalize_embeddings=True,
        convert_to_numpy=True
    )

    query_embedding = np.asarray(
        query_embedding,
        dtype="float32"
    )

    # Search the FAISS index
    search_count = min(top_k, index.ntotal)

    scores, results = index.search(
        query_embedding,
        search_count
    )

    retrieved_documents = []

    for score, result in zip(scores[0], results[0]):

        if result < 0:
            continue

        if score < SIMILARITY_THRESHOLD:
            continue

        document = chunks[result]

        retrieved_documents.append({
            "score": float(score),
            "chunk_id": document.get("chunk_id", ""),
            "source": document["source"],
            "section": document.get("section", "General"),
            "content": document["content"]
        })

    return retrieved_documents


# =========================================
# TEST VECTOR SEARCH
# =========================================

if __name__ == "__main__":

    question = "What is a materialized view in Snowflake?"

    results = search_documents(question)

    print("\nQuestion:", question)
    print("\nRelevant Documents:")

    for result in results:

        print("\nSimilarity:", round(result["score"], 4))
        print("Chunk ID:", result["chunk_id"])
        print("Source:", result["source"])
        print("Section:", result["section"])
        print("Content:", result["content"][:500])

    print("\nTotal relevant results:", len(results))
