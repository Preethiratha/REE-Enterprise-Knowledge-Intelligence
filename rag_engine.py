
import hashlib
import json
import os
import re
import threading
import time
from collections import OrderedDict

import faiss
import numpy as np
import requests

from backend.core.config import settings
from backend.core.logger import get_logger
from backend.services.model_registry import get_embedding_model


# =========================================
# REE - ENTERPRISE KNOWLEDGE INTELLIGENCE
# =========================================

MODEL_NAME = settings.EMBEDDING_MODEL

OLLAMA_URL = f"{settings.OLLAMA_BASE_URL.rstrip('/')}/api/generate"
OLLAMA_MODEL = settings.OLLAMA_MODEL

INDEX_PATH = settings.INDEX_PATH
METADATA_PATH = settings.METADATA_PATH

TOP_K = settings.RAG_TOP_K
MAX_CONTEXT_CHUNKS = settings.RAG_MAX_CONTEXT_CHUNKS
MAX_CHUNKS_PER_DOCUMENT = settings.RAG_MAX_CHUNKS_PER_DOCUMENT
MAX_CONTEXT_CHARS = settings.RAG_MAX_CONTEXT_CHARS

SIMILARITY_THRESHOLD = settings.RAG_SIMILARITY_THRESHOLD
OLLAMA_TIMEOUT = settings.OLLAMA_TIMEOUT_SECONDS
OLLAMA_KEEP_ALIVE = settings.OLLAMA_KEEP_ALIVE
OLLAMA_NUM_PREDICT = settings.OLLAMA_NUM_PREDICT

logger = get_logger("REE.RAG")
_knowledge_lock = threading.RLock()
_answer_cache_lock = threading.RLock()
_answer_cache = OrderedDict()
_ANSWER_CACHE_LIMIT = 64
_ANSWER_CACHE_VERSION = "rag-answer-v3"

MISSING_ANSWER = (
    "I couldn't find this information "
    "in the company documents."
)
INCOMPLETE_ANSWER = (
    "I found relevant passages, but couldn't verify an answer for every part "
    "of the question. Please split it into smaller questions."
)
GENERATION_FALLBACK_NOTE = (
    "The answer generator was unavailable or returned an answer that could not "
    "be validated. The response below is quoted from retrieved document evidence."
)


# =========================================
# LOAD KNOWLEDGE BASE
# =========================================

model = get_embedding_model(MODEL_NAME)


def _load_knowledge_base():
    index_started = time.perf_counter()
    if not os.path.exists(INDEX_PATH):
        raise FileNotFoundError(f"Missing index: {INDEX_PATH}")
    if not os.path.exists(METADATA_PATH):
        raise FileNotFoundError(f"Missing metadata: {METADATA_PATH}")

    loaded_index = faiss.read_index(INDEX_PATH)
    index_load_seconds = time.perf_counter() - index_started

    metadata_started = time.perf_counter()
    with open(METADATA_PATH, "r", encoding="utf-8") as file:
        loaded_chunks = json.load(file)
    metadata_load_seconds = time.perf_counter() - metadata_started

    if not isinstance(loaded_chunks, list) or loaded_index.ntotal != len(loaded_chunks):
        raise ValueError(
            "Index and metadata mismatch: "
            f"{loaded_index.ntotal} vectors, "
            f"{len(loaded_chunks) if isinstance(loaded_chunks, list) else 'invalid'} chunks."
        )

    expected_dimension = model.get_embedding_dimension()
    if loaded_index.d != expected_dimension:
        raise ValueError(
            "FAISS and embedding model dimensions differ: "
            f"index={loaded_index.d}, model={expected_dimension}."
        )

    logger.info(
        "Knowledge base loaded: vectors=%s dimension=%s chunks=%s "
        "faiss_load_seconds=%.4f metadata_load_seconds=%.4f",
        loaded_index.ntotal,
        loaded_index.d,
        len(loaded_chunks),
        index_load_seconds,
        metadata_load_seconds,
    )
    return loaded_index, loaded_chunks


index, chunks = _load_knowledge_base()


def reload_knowledge_base():
    """Load a newly committed index without reloading the embedding model."""
    global index, chunks
    loaded_index, loaded_chunks = _load_knowledge_base()
    with _knowledge_lock:
        index = loaded_index
        chunks = loaded_chunks
    return get_knowledge_status()


def get_knowledge_status():
    with _knowledge_lock:
        loaded_index = index
        loaded_chunks = chunks
    return {
        "ready": loaded_index is not None and loaded_index.ntotal == len(loaded_chunks),
        "vectors": int(loaded_index.ntotal),
        "chunks": len(loaded_chunks),
        "dimension": int(loaded_index.d),
        "aligned": loaded_index.ntotal == len(loaded_chunks),
    }


def get_embedding_status():
    """Report the shared in-process embedding model and its vector width."""
    dimension = model.get_embedding_dimension()
    return {
        "ready": bool(dimension),
        "loaded": bool(dimension),
        "name": MODEL_NAME,
        "dimension": int(dimension),
        "detail": "Embedding model is loaded in this API process."
        if dimension
        else "Embedding model is unavailable.",
    }


# =========================================
# NORMALIZE TEXT
# =========================================

def normalize_text(text):
    text = str(text)
    text = re.sub(r"\s+", " ", text)
    return text.strip().lower()


def _page_from_content(content):
    match = re.search(r"(?im)^\s*(?:={2,}\s*)?page\s+(\d+)\s*(?:={2,})?\s*$", str(content or ""))
    return int(match.group(1)) if match else None


# =========================================
# OLLAMA JSON REQUEST
# =========================================

def _response_schema_error(result, schema):
    if schema is None:
        return None
    if not isinstance(result, dict):
        return "top-level response must be an object"
    if schema == "answer":
        if not isinstance(result.get("answer"), str):
            return "answer must be a string"
        if not isinstance(result.get("evidence"), list):
            return "evidence must be an array"
        if any(
            not isinstance(item, dict)
            or not isinstance(item.get("source"), str)
            or not isinstance(item.get("quote"), str)
            for item in result["evidence"]
        ):
            return "each evidence item must contain string source and quote fields"
    elif schema == "summary":
        if not isinstance(result.get("summary"), str) or not result["summary"].strip():
            return "summary must be a non-empty string"
        if not isinstance(result.get("pages"), list) or any(
            isinstance(page, bool) or not isinstance(page, int) for page in result["pages"]
        ):
            return "pages must be an array of integer page numbers"
    return None


def call_ollama(prompt, num_predict=None, response_schema=None):
    """Generate and validate JSON, retrying malformed or truncated output once."""
    current_budget = int(num_predict or OLLAMA_NUM_PREDICT)
    retry_count = settings.RAG_OUTPUT_RETRIES
    last_error = "invalid JSON"

    for attempt in range(retry_count + 1):
        started = time.perf_counter()
        response = requests.post(
            OLLAMA_URL,
            json={
                "model": OLLAMA_MODEL,
                "prompt": prompt,
                "stream": False,
                "format": "json",
                "keep_alive": OLLAMA_KEEP_ALIVE,
                "options": {
                    "temperature": 0,
                    "num_predict": current_budget,
                },
            },
            timeout=OLLAMA_TIMEOUT,
        )
        response.raise_for_status()
        try:
            payload = response.json()
        except ValueError as error:
            last_error = "invalid Ollama response envelope"
            if attempt < retry_count:
                current_budget = min(max(current_budget * 2, 512), 4096)
                prompt += "\n\nReturn one complete valid JSON object only; do not stop before closing it."
                logger.warning("Retrying Ollama after invalid response envelope; response content omitted.")
                continue
            raise ValueError(f"Ollama did not return a valid structured response ({last_error}).") from error
        raw_answer = payload.get("response", "")
        raw_answer = raw_answer.strip() if isinstance(raw_answer, str) else ""
        response_tokens = payload.get("eval_count")
        at_token_limit = isinstance(response_tokens, int) and response_tokens >= current_budget

        def duration_seconds(key):
            value = payload.get(key)
            return round(value / 1_000_000_000, 3) if isinstance(value, (int, float)) else None

        logger.info(
            "Ollama generation model=%s attempt=%s elapsed_seconds=%.3f "
            "load_seconds=%s prompt_eval_seconds=%s eval_seconds=%s "
            "prompt_tokens=%s response_tokens=%s token_limit_reached=%s done_reason=%s",
            OLLAMA_MODEL,
            attempt + 1,
            time.perf_counter() - started,
            duration_seconds("load_duration"),
            duration_seconds("prompt_eval_duration"),
            duration_seconds("eval_duration"),
            payload.get("prompt_eval_count"),
            response_tokens,
            at_token_limit,
            payload.get("done_reason"),
        )

        result = None
        if raw_answer:
            try:
                result = json.loads(raw_answer)
            except json.JSONDecodeError as error:
                last_error = f"invalid JSON at character {error.pos}"
        else:
            last_error = "empty response"

        schema_error = _response_schema_error(result, response_schema) if result is not None else None
        if result is not None and isinstance(result, dict) and schema_error is None:
            return result
        if result is not None and schema_error:
            last_error = f"response schema invalid: {schema_error}"
        elif result is not None and not isinstance(result, dict):
            last_error = "top-level response was not an object"

        if attempt < retry_count:
            current_budget = min(max(current_budget * 2, 512), 4096)
            schema_instruction = (
                " Return a compact JSON object with keys answer (string) and evidence (array)."
                if response_schema == "answer"
                else " Return a compact JSON object with keys summary (string) and pages (array)."
                if response_schema == "summary"
                else " Return one complete valid JSON object only; do not stop before closing it."
            )
            prompt += "\n\nThe previous response did not satisfy the required complete JSON format.\n" + schema_instruction
            logger.warning("Retrying Ollama after invalid structured output; response content omitted.")

    raise ValueError(f"Ollama did not return a valid structured response ({last_error}).")


# =========================================
# DOCUMENT RETRIEVAL
# =========================================

def _split_requirement_list(text):
    return [
        item.strip(" \t\r\n,.;:?!")
        for item in re.split(r",\s*(?:and\s+)?|\s+(?:and|or)\s+", text)
        if item.strip(" \t\r\n,.;:?!")
    ]


def build_retrieval_queries(question, max_queries=16):
    """Expand a compound question into a small batch of focused searches."""
    original = " ".join(str(question or "").split())
    if not original:
        return []

    queries = []
    seen = set()

    def add(value):
        clean = " ".join(value.split()).strip()
        key = clean.casefold().strip(".,;?!")
        if clean and key not in seen and len(queries) < max_queries:
            seen.add(key)
            queries.append(clean)

    add(original)

    # Separate explicitly asked questions and clauses, while preserving the
    # complete original query as the highest-level retrieval signal.
    clauses = [item.strip() for item in re.split(r"[?;\n]+", original) if item.strip()]
    for clause in clauses:
        add(clause)

    # Users often join independent asks with "and" but omit punctuation.
    # Keep the full query first, then retrieve each question clause too.
    for clause in clauses:
        coordinated = re.split(
            r"\s+and\s+(?=(?:what|which|who|when|where|why|how|does|do|is|are|can|could|will|would|should|whether)\b)",
            clause,
            flags=re.IGNORECASE,
        )
        if len(coordinated) > 1:
            for part in coordinated:
                add(part.strip(" ,."))

    for clause in clauses:
        including = re.search(r"\b(including|covering|addressing)\b\s+(.+)$", clause, re.I)
        if including:
            topic = clause[:including.start()].strip(" ,;:")
            aspects = _split_requirement_list(including.group(2))
            comparison = re.match(r"^\s*(?:compare|contrast)\s+(.+)$", topic, re.I)
            entities = _split_requirement_list(comparison.group(1)) if comparison else []
            if 2 <= len(entities) <= 5 and 2 <= len(aspects) <= 6:
                for entity in entities:
                    for aspect in aspects:
                        add(f"{entity}: {aspect}")
            elif len(aspects) > 1:
                for aspect in aspects:
                    add(f"{topic}: {aspect}")
            continue

        # A comma followed by a coordinated list commonly signals distinct
        # requirements (for example, eligibility, duration, and conditions).
        if "," in clause:
            topic, remainder = clause.split(",", 1)
            aspects = _split_requirement_list(remainder)
            if len(aspects) > 1:
                add(topic)
                for aspect in aspects:
                    add(f"{topic}: {aspect}")

    return queries


def retrieve_documents(
    question,
    top_k=TOP_K,
    index_override=None,
    chunks_override=None,
    retrieval_queries=None,
):

    if not question or not question.strip():
        return []

    if index_override is None and chunks_override is None:
        with _knowledge_lock:
            current_index = index
            current_chunks = chunks
    elif index_override is not None and chunks_override is not None:
        current_index = index_override
        current_chunks = chunks_override
    else:
        raise ValueError("A private index and its metadata must be provided together.")

    if current_index.ntotal == 0:
        return []

    queries = retrieval_queries or build_retrieval_queries(question)
    if not queries:
        return []

    embedding_started = time.perf_counter()
    query_embedding = model.encode(
        queries,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    embedding_seconds = time.perf_counter() - embedding_started

    query_embedding = np.asarray(
        query_embedding,
        dtype="float32"
    )

    search_count = min(top_k, current_index.ntotal)

    search_started = time.perf_counter()
    scores, results = current_index.search(
        query_embedding,
        search_count
    )
    search_seconds = time.perf_counter() - search_started

    merged = {}
    per_query = []
    for query_number, (query_scores, query_results) in enumerate(zip(scores, results)):
        query_keys = []
        for rank, (score, result) in enumerate(zip(query_scores, query_results)):
            if result < 0 or score < SIMILARITY_THRESHOLD:
                continue
            document = current_chunks[result]
            key = document.get("chunk_id") or (
                document.get("source", ""),
                document.get("page_number"),
                document.get("content", ""),
            )
            candidate = merged.get(key)
            if candidate is None:
                candidate = {
                    "score": float(score),
                    "chunk_id": document.get("chunk_id", ""),
                    "document_id": document.get("document_id", ""),
                    "source": document["source"],
                    "section": document.get("section", "General"),
                    "page_number": document.get("page_number") or _page_from_content(document.get("content", "")),
                    "content": document["content"],
                    "matched_queries": [],
                    "query_scores": {},
                }
                merged[key] = candidate
            else:
                candidate["score"] = max(candidate["score"], float(score))
            candidate["matched_queries"].append(query_number)
            candidate["query_scores"][str(query_number)] = float(score)
            query_keys.append(key)
        per_query.append(query_keys)

    # Round-robin query results so a broad query cannot crowd out evidence
    # found specifically for a secondary requirement.
    ordered_keys = []
    seen_keys = set()
    for rank in range(search_count):
        for query_keys in per_query:
            if rank < len(query_keys) and query_keys[rank] not in seen_keys:
                seen_keys.add(query_keys[rank])
                ordered_keys.append(query_keys[rank])
    retrieved = [merged[key] for key in ordered_keys]
    logger.info(
        "RAG retrieval queries=%s embedding_seconds=%.4f faiss_search_seconds=%.4f "
        "candidates=%s index_vectors=%s",
        len(queries),
        embedding_seconds,
        search_seconds,
        len(retrieved),
        current_index.ntotal,
    )

    return retrieved


# =========================================
# SELECT RELEVANT DOCUMENT CONTEXT
# =========================================

def select_context(documents, max_chunks=None, max_context_chars=None, max_chunks_per_document=None):

    selected = []
    document_counts = {}
    seen_chunks = set()
    context_chars = 0

    for document in documents:

        source = document["source"]
        key = (source, document["content"])

        if key in seen_chunks:
            continue

        seen_chunks.add(key)

        current_count = document_counts.get(source, 0)

        if current_count >= (max_chunks_per_document or MAX_CHUNKS_PER_DOCUMENT):
            continue

        chunk_cost = len(document["content"])
        context_limit = max_context_chars or MAX_CONTEXT_CHARS
        if selected and context_chars + chunk_cost > context_limit:
            continue

        selected.append(document)
        document_counts[source] = current_count + 1
        context_chars += chunk_cost

        if len(selected) >= (max_chunks or MAX_CONTEXT_CHUNKS):
            break

    return selected


# =========================================
# DIRECT IMAGE OCR RETRIEVAL
# =========================================

def retrieve_image_text(question, documents):

    question_lower = question.lower()

    image_extensions = (
        ".png", ".jpg", ".jpeg",
        ".bmp", ".tif", ".tiff"
    )

    exact_text_questions = (
        "what text is written",
        "what is written in",
        "read the text",
        "extract the text",
        "what does the image say",
        "text in the image"
    )

    if not any(
        phrase in question_lower
        for phrase in exact_text_questions
    ):
        return None

    image_documents = [
        document
        for document in documents
        if document["source"].lower().endswith(image_extensions)
    ]

    if not image_documents:
        return None

    answer = "\n\n".join(
        document["content"]
        for document in image_documents
    )

    sources = sorted({
        document["source"]
        for document in image_documents
    })

    return answer, sources


# =========================================
# PREPARE CONTEXT
# =========================================

def prepare_context(documents):

    context_parts = []

    for number, document in enumerate(documents, start=1):
        content = re.sub(
            r"(?im)^\s*(?:OCR\s+image\s+region\s+\d+\s*\(page\s+\d+\)|"
            r"Full-page\s+OCR\s*\(page\s+\d+\)|={2,}\s*PAGE\s+\d+\s*={2,})\s*$\n?",
            "",
            str(document.get("content", "")),
        ).strip()

        context_parts.append(
            f"""
CHUNK {number}

Source: {document['source']}
Page: {document.get('page_number') or 'unknown'}
Section: {document['section']}

Content:
{content}
"""
        )

    return "\n".join(context_parts)


def clean_generated_answer(answer):
    """Remove repeated paragraphs and OCR/context labels echoed by the model."""
    kept = []
    seen = set()
    for paragraph in re.split(r"\n\s*\n+", str(answer or "").strip()):
        lines = []
        for line in paragraph.splitlines():
            if re.match(
                r"(?i)^\s*(?:OCR\s+image\s+region\b|Full-page\s+OCR\b|"
                r"CHUNK\s+\d+\s*$|(?:Source|Sources|Section|Content)\s*:)",
                line,
            ):
                continue
            lines.append(line.rstrip())
        cleaned = "\n".join(lines).strip()
        key = normalize_text(cleaned)
        if cleaned and key and key not in seen:
            seen.add(key)
            kept.append(cleaned)
    return "\n\n".join(kept)


# =========================================
# VERIFY EXACT DOCUMENT QUOTES
# =========================================

def verify_evidence(evidence, documents):

    if not isinstance(evidence, list):
        return []

    verified_evidence = []
    seen = set()

    for item in evidence:

        if not isinstance(item, dict):
            continue

        source = item.get("source", "")
        quote = item.get("quote", "")

        if not isinstance(source, str):
            continue

        if not isinstance(quote, str):
            continue

        if not source.strip() or not quote.strip():
            continue

        normalized_quote = normalize_text(quote)

        if len(normalized_quote) < 12:
            continue

        for document in documents:

            if document["source"] != source:
                continue

            normalized_content = normalize_text(
                document["content"]
            )

            if normalized_quote not in normalized_content:
                continue

            key = (source, normalized_quote)

            if key not in seen:

                verified_evidence.append({
                    "source": source,
                    "quote": quote.strip(),
                    "page_number": document.get("page_number") or _page_from_content(document.get("content", "")),
                })

                seen.add(key)

            break

    return verified_evidence


def extract_direct_numeric_fact(question, documents):
    """Return an exact, cited numeric source line for an unambiguous count query."""
    if len(build_retrieval_queries(question)) != 1 or re.search(
        r"\b(?:compare|versus|except|unless|however|condition|approval|subject to|and|or|also|if|provided|eligible|only when|only if)\b",
        question,
        re.IGNORECASE,
    ) or not re.search(
        r"\bhow many\b|\bnumber of\b|\bmaximum\b|\bminimum\b", question, re.I
    ):
        return None

    subject_match = re.search(
        r"\b(?:of|for|about)\s+(.+?)\s+(?:are|is|do|does|can|may|will|entitled|allowed)\b",
        question,
        re.I,
    )
    if not subject_match:
        return None
    subject = normalize_text(subject_match.group(1)).strip(" .?!")
    if len(subject.split()) < 2:
        return None

    stopwords = {
        "about", "after", "also", "annually", "annual", "are", "can", "days",
        "does", "do", "employee", "employees", "entitled", "for", "from", "how",
        "many", "maximum", "minimum", "number", "of", "per", "the", "their", "to",
        "what", "when", "which", "will", "year", "yearly",
    }
    query_terms = {
        word for word in re.findall(r"[a-z0-9]+", normalize_text(question))
        if len(word) > 2 and word not in stopwords
    }
    temporal_requested = bool(re.search(r"\b(?:annually|annual|per year|yearly)\b", question, re.I))
    temporal_terms = ("annual", "annually", "per year", "yearly", "each year")
    candidates = []

    for document in documents:
        content = str(document.get("content", ""))
        # Keep the complete paragraph so punctuation, numerical units, and
        # immediately following qualifications are not cut off.
        for segment in re.split(r"\n\s*\n+", content):
            quote = segment.strip(" \t\r\n-•")
            normalized = normalize_text(quote)
            if len(quote) < 20 or subject not in normalized:
                continue
            numeric_values = re.findall(r"(?<!\w)\d+(?:[.,]\d+)*(?:\s?%)?(?!\w)", quote)
            if not numeric_values:
                continue
            if re.search(r"\b(?:day|days|week|weeks|month|months|hour|hours|employee|employees|percent)\b|%", question, re.I) and not re.search(
                r"\b(?:day|days|week|weeks|month|months|hour|hours|employee|employees|percent)\b|%",
                quote,
                re.I,
            ):
                continue
            matched_terms = sum(term in normalized for term in query_terms)
            temporal_match = any(term in normalized for term in temporal_terms)
            if temporal_requested and not temporal_match:
                continue
            candidates.append((
                (matched_terms, int(temporal_match), len(subject.split())),
                document,
                quote,
                tuple(numeric_values),
            ))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    best_score = candidates[0][0]
    best = [item for item in candidates if item[0] == best_score]
    if len({item[3] for item in best}) > 1:
        return None

    _, document, quote, _ = best[0]
    page = document.get("page_number") or _page_from_content(document.get("content", ""))
    citation = f"Source: {document['source']}"
    if isinstance(page, int):
        citation += f", page {page}"
    logger.info("RAG used exact numeric source evidence source=%s page=%s", document["source"], page)
    return f"{quote}\n\n{citation}.", [document["source"]]


def extract_compound_evidence(question, retrieval_queries, documents, return_documents=False):
    """Select authorized passages covering each decomposed requirement."""
    requirements = retrieval_queries[1:]
    if not requirements:
        return None

    blocks = []
    sources = set()
    selected_documents = []
    for query_index, requirement in enumerate(requirements, start=1):
        subject_terms = []
        if ":" in requirement:
            subject = requirement.split(":", 1)[0]
            subject_stopwords = {
                "about", "all", "and", "applicable", "are", "approval", "approved",
                "compare", "conditions", "contrast", "duration", "eligibility",
                "entitlement", "explain", "for", "including", "of", "the",
            }
            subject_terms = [
                term for term in re.findall(r"[a-z0-9]+", normalize_text(subject))
                if term not in subject_stopwords
            ]
        candidates = [
            item for item in documents
            if query_index in item.get("matched_queries", [])
            and all(
                term in normalize_text(item.get("content", ""))
                for term in subject_terms
            )
        ]
        if not candidates:
            return None

        candidates.sort(
            key=lambda item: item.get("query_scores", {}).get(
                str(query_index), item.get("score", 0.0)
            ),
            reverse=True,
        )
        detail_request = bool(re.search(r"\b(?:all|every|conditions|requirements|exceptions)\b", requirement, re.I))
        limit = 3 if detail_request else 1
        selected = []
        seen = set()
        for item in candidates:
            content = str(item.get("content", "")).strip()
            key = (item.get("source", ""), item.get("page_number"), content)
            if not content or key in seen:
                continue
            seen.add(key)
            selected.append(item)
            if len(selected) >= limit:
                break

        if not selected:
            return None

        selected_documents.extend(selected)

        passages = []
        for item in selected:
            source = item.get("source", "")
            page = item.get("page_number") or _page_from_content(item.get("content", ""))
            citation = f"Source: {source}"
            if isinstance(page, int):
                citation += f", page {page}"
            passages.append(f"{str(item['content']).strip()}\n{citation}.")
            if source:
                sources.add(source)
        blocks.append(f"{requirement}:\n" + "\n\n".join(passages))

    if return_documents:
        unique_documents = []
        seen_documents = set()
        for item in selected_documents:
            key = (item.get("source", ""), item.get("page_number"), item.get("chunk_id"), item.get("content", ""))
            if key not in seen_documents:
                seen_documents.add(key)
                unique_documents.append(item)
        return unique_documents

    logger.info(
        "RAG selected compound evidence requirements=%s sources=%s",
        len(requirements),
        len(sources),
    )
    return "\n\n".join(blocks), sorted(sources)


# =========================================
# QUESTION TYPE DETECTION
# =========================================

def identify_question_type(question):

    question = question.lower()

    if any(word in question for word in (
        "how do i create",
        "how to create",
        "create a",
        "write a query",
        "sql query",
        "syntax",
        "command",
        "implementation",
        "procedure",
        "steps to"
    )):
        return "PROCEDURE_OR_CODE"

    if any(word in question for word in (
        "what is",
        "define",
        "meaning of",
        "explain"
    )):
        return "DEFINITION_OR_EXPLANATION"

    return "GENERAL"


# =========================================
# CHECK WHETHER A DEFINITION EXISTS
# =========================================

def is_concept_definition_question(question):

    question_lower = question.lower().strip()

    if re.search(r"\b(?:table|row|column|cell|value|index)\b", question_lower):
        return False

    if any(word in question_lower for word in (
        "policy",
        "leave",
        "procedure",
        "process",
        "steps",
        "how to"
    )):
        return False

    return (
        question_lower.startswith("what is ")
        or question_lower.startswith("define ")
        or question_lower.startswith("meaning of ")
    )


def has_definition_evidence(question, documents):

    question_lower = question.lower()

    concept_terms = []

    if "materialized view" in question_lower:
        concept_terms.append("materialized view")

    elif "snowflake" in question_lower:
        concept_terms.append("snowflake")

    else:
        match = re.search(
            r"what is (?:an? )?(.+?)(?:\?|$)",
            question_lower
        )

        if match:
            concept_terms.append(match.group(1).strip())

    if not concept_terms:
        return False

    definition_patterns = (
        r"\bis\b",
        r"\bare\b",
        r"\brefers to\b",
        r"\bmeans\b",
        r"\bdefined as\b",
        r"\bknown as\b"
    )

    for document in documents:

        content = document["content"]

        # SQL commands alone cannot establish a definition.
        if re.search(
            r"\bCREATE\s+(?:OR\s+REPLACE\s+)?"
            r"(?:MATERIALIZED\s+VIEW|TABLE|DATABASE)\b",
            content,
            re.IGNORECASE
        ):
            continue

        sentences = re.split(
            r"(?<=[.!?])\s+|\n+",
            content
        )

        for sentence in sentences:

            sentence_lower = sentence.lower()

            has_concept = any(
                term in sentence_lower
                for term in concept_terms
            )

            has_definition_word = any(
                re.search(pattern, sentence_lower)
                for pattern in definition_patterns
            )

            if has_concept and has_definition_word:
                return True

    return False


# =========================================
# EXACT SQL EXTRACTION
# =========================================

def extract_sql_from_documents(question, document_chunks=None):

    question_lower = question.lower()

    # Identify the SQL object requested.
    if "materialized view" in question_lower:
        sql_pattern = (
            r"CREATE\s+(?:OR\s+REPLACE\s+)?"
            r"MATERIALIZED\s+VIEW\b[\s\S]*?;"
        )

    elif "view" in question_lower:
        sql_pattern = (
            r"CREATE\s+(?:OR\s+REPLACE\s+)?"
            r"VIEW\b[\s\S]*?;"
        )

    elif "table" in question_lower:
        sql_pattern = (
            r"CREATE\s+(?:OR\s+REPLACE\s+)?"
            r"TABLE\b[\s\S]*?;"
        )

    elif "index" in question_lower:
        sql_pattern = (
            r"CREATE\s+(?:UNIQUE\s+)?"
            r"(?:(?:NON[- ]?CLUSTERED|CLUSTERED)\s+)?"
            r"INDEX\b[\s\S]*?;"
        )

    else:
        return None

    matches = []

    # The caller supplies the authenticated workspace's complete chunk list.
    # The shared index is the fallback only for the administrator/shared path.
    scoped_chunks = chunks if document_chunks is None else document_chunks
    grouped_chunks = {}
    for document in scoped_chunks:
        page_number = document.get("page_number") or _page_from_content(document.get("content", ""))
        key = (document.get("source", ""), page_number)
        grouped_chunks.setdefault(key, []).append(document.get("content", ""))

    search_documents = [
        {"source": source, "page_number": page_number, "content": "\n".join(parts)}
        for (source, page_number), parts in grouped_chunks.items()
    ]
    for document in search_documents:

        content = document.get("content", "")

        found = re.findall(sql_pattern, content, re.IGNORECASE)
        if not found:
            # Some screenshots omit a terminal semicolon. Preserve the OCR
            # statement to the next blank line without inventing punctuation.
            no_semicolon_pattern = sql_pattern.rsplit(r";", 1)[0] + r"(?=\n\s*\n|$)"
            found = re.findall(no_semicolon_pattern, content, re.IGNORECASE)

        for statement in found:

            statement = statement.strip()

            key = (
                document["source"],
                normalize_text(statement)
            )

            if not any(
                (item["source"], normalize_text(item["sql"])) == key
                for item in matches
            ):
                matches.append({
                    "source": document["source"],
                    "sql": statement,
                    "page_number": document.get("page_number") or _page_from_content(content),
                })

    if not matches:
        return None

    # When the question explicitly asks for both index families, return each
    # exact source statement instead of silently dropping one of the examples.
    asks_for_both_index_types = (
        "index" in question_lower
        and "clustered" in question_lower
        and "non-clustered" in question_lower.replace("nonclustered", "non-clustered")
    )
    matches.sort(
        key=lambda item: (
            "CREATE OR REPLACE" not in item["sql"].upper(),
            -len(item["sql"])
        )
    )
    selected_matches = matches if asks_for_both_index_types else matches[:1]
    rendered = []
    sources = set()
    for selected in selected_matches:
        citation = f"Source: {selected['source']}"
        if selected.get("page_number"):
            citation += f", page {selected['page_number']}"
        rendered.append(f"{selected['sql']}\n\n{citation}")
        sources.add(selected["source"])
    return "\n\n".join(rendered), sorted(sources)


def _is_summary_question(question):
    return bool(re.search(r"\b(?:summari[sz](?:e|ation)|overview of the document)\b", question, re.IGNORECASE))


def _summary_scope(question, authorized_chunks, retrieved_documents):
    """Resolve a named document exactly, otherwise use the top authorized hit."""
    sources = sorted({item.get("source", "") for item in authorized_chunks if item.get("source")})
    lowered = question.casefold()
    named = [source for source in sources if source.casefold() in lowered]
    if named:
        return named
    if re.search(
        r"\b(?:all|every)\b(?:\s+uploaded)?\s+(?:documents|files)\b",
        lowered,
    ):
        return sources
    for item in retrieved_documents:
        source = item.get("source")
        if source in sources:
            return [source]
    return []


def _page_batches(source_chunks):
    grouped = {}
    for ordinal, item in enumerate(source_chunks):
        page = item.get("page_number") or _page_from_content(item.get("content", ""))
        grouped.setdefault(page, []).append(item)
    budget = max(1500, settings.RAG_MAX_CONTEXT_CHARS)
    batch, batch_chars = [], 0
    for page, page_chunks in grouped.items():
        page_text = "\n".join(item.get("content", "") for item in page_chunks)
        page_record = (page, page_text)
        if batch and batch_chars + len(page_text) > budget:
            yield batch
            batch, batch_chars = [], 0
        if len(page_text) <= budget:
            batch.append(page_record)
            batch_chars += len(page_text)
        else:
            # Keep every page fragment in order while bounding each model call.
            for start in range(0, len(page_text), budget):
                fragment = page_text[start:start + budget]
                if batch and batch_chars + len(fragment) > budget:
                    yield batch
                    batch, batch_chars = [], 0
                batch.append((page, fragment))
                batch_chars += len(fragment)
                if batch_chars >= budget:
                    yield batch
                    batch, batch_chars = [], 0
    if batch:
        yield batch


def _format_page_list(pages):
    ordered = sorted({page for page in pages if isinstance(page, int)})
    if not ordered:
        return "page number unavailable"
    ranges = []
    start = previous = ordered[0]
    for value in ordered[1:]:
        if value == previous + 1:
            previous = value
            continue
        ranges.append(str(start) if start == previous else f"{start}-{previous}")
        start = previous = value
    ranges.append(str(start) if start == previous else f"{start}-{previous}")
    return "pages " + ", ".join(ranges)


def summarize_documents(question, authorized_chunks, retrieved_documents):
    sources = _summary_scope(question, authorized_chunks, retrieved_documents)
    if not sources:
        return MISSING_ANSWER, []

    summaries, pages_by_source = [], {}
    for source in sources:
        source_chunks = [item for item in authorized_chunks if item.get("source") == source]
        if not source_chunks:
            continue
        pages_by_source[source] = sorted({
            item.get("page_number") or _page_from_content(item.get("content", ""))
            for item in source_chunks
            if item.get("page_number") or _page_from_content(item.get("content", ""))
        })
        source_summaries = []
        page_records = [
            record
            for batch in _page_batches(source_chunks)
            for record in batch
        ]
        fragment_counts = {}
        for page, _ in page_records:
            fragment_counts[page] = fragment_counts.get(page, 0) + 1
        fragment_seen = {}
        for page, text in page_records:
            fragment_seen[page] = fragment_seen.get(page, 0) + 1
            part_label = (
                f" (part {fragment_seen[page]} of {fragment_counts[page]})"
                if fragment_counts[page] > 1
                else ""
            )
            page_label = str(page) if page is not None else "unknown"
            context = f"PAGE {page_label}{part_label}\n{text}"
            page_schema = (
                f"pages must be the array [{page}]"
                if isinstance(page, int)
                else "pages must be an empty array"
            )
            prompt = f"""Summarize only this one page passage, separately from every other page. Preserve key facts, exact numbers and dates, definitions, conditions, exceptions, table relationships, and SQL/code. Do not infer or use outside knowledge. Include every important point from this passage. The summary must begin with the exact label `Page {page_label}{part_label}:`. Return only JSON with keys summary (string) and pages (array of integers); {page_schema}.\n\nDOCUMENT: {source}\nPASSAGE:\n{context}"""
            summary_budget = min(
                settings.OLLAMA_SUMMARY_NUM_PREDICT,
                max(512, min(768, len(context) // 8)),
            )
            result = call_ollama(
                prompt,
                num_predict=summary_budget,
                response_schema="summary",
            )
            batch_summary = result["summary"].strip()
            if not batch_summary:
                continue
            if isinstance(page, int) and page not in result.get("pages", []):
                raise ValueError(
                    f"Ollama summary did not preserve the page reference for {source}, page {page}."
                )
            label = f"Page {page_label}{part_label}:"
            if not batch_summary.casefold().startswith(label.casefold()):
                batch_summary = f"{label} {batch_summary}"
            source_summaries.append(batch_summary)
        if source_summaries:
            summaries.append((source, "\n".join(source_summaries)))

    if not summaries:
        return MISSING_ANSWER, []

    if len(summaries) == 1:
        source, summary = summaries[0]
        citation = f"Source: {source}, {_format_page_list(pages_by_source.get(source, []))}."
        return f"{summary}\n\n{citation}", [source]

    # The per-source batch summaries are already grounded. Concatenating them
    # preserves document separation and avoids a redundant model pass.
    final = "\n\n".join(f"DOCUMENT: {source}\n{summary}" for source, summary in summaries)
    citations = "; ".join(
        f"{source}, {_format_page_list(pages_by_source.get(source, []))}"
        for source, _ in summaries
    )
    return f"{final}\n\nSources: {citations}.", [source for source, _ in summaries]


# =========================================
# GENERATE AI ANSWER
# =========================================

def _unsupported_numeric_literals(answer, evidence):
    evidence_text = normalize_text(" ".join(item.get("quote", "") for item in evidence))
    literals = re.findall(r"(?<!\w)\d+(?:[.,]\d+)*(?:\s?%)?(?!\w)", answer)
    return [literal for literal in literals if normalize_text(literal) not in evidence_text]


def _compound_evidence_covers_requirements(retrieval_queries, evidence, documents):
    """Require at least one exact verified quote for each decomposed request."""
    if len(retrieval_queries) <= 1:
        return True
    for query_index in range(1, len(retrieval_queries)):
        matched_documents = [
            document for document in documents
            if query_index in document.get("matched_queries", [])
        ]
        if not matched_documents:
            return False
        covered = False
        for document in matched_documents:
            normalized_content = normalize_text(document.get("content", ""))
            for item in evidence:
                if item.get("source") != document.get("source"):
                    continue
                if item.get("page_number") != (
                    document.get("page_number") or _page_from_content(document.get("content", ""))
                ):
                    continue
                if normalize_text(item.get("quote", "")) in normalized_content:
                    covered = True
                    break
            if covered:
                break
        if not covered:
            return False
    return True


def _answer_covers_requirements(answer, retrieval_queries):
    """Check that each decomposed topic/criterion is named in the synthesis."""
    if len(retrieval_queries) <= 1:
        return True
    text = normalize_text(answer)
    aliases = {
        "eligibility": ("eligib", "qualif", "must have"),
        "duration": ("duration", "week", "month", "day"),
        "conditions": ("condition", "requirement", "must", "only", "exception"),
        "requirements": ("requirement", "must", "condition"),
        "application": ("application", "apply", "submit", "request", "notice"),
        "deadlines": ("deadline", "by", "within", "advance", "submit"),
        "deadline": ("deadline", "by", "within", "advance", "submit"),
        "carry-forward": ("carry-forward", "carry forward", "carried forward", "carryover", "unused"),
        "carry": ("carry-forward", "carry forward", "carried forward", "carryover"),
        "approval": ("approv", "manager", "supervisor", "consent"),
        "annual": ("annual", "yearly", "per year", "each year"),
        "entitlement": ("entitle", "allowed", "days", "weeks"),
        "maternity": ("maternity", "maternal"),
        "leave": ("leave",),
    }
    stopwords = {
        "a", "all", "and", "applicable", "are", "according", "can", "compare",
        "do", "does", "every", "explain", "for", "from", "how",
        "including", "is", "of", "or", "rules", "the", "what", "which", "with",
    }
    for requirement in retrieval_queries[1:]:
        parts = requirement.split(":", 1)
        tokens = [
            token for token in re.findall(r"[a-z0-9-]+", normalize_text(" ".join(parts)))
            if len(token) > 2 and token not in stopwords
        ]
        if not tokens:
            return False
        for token in tokens:
            alternatives = aliases.get(token, (token,))
            if not any(alternative in text for alternative in alternatives):
                return False
    return True


def _expand_adjacent_context(selected, authorized_documents, radius=1):
    """Add only immediately adjacent passages from the same authorized source."""
    if not selected or not authorized_documents:
        return list(selected or [])
    locations = {}
    for position, item in enumerate(authorized_documents):
        key = (item.get("source", ""), item.get("chunk_id", ""), item.get("page_number"), item.get("content", ""))
        locations.setdefault(key, position)
    expanded = list(selected)
    seen = {(x.get("source", ""), x.get("chunk_id", ""), x.get("page_number"), x.get("content", "")) for x in expanded}
    for item in list(selected):
        key = (item.get("source", ""), item.get("chunk_id", ""), item.get("page_number"), item.get("content", ""))
        position = locations.get(key)
        if position is None:
            continue
        for neighbor_position in range(max(0, position - radius), min(len(authorized_documents), position + radius + 1)):
            neighbor = authorized_documents[neighbor_position]
            if neighbor.get("source", "") != item.get("source", ""):
                continue
            if abs(neighbor_position - position) == 0:
                continue
            page = neighbor.get("page_number")
            origin_page = item.get("page_number")
            if isinstance(page, int) and isinstance(origin_page, int) and abs(page - origin_page) > 1:
                continue
            neighbor_key = (neighbor.get("source", ""), neighbor.get("chunk_id", ""), neighbor.get("page_number"), neighbor.get("content", ""))
            if neighbor_key not in seen:
                expanded.append(neighbor)
                seen.add(neighbor_key)
    return expanded


def _fallback_passage_text(content, max_chars=1100):
    """Return readable, de-duplicated source text without OCR wrapper lines."""
    value = re.sub(
        r"(?im)^\s*(?:OCR\s+image\s+region\s+\d+\s*\(page\s+\d+\)|"
        r"Full-page\s+OCR\s*\(page\s+\d+\)|={2,}\s*PAGE\s+\d+\s*={2,})\s*$\n?",
        "",
        str(content or ""),
    )
    paragraphs, seen = [], set()
    for paragraph in re.split(r"\n\s*\n+", value):
        cleaned = " ".join(line.strip() for line in paragraph.splitlines() if line.strip())
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" -|\t")
        key = normalize_text(cleaned)
        if cleaned and key and key not in seen:
            seen.add(key)
            paragraphs.append(cleaned)
    result = " ".join(paragraphs)
    if len(result) > max_chars:
        boundary = result.rfind(" ", 0, max_chars)
        result = result[:boundary if boundary > max_chars // 2 else max_chars].rstrip()
        if not re.search(r"[.!?;:]$", result):
            result += " …"
    return result


def _evidence_fallback(question, retrieval_queries, documents, reason):
    """Build a clearly-labelled source-only answer when synthesis is unusable."""
    if not documents:
        return None
    requirements = retrieval_queries[1:] if len(retrieval_queries) > 1 else [question]
    blocks, sources = [], set()
    for requirement_index, requirement in enumerate(requirements, start=1 if len(retrieval_queries) > 1 else 0):
        if len(retrieval_queries) > 1:
            candidates = [item for item in documents if requirement_index in item.get("matched_queries", [])]
        else:
            candidates = list(documents)
        evidence_blocks, seen = [], set()
        for item in candidates:
            text = _fallback_passage_text(item.get("content", ""))
            key = (item.get("source", ""), item.get("page_number"), normalize_text(text))
            if not text or key in seen:
                continue
            seen.add(key)
            source = item.get("source", "Unknown source")
            page = item.get("page_number") or _page_from_content(item.get("content", ""))
            citation = f"{source}, page {page}" if isinstance(page, int) else source
            evidence_blocks.append(f"{text}\n(Source: {citation})")
            sources.add(source)
            if len(evidence_blocks) >= 2:
                break
        heading = requirement
        if evidence_blocks:
            blocks.append(f"{heading}:\n" + "\n\n".join(evidence_blocks))
        else:
            blocks.append(f"{heading}: No supporting passage was found in the authorized documents.")
    if not sources:
        return None
    note = GENERATION_FALLBACK_NOTE if reason == "generation" else (
        "The generated answer could not be fully validated. The response below uses only retrieved document evidence."
    )
    return note + "\n\n" + "\n\n".join(blocks), sorted(sources)


def _requested_source(question, documents):
    question_text = str(question or "").casefold()
    names = sorted(
        {str(item.get("source", "")) for item in documents if item.get("source")},
        key=len,
        reverse=True,
    )
    return next((name for name in names if name.casefold() in question_text), None)


def _lexical_source_matches(question, documents):
    stopwords = {
        "according", "about", "all", "and", "are", "can", "document", "explain",
        "for", "from", "in", "is", "of", "policy", "the", "this", "what", "which",
    }
    terms = {
        term for term in re.findall(r"[a-z0-9]+", normalize_text(question))
        if len(term) > 2 and term not in stopwords
    }
    matches = []
    for document in documents:
        content = normalize_text(document.get("content", ""))
        score = sum(term in content for term in terms)
        if score >= 2:
            matches.append((score, document))
    matches.sort(key=lambda pair: pair[0], reverse=True)
    return [document for _, document in matches[:8]]


def _generate_answer_uncached(question, retrieved_documents=None, authorized_documents=None):

    request_started = time.perf_counter()

    if not question or not question.strip():
        return "Please enter a question.", []

    retrieval_started = time.perf_counter()
    retrieval_queries = build_retrieval_queries(question)
    if retrieved_documents is None:
        retrieved_documents = retrieve_documents(
            question,
            top_k=TOP_K,
            retrieval_queries=retrieval_queries,
        )
    scoped_documents = chunks if authorized_documents is None else authorized_documents
    requested_source = _requested_source(question, scoped_documents)
    if requested_source:
        scoped_documents = [
            item for item in scoped_documents
            if item.get("source") == requested_source
        ]
        retrieved_documents = [
            item for item in retrieved_documents
            if item.get("source") == requested_source
        ] or _lexical_source_matches(question, scoped_documents)
        if not retrieved_documents:
            logger.info("RAG named source has no matching evidence source=%s", requested_source)
            return MISSING_ANSWER, []
    logger.info(
        "RAG candidate selection elapsed_seconds=%.4f candidates=%s",
        time.perf_counter() - retrieval_started,
        len(retrieved_documents),
    )

    if _is_summary_question(question):
        summary, summary_sources = summarize_documents(
            question, scoped_documents, retrieved_documents
        )
        logger.info("RAG document summary completed source_count=%s", len(summary_sources))
        return summary, summary_sources

    if not retrieved_documents:
        logger.info("RAG completed without evidence in %.3f seconds", time.perf_counter() - request_started)
        return MISSING_ANSWER, []

    # 1. Direct image OCR
    image_result = retrieve_image_text(
        question,
        retrieved_documents
    )

    if image_result is not None and len(retrieval_queries) == 1:
        logger.info("RAG direct OCR answer completed in %.3f seconds", time.perf_counter() - request_started)
        return image_result

    question_type = identify_question_type(question)

    # 2. Return exact SQL directly from the documents.
    if question_type == "PROCEDURE_OR_CODE":

        sql_result = extract_sql_from_documents(question, scoped_documents)

        if sql_result is not None:
            logger.info("RAG direct SQL answer completed in %.3f seconds", time.perf_counter() - request_started)
            return sql_result

    if len(retrieval_queries) == 1:
        context_chunk_limit = min(MAX_CONTEXT_CHUNKS, 5)
        context_char_limit = min(MAX_CONTEXT_CHARS, 3000)
    else:
        context_chunk_limit = min(MAX_CONTEXT_CHUNKS, max(8, len(retrieval_queries) * 2))
        context_char_limit = MAX_CONTEXT_CHARS
    documents = select_context(
        retrieved_documents,
        max_chunks=context_chunk_limit,
        max_context_chars=context_char_limit,
    )

    if not documents:
        logger.info("RAG completed without selected context in %.3f seconds", time.perf_counter() - request_started)
        return MISSING_ANSWER, []

    numeric_result = extract_direct_numeric_fact(question, documents)
    if numeric_result is not None:
        logger.info(
            "RAG direct numeric answer completed in %.3f seconds",
            time.perf_counter() - request_started,
        )
        return numeric_result

    compound_documents = (
        extract_compound_evidence(
            question,
            retrieval_queries,
            retrieved_documents,
            return_documents=True,
        )
        if len(retrieval_queries) > 1
        else None
    )
    if compound_documents:
        compound_documents = _expand_adjacent_context(compound_documents, scoped_documents, radius=1)
        documents = select_context(
            compound_documents,
            max_chunks=len(compound_documents),
            max_context_chars=context_char_limit,
            max_chunks_per_document=len(compound_documents),
        )
        logger.info(
            "RAG using compound evidence for grounded synthesis requirements=%s chunks=%s",
            len(retrieval_queries) - 1,
            len(documents),
        )

    # 3. Reject unsupported concept definitions before
    # asking the LLM to generate an answer.
    if is_concept_definition_question(question):

        if not has_definition_evidence(question, documents):

            return MISSING_ANSWER, []

    context = prepare_context(documents)
    logger.info(
        "RAG context selected chunks=%s sources=%s context_chars=%s",
        len(documents),
        len({document['source'] for document in documents}),
        len(context),
    )

    # =====================================
    # ANSWER GENERATION PROMPT
    # =====================================

    explicit_requirements = "\n".join(
        f"{number}. {requirement}"
        for number, requirement in enumerate(retrieval_queries[1:], start=1)
    ) or "Use the single question as the only requirement."
    prompt = f"""Answer every part of the QUESTION using only the SOURCE PASSAGES.

QUESTION: {question}
EXPLICIT REQUIREMENTS TO ANSWER SEPARATELY:
{explicit_requirements}
QUESTION TYPE: {question_type}
SOURCE PASSAGES:
{context}

Rules: Answer every numbered requirement in order using concise, readable prose or bullets. For comparisons, cover every named item and criterion. Preserve supported numbers, dates, definitions, conditions, exceptions, table relationships, and SQL syntax exactly. Synthesize evidence; do not paste chunks, repeat paragraphs, include OCR labels or retrieval metadata, or infer unsupported details. If a requirement is unsupported, say which one is unavailable. Every factual point must have an exact, minimal quotation in evidence; include enough quotes to support each requirement, but do not repeat whole chunks. Return only JSON with string key "answer" and array key "evidence"; each evidence item has exact string keys "source" and "quote". If nothing is supported, use the exact missing-information response and an empty evidence array."""

    # Only ONE Ollama generation call is needed.
    try:
        result = call_ollama(prompt, response_schema="answer")
    except Exception:
        logger.exception("RAG answer generation failed; using bounded evidence fallback")
        fallback = _evidence_fallback(question, retrieval_queries, documents, "generation")
        return fallback if fallback else (GENERATION_FAILURE, [])

    if not result:
        logger.info("RAG generation produced no usable JSON in %.3f seconds", time.perf_counter() - request_started)
        fallback = _evidence_fallback(question, retrieval_queries, documents, "generation")
        return fallback if fallback else (GENERATION_FAILURE, [])

    answer = result.get("answer", "")
    evidence = result.get("evidence", [])

    if not isinstance(answer, str):
        logger.info("RAG generation produced a non-text answer in %.3f seconds", time.perf_counter() - request_started)
        fallback = _evidence_fallback(question, retrieval_queries, documents, "validation")
        return fallback if fallback else (GENERATION_FAILURE, [])

    answer = clean_generated_answer(answer)

    if not answer or answer == MISSING_ANSWER:
        logger.info("RAG generation abstained in %.3f seconds", time.perf_counter() - request_started)
        fallback = _evidence_fallback(question, retrieval_queries, documents, "validation")
        return fallback if fallback else (MISSING_ANSWER, [])

    # =====================================
    # VERIFY EXACT DOCUMENT QUOTES
    # =====================================

    verified_evidence = verify_evidence(
        evidence,
        documents
    )

    if not verified_evidence:

        logger.info("RAG rejected answer without exact evidence in %.3f seconds", time.perf_counter() - request_started)
        fallback = _evidence_fallback(question, retrieval_queries, documents, "validation")
        return fallback if fallback else (MISSING_ANSWER, [])

    if not _compound_evidence_covers_requirements(
        retrieval_queries,
        verified_evidence,
        documents,
    ):
        logger.info(
            "RAG rejected incomplete compound evidence requirements=%s",
            len(retrieval_queries) - 1,
        )
        fallback = _evidence_fallback(question, retrieval_queries, documents, "validation")
        return fallback if fallback else (INCOMPLETE_ANSWER, [])

    if not _answer_covers_requirements(answer, retrieval_queries):
        logger.info(
            "RAG rejected synthesis missing a compound requirement count=%s",
            len(retrieval_queries) - 1,
        )
        fallback = _evidence_fallback(question, retrieval_queries, documents, "validation")
        return fallback if fallback else (INCOMPLETE_ANSWER, [])

    # Table/value questions are answered with the exact retrieved row. This
    # avoids paraphrasing a cell into a contradictory value or relationship.
    structured_table_question = bool(re.search(
        r"\b(?:table|row|column|cell|index value|indexed value|exact value)\b",
        question,
        re.IGNORECASE,
    ))
    if structured_table_question:
        table_quotes = [item["quote"] for item in verified_evidence if "|" in item["quote"]]
        if table_quotes:
            answer = "\n".join(table_quotes)

    unsupported_literals = _unsupported_numeric_literals(answer, verified_evidence)
    if unsupported_literals:
        logger.warning(
            "RAG rejected unsupported numeric literals count=%s",
            len(unsupported_literals),
        )
        fallback = _evidence_fallback(question, retrieval_queries, documents, "validation")
        return fallback if fallback else (MISSING_ANSWER, [])

    # =====================================
    # FINAL ANSWER
    # =====================================

    verified_sources = sorted({
        item["source"]
        for item in verified_evidence
    })
    citation_lines = []
    for source in verified_sources:
        page_numbers = sorted({
            item.get("page_number") for item in verified_evidence
            if item["source"] == source and isinstance(item.get("page_number"), int)
        })
        if page_numbers:
            citation_lines.append(f"{source}, {_format_page_list(page_numbers)}")
        else:
            citation_lines.append(source)
    answer = answer + "\n\nSources: " + "; ".join(citation_lines) + "."

    logger.info(
        "RAG completed successfully in %.3f seconds sources=%s",
        time.perf_counter() - request_started,
        len(verified_sources),
    )

    return answer, verified_sources


def _documents_fingerprint(documents):
    """Hash only authorized metadata/content so cache invalidates on changes."""
    digest = hashlib.sha256()
    records = sorted(
        (
            str(item.get("source", "")),
            str(item.get("page_number", "")),
            str(item.get("chunk_id", "")),
            str(item.get("section", "")),
            str(item.get("content", "")),
        )
        for item in documents
    )
    for record in records:
        for value in record:
            digest.update(value.encode("utf-8", errors="replace"))
            digest.update(b"\0")
        digest.update(b"\1")
    return digest.hexdigest()


def generate_answer(
    question,
    retrieved_documents=None,
    authorized_documents=None,
    cache_scope=None,
):
    """Cache deterministic answers inside an isolated, content-versioned scope."""
    authorized_scope = chunks if authorized_documents is None else authorized_documents
    retrieval_fingerprint = (
        _documents_fingerprint(retrieved_documents)
        if retrieved_documents is not None
        else "retrieval-by-question"
    )
    scope_fingerprint = _documents_fingerprint(authorized_scope)
    scope_name = str(cache_scope or ("scope:" + scope_fingerprint))
    cache_key = (
        _ANSWER_CACHE_VERSION,
        scope_name,
        scope_fingerprint,
        retrieval_fingerprint,
        OLLAMA_MODEL,
        normalize_text(question),
    )

    with _answer_cache_lock:
        cached = _answer_cache.get(cache_key)
        if cached is not None:
            _answer_cache.move_to_end(cache_key)
            logger.info("RAG answer cache hit scope=%s", scope_name)
            return cached[0], list(cached[1])

    result = _generate_answer_uncached(
        question,
        retrieved_documents=retrieved_documents,
        authorized_documents=authorized_documents,
    )
    if isinstance(result, tuple) and len(result) == 2:
        with _answer_cache_lock:
            _answer_cache[cache_key] = (result[0], tuple(result[1] or []))
            _answer_cache.move_to_end(cache_key)
            while len(_answer_cache) > _ANSWER_CACHE_LIMIT:
                _answer_cache.popitem(last=False)
    return result


# =========================================
# TEST
# =========================================

if __name__ == "__main__":

    test_questions = [

        "What text is written in the uploaded image?",

        "What is Snowflake?",

        "What is a materialized view in Snowflake?",

        "How do I create a materialized view in Snowflake?",

        "What does REE support in PowerPoint document extraction?",

        "How does WorkMind AI identify conflicts between client requirements, project commitments, and QA activities?",

        "What is the company's maternity leave policy?"

    ]

    for question in test_questions:

        print("\n" + "=" * 60)
        print("EMPLOYEE QUESTION:", question)
        print("=" * 60)

        try:

            answer, sources = generate_answer(question)

            print("\nAI ANSWER:")
            print(answer)

            print("\nSOURCES:")

            for source in sources:
                print("-", source)

        except Exception as error:

            print("\nERROR:", str(error))
