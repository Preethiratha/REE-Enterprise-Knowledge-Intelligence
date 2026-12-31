
import json
import faiss
import numpy as np

from sentence_transformers import SentenceTransformer


# Load embedding model
model = SentenceTransformer("all-MiniLM-L6-v2")

# Load FAISS index
index = faiss.read_index("company_index.faiss")

# Load metadata
with open("metadata.json", "r", encoding="utf-8") as file:
    chunks = json.load(file)


def search_documents(question):

    query_embedding = model.encode(
        [question],
        normalize_embeddings=True
    )

    query_embedding = np.asarray(
        query_embedding,
        dtype="float32"
    )

    scores, results = index.search(query_embedding, 5)

    print("\nQuestion:", question)
    print("\nRelevant documents:")

    for score, result in zip(scores[0], results[0]):

        if result >= 0:

            document = chunks[result]

            print("\n-----------------------------")
            print("Similarity:", round(float(score), 4))
            print("Source:", document["source"])
            print("Section:", document["section"])
            print("Content:", document["content"])


if __name__ == "__main__":

    search_documents(
        "When is employee salary credited?"
    )

    search_documents(
        "How can employees contact IT support?"
    )
