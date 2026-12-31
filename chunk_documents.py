
import re
import hashlib

from read_documents import load_documents
from langchain_text_splitters import RecursiveCharacterTextSplitter


# =========================================
# REE - DOCUMENT CHUNKING
# =========================================

CHUNK_SIZE = 500
CHUNK_OVERLAP = 100


# =========================================
# DOCUMENT ID
# =========================================

def generate_document_id(filename):

    return hashlib.sha256(
        filename.encode("utf-8")
    ).hexdigest()[:16]


# =========================================
# HEADING DETECTION
# =========================================

HEADING_PATTERNS = [

    # Numbered headings: 1. Introduction, 2.1 Scope
    r"^\s*\d+(?:\.\d+)*[.)]?\s+[A-Z].{1,100}$",

    # Letter headings: A. Overview
    r"^\s*[A-Z][.)]\s+[A-Z].{1,100}$",

    # All-uppercase headings
    r"^\s*[A-Z][A-Z0-9 /&(),_-]{3,70}$"
]


def is_heading(line):

    line = line.strip()

    if not line or len(line) > 100:
        return False

    # Ignore bullet points
    if line.startswith(("•", "", "-", "*", "▪", "◦")):
        return False

    # Ignore metadata
    metadata_words = [
        "VERSION NO",
        "EFFECTIVE DATE",
        "PREPARED BY",
        "REVIEWED BY",
        "APPROVED BY",
        "REVIEW FREQUENCY"
    ]

    if any(word in line.upper() for word in metadata_words):
        return False

    # Ignore date-only lines
    if re.fullmatch(r"[\d\s./-]+", line):
        return False

    if re.search(r"\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b", line):
        return False

    # Ignore SQL statements and code
    code_starters = (
        "SELECT ", "INSERT ", "UPDATE ", "DELETE ",
        "CREATE ", "ALTER ", "DROP ", "FROM ",
        "WHERE ", "VALUES ", "SHOW ", "USE ",
        "GRANT ", "REVOKE ", "WITH ", "JOIN ",
        "ON ", "GROUP BY ", "ORDER BY "
    )

    if line.upper().startswith(code_starters):
        return False

    # Ignore ordinary sentences and introductory phrases
    if line.endswith((":", ".", "?", "!", ";", "=", ",")):
        return False

    # Numbered and letter headings
    for pattern in HEADING_PATTERNS:

        if re.match(pattern, line):
            return True

    # Short title-like headings
    words = line.split()

    if not (2 <= len(words) <= 8):
        return False

    if any(word.isdigit() for word in words):
        return False

    if re.search(r"[=<>();{}]", line):
        return False

    uppercase_words = sum(
        word[0].isupper()
        for word in words
        if word
    )

    return uppercase_words >= max(2, len(words) // 2)


# =========================================
# EXTRACT DOCUMENT SECTIONS
# =========================================

def extract_document_sections(text):

    if not text or not text.strip():
        return []

    lines = text.splitlines()

    sections = []

    current_section = "General"
    current_content = []
    current_page = None

    def save_section():

        content = "\n".join(current_content).strip()

        if content:

            sections.append({
                "section": current_section,
                "page_number": current_page,
                "content": content
            })

    for line in lines:

        cleaned_line = line.strip()

        page_match = re.fullmatch(r"={2,}\s*PAGE\s+(\d+)\s*={2,}", cleaned_line, re.IGNORECASE)
        if page_match:
            save_section()
            current_page = int(page_match.group(1))
            current_section = "General"
            current_content = []
            continue

        if is_heading(cleaned_line):

            save_section()

            current_section = cleaned_line

            current_content = [cleaned_line]

        else:

            current_content.append(line)

    save_section()

    return sections


# =========================================
# CREATE CONTEXT-AWARE CHUNKS
# =========================================

def create_chunks(documents):

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=[
            "\n\n",
            "\n",
            ". ",
            " ",
            ""
        ]
    )

    all_chunks = []

    for document in documents:

        filename = document["filename"]

        document_id = generate_document_id(filename)

        sections = extract_document_sections(
            document["content"]
        )

        chunk_number = 0

        for section_data in sections:

            section_name = section_data["section"]

            text_chunks = splitter.split_text(
                section_data["content"]
            )

            for chunk_text in text_chunks:

                if not chunk_text.strip():
                    continue

                chunk_number += 1

                embedding_text = (
                    f"Document: {filename}\n"
                    f"Page: {section_data.get('page_number') or 'unknown'}\n"
                    f"Section: {section_name}\n"
                    f"Content: {chunk_text}"
                )

                all_chunks.append({

                    "document_id": document_id,
                    "source": filename,
                    "section": section_name,
                    "page_number": section_data.get("page_number"),

                    "chunk_id": (
                        f"{document_id}_{chunk_number:04d}"
                    ),

                    "content": chunk_text,
                    "embedding_text": embedding_text

                })

    return all_chunks


# =========================================
# TEST CHUNKING
# =========================================

if __name__ == "__main__":

    documents = load_documents()

    chunks = create_chunks(documents)

    print("\n===================================")
    print("REE DOCUMENT CHUNKING RESULTS")
    print("===================================")

    print("Total documents:", len(documents))
    print("Total chunks:", len(chunks))

    print("\nFirst 15 chunks:")

    for chunk in chunks[:15]:

        print("\n-----------------------------")

        print("Source:", chunk["source"])
        print("Section:", chunk["section"])
        print("Chunk ID:", chunk["chunk_id"])
        print("Content:", chunk["content"][:300])

    print("\n===================================")
    print("CHUNKING COMPLETED")
    print("===================================")
