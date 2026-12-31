import unittest
from unittest.mock import Mock, patch

import numpy as np

import rag_engine


class FakeFaissIndex:
    def __init__(self, matrix):
        self.matrix = matrix
        self.ntotal = 4
        self.search_calls = 0

    def search(self, queries, top_k):
        self.search_calls += 1
        scores = np.full((len(queries), top_k), 0.0, dtype=np.float32)
        ids = np.full((len(queries), top_k), -1, dtype=np.int64)
        for row in range(len(queries)):
            ids[row, :2] = [row % 4, (row + 1) % 4]
            scores[row, :2] = [0.81, 0.72]
        return scores, ids


class RAGQualityTests(unittest.TestCase):
    def test_compound_question_decomposes_into_focused_queries(self):
        q = "Explain maternity leave eligibility, duration and all applicable conditions."
        queries = rag_engine.build_retrieval_queries(q)
        self.assertGreaterEqual(len(queries), 3)
        self.assertEqual(queries[0], q)
        self.assertTrue(any("duration" in item.lower() for item in queries[1:]))
        self.assertTrue(any("conditions" in item.lower() for item in queries[1:]))

    def test_coordinated_question_without_punctuation_is_decomposed(self):
        queries = rag_engine.build_retrieval_queries(
            "How many days of Earned Leave are allowed and what exceptions require approval?"
        )
        self.assertTrue(any("what exceptions" in item.lower() for item in queries[1:]))

    def test_comparison_question_searches_each_requested_criterion(self):
        q = (
            "Compare Earned Leave, Casual Leave and Sick Leave, including annual "
            "entitlement, application deadlines, carry-forward rules and approval requirements."
        )
        queries = rag_engine.build_retrieval_queries(q)
        self.assertEqual(len(queries), 13)
        for leave in ("Earned Leave", "Casual Leave", "Sick Leave"):
            for criterion in ("annual entitlement", "application deadlines", "carry-forward rules", "approval requirements"):
                self.assertTrue(any(leave.lower() in item.lower() and criterion in item.lower() for item in queries))

    def test_batched_retrieval_encodes_and_searches_once_per_private_index(self):
        q = "Explain maternity leave eligibility, duration and all applicable conditions."
        docs = [
            {"source": "private.pdf", "page_number": page, "section": "Policy", "chunk_id": f"c{page}", "content": f"Private evidence for page {page}."}
            for page in range(1, 5)
        ]
        fake_index = FakeFaissIndex(None)
        encode = Mock(return_value=np.zeros((4, 384), dtype=np.float32))
        with patch.object(rag_engine.model, "encode", encode):
            found = rag_engine.retrieve_documents(
                q, index_override=fake_index, chunks_override=docs
            )
        self.assertEqual(encode.call_count, 1)
        self.assertEqual(fake_index.search_calls, 1)
        self.assertEqual(len(encode.call_args.args[0]), len(rag_engine.build_retrieval_queries(q)))
        self.assertEqual({item["source"] for item in found}, {"private.pdf"})
        self.assertTrue(any(len(item["matched_queries"]) > 1 for item in found))

    def test_unambiguous_numeric_fact_is_exact_and_page_cited_without_llm(self):
        q = "How many days of Earned Leave are employees entitled to annually?"
        doc = {
            "source": "Leave Policy.pdf",
            "section": "Entitlement",
            "page_number": 4,
            "content": "Employees are entitled to 18 days of Earned Leave annually.",
        }
        with patch.object(rag_engine, "call_ollama", side_effect=AssertionError("LLM not needed")):
            answer, sources = rag_engine.generate_answer(
                q, retrieved_documents=[doc], authorized_documents=[doc]
            )
        self.assertIn("18 days", answer)
        self.assertIn("Leave Policy.pdf, page 4", answer)
        self.assertEqual(sources, ["Leave Policy.pdf"])

    def test_direct_numeric_extraction_preserves_complete_sentence_and_units(self):
        doc = {
            "source": "policy.pdf", "page_number": 2, "section": "Leave Policy",
            "content": "Employees are entitled to 12 days of Earned Leave annually, subject to manager approval.",
        }
        result = rag_engine.extract_direct_numeric_fact(
            "How many days of Earned Leave are employees entitled to annually?", [doc]
        )
        self.assertIsNotNone(result)
        self.assertIn("12 days", result[0])
        self.assertIn("subject to manager approval", result[0])

    def test_conditional_numeric_question_is_not_short_circuited(self):
        doc = {
            "source": "policy.pdf", "page_number": 2, "section": "Leave Policy",
            "content": "Employees are entitled to 12 days of Earned Leave annually, subject to manager approval.",
        }
        with patch.object(rag_engine, "call_ollama", return_value={
            "answer": "When approved, eligible employees receive 12 days of Earned Leave annually.",
            "evidence": [{"source": "policy.pdf", "quote": doc["content"]}],
        }) as call:
            answer, _ = rag_engine.generate_answer(
                "How many days of Earned Leave apply if the manager approves?",
                retrieved_documents=[doc], authorized_documents=[doc],
                cache_scope="quality-test:conditional-numeric",
            )
        self.assertEqual(call.call_count, 1)
        self.assertIn("12 days", answer)

    def test_conflicting_numeric_evidence_falls_back_instead_of_guessing(self):
        q = "How many days of Earned Leave are employees entitled to annually?"
        docs = [
            {"source": "policy.pdf", "page_number": 1, "content": "Employees receive 18 days of Earned Leave annually."},
            {"source": "policy.pdf", "page_number": 2, "content": "Employees receive 20 days of Earned Leave annually."},
        ]
        self.assertIsNone(rag_engine.extract_direct_numeric_fact(q, docs))

    def test_named_document_restriction_does_not_fall_back_to_another_document(self):
        q = "What is the maternity leave policy according to Indexes.pdf?"
        other_document = {
            "source": "Leave Policy.pdf", "page_number": 2,
            "content": "Maternity leave policy details are described here.",
        }
        named_document = {
            "source": "Indexes.pdf", "page_number": 1,
            "content": "CREATE INDEX ix_records ON records (record_id);",
        }
        with patch.object(rag_engine, "call_ollama", side_effect=AssertionError("should not use another source")):
            answer, sources = rag_engine.generate_answer(
                q,
                retrieved_documents=[other_document],
                authorized_documents=[other_document, named_document],
            )
        self.assertEqual(answer, rag_engine.MISSING_ANSWER)
        self.assertEqual(sources, [])

    def test_compound_extractive_answer_has_one_exact_cited_passage_per_part(self):
        q = "Explain maternity leave eligibility, duration and all applicable conditions."
        queries = rag_engine.build_retrieval_queries(q)
        docs = [
            {"source": "Leave Policy.pdf", "page_number": page, "score": 0.8,
             "matched_queries": [query_index], "query_scores": {str(query_index): 0.8},
             "content": content}
            for query_index, page, content in (
                (1, 3, "Employees meeting eligibility conditions qualify for maternity leave."),
                (2, 4, "Maternity leave duration is twenty six weeks."),
                (3, 5, "Maternity leave requires notice and medical documentation."),
            )
        ]
        answer, sources = rag_engine.extract_compound_evidence(q, queries, docs)
        self.assertIsNotNone(answer)
        self.assertEqual(sources, ["Leave Policy.pdf"])
        for term in ("eligibility", "duration", "conditions"):
            self.assertIn(term, answer.lower())
        for page in (3, 4, 5):
            self.assertIn(f"page {page}", answer.lower())

    def test_maternity_question_uses_ollama_and_cleans_repeated_ocr_wrappers(self):
        question = "Explain maternity leave eligibility, duration and all applicable conditions."
        queries = rag_engine.build_retrieval_queries(question)
        docs = []
        for number, query in enumerate(queries[1:], start=1):
            content = f"Maternity leave policy evidence for request {number} states eligibility and conditions apply."
            if number == 1:
                content = "OCR image region 1 (page 3)\n" + content
            docs.append({
                "source": "Leave Policy.pdf", "page_number": 3 + number,
                "section": "Maternity Leave", "chunk_id": f"m{number}",
                "content": content, "matched_queries": [number],
                "query_scores": {str(number): 0.84},
            })
        quoted = [item["content"].split("\n", 1)[-1] for item in docs]
        generated_answer = (
            "Maternity leave eligibility, duration and conditions are grounded in the policy.\n\n"
            "Maternity leave eligibility, duration and conditions are grounded in the policy.\n\n"
            "OCR image region 1 (page 3)\n"
            "The policy's remaining conditions are listed in the cited passage."
        )
        with patch.object(rag_engine, "call_ollama", return_value={
            "answer": generated_answer,
            "evidence": [{"source": "Leave Policy.pdf", "quote": quote} for quote in quoted],
        }) as call:
            answer, sources = rag_engine.generate_answer(
                question, retrieved_documents=docs, authorized_documents=docs,
                cache_scope="quality-test:maternity",
            )
        self.assertEqual(call.call_count, 1)
        self.assertIn("Maternity leave eligibility, duration and conditions", answer)
        self.assertEqual(answer.count("Maternity leave eligibility, duration and conditions"), 1)
        self.assertNotIn("OCR image region", answer)
        self.assertNotIn("OCR image region", call.call_args.args[0])
        self.assertIn("Leave Policy.pdf", answer)
        self.assertEqual(sources, ["Leave Policy.pdf"])

    def test_leave_comparison_is_synthesized_from_every_retrieved_requirement(self):
        question = (
            "Compare Earned Leave, Casual Leave and Sick Leave, including annual "
            "entitlement, application deadlines, carry-forward rules and approval requirements."
        )
        queries = rag_engine.build_retrieval_queries(question)
        docs = []
        for number, requirement in enumerate(queries[1:], start=1):
            entity, criterion = requirement.split(":", 1)
            content = f"{entity} {criterion.strip()} are stated in the authorized leave policy."
            docs.append({
                "source": "Leave Policy.pdf", "page_number": (number % 4) + 1,
                "section": "Leave Policy", "chunk_id": f"c{number}",
                "content": content, "matched_queries": [number],
                "query_scores": {str(number): 0.8},
            })
        answer = (
            "Earned Leave, Casual Leave and Sick Leave are compared across annual "
            "entitlement, application deadlines, carry-forward rules and approval requirements."
        )
        evidence = [{"source": item["source"], "quote": item["content"]} for item in docs]
        with patch.object(rag_engine, "call_ollama", return_value={
            "answer": answer, "evidence": evidence,
        }) as call:
            result, sources = rag_engine.generate_answer(
                question, retrieved_documents=docs, authorized_documents=docs,
                cache_scope="quality-test:comparison",
            )
        self.assertEqual(call.call_count, 1)
        prompt = call.call_args.args[0]
        for term in ("Earned Leave", "Casual Leave", "Sick Leave", "annual entitlement", "application deadlines", "carry-forward rules", "approval requirements"):
            self.assertIn(term.lower(), prompt.lower())
            self.assertIn(term.lower(), result.lower())
        self.assertEqual(sources, ["Leave Policy.pdf"])
        self.assertNotIn("CHUNK 1", result)

    def test_incomplete_compound_evidence_is_not_presented_as_a_complete_answer(self):
        question = "Explain maternity leave eligibility, duration and all applicable conditions."
        queries = rag_engine.build_retrieval_queries(question)
        docs = [
            {
                "source": "Leave Policy.pdf", "page_number": number + 1,
                "section": "Maternity Leave", "chunk_id": f"e{number}",
                "content": f"Maternity leave evidence for requirement {number} is documented.",
                "matched_queries": [number], "query_scores": {str(number): 0.8},
            }
            for number, _ in enumerate(queries[1:], start=1)
        ]
        with patch.object(rag_engine, "call_ollama", return_value={
            "answer": "Eligibility details are documented.",
            "evidence": [{"source": docs[0]["source"], "quote": docs[0]["content"]}],
        }):
            answer, sources = rag_engine.generate_answer(
                question, retrieved_documents=docs, authorized_documents=docs,
                cache_scope="quality-test:incomplete",
            )
        self.assertIn("could not be fully validated", answer)
        self.assertIn("Source: Leave Policy.pdf", answer)
        self.assertEqual(sources, ["Leave Policy.pdf"])

    def test_generation_failure_returns_clean_cited_evidence_fallback(self):
        question = "Explain maternity leave eligibility, duration and all applicable conditions."
        queries = rag_engine.build_retrieval_queries(question)
        docs = []
        for number, query in enumerate(queries[1:], start=1):
            text = f"Maternity leave evidence {number}: eligibility requires the stated condition; duration and approval details are recorded."
            docs.append({
                "source": "Leave Policy.pdf", "page_number": number + 1,
                "section": "Maternity Leave", "content": f"OCR image region 1 (page {number + 1})\n{text}",
                "matched_queries": [number],
            })
        with patch.object(rag_engine, "call_ollama", side_effect=TimeoutError("test timeout")):
            answer, sources = rag_engine.generate_answer(
                question, retrieved_documents=docs, authorized_documents=docs,
                cache_scope="quality-test:generation-fallback",
            )
        self.assertIn("generator was unavailable", answer)
        self.assertNotIn("OCR image region", answer)
        self.assertIn("page 2", answer)
        self.assertEqual(sources, ["Leave Policy.pdf"])

    def test_context_limit_is_adaptive_and_default_remains_compatible(self):
        docs = [
            {"source": "policy.pdf", "section": "Policy", "content": f"Unique passage {n}."}
            for n in range(9)
        ]
        self.assertEqual(len(rag_engine.select_context(docs, max_chunks=4, max_context_chars=1000)), 4)
        self.assertLessEqual(len(rag_engine.select_context(docs)), rag_engine.MAX_CONTEXT_CHUNKS)

    def test_sql_question_for_both_index_types_returns_both_exact_examples(self):
        docs = [{
            "source": "Indexes.pdf", "page_number": 3,
            "content": (
                "CREATE CLUSTERED INDEX ix_clustered ON records (record_id);\n\n"
                "CREATE NONCLUSTERED INDEX ix_nonclustered ON records (name);"
            ),
        }]
        answer, sources = rag_engine.extract_sql_from_documents(
            "Provide exact SQL examples for clustered and non-clustered indexes.", docs
        )
        self.assertIn("CREATE CLUSTERED INDEX ix_clustered ON records (record_id);", answer)
        self.assertIn("CREATE NONCLUSTERED INDEX ix_nonclustered ON records (name);", answer)
        self.assertEqual(sources, ["Indexes.pdf"])
        self.assertEqual(answer.count("Indexes.pdf, page 3"), 2)

    def test_all_uploaded_document_summary_scope_includes_every_authorized_source(self):
        authorized = [
            {"source": "one.pdf", "content": "first"},
            {"source": "two.pdf", "content": "second"},
        ]
        self.assertEqual(
            rag_engine._summary_scope(
                "Summarize the key information from all uploaded documents separately.",
                authorized,
                [{"source": "one.pdf"}],
            ),
            ["one.pdf", "two.pdf"],
        )

    def test_answer_cache_is_workspace_isolated_and_invalidates_on_document_change(self):
        docs = [{"source": "private.pdf", "page_number": 1, "content": "first version"}]
        with rag_engine._answer_cache_lock:
            rag_engine._answer_cache.clear()
        generated = Mock(return_value=("Grounded answer.", ["private.pdf"]))
        with patch.object(rag_engine, "_generate_answer_uncached", generated):
            first = rag_engine.generate_answer("What is stated?", authorized_documents=docs, cache_scope="user:1")
            repeated = rag_engine.generate_answer("What is stated?", authorized_documents=docs, cache_scope="user:1")
            other_user = rag_engine.generate_answer("What is stated?", authorized_documents=docs, cache_scope="user:2")
            changed_docs = [{"source": "private.pdf", "page_number": 1, "content": "updated version"}]
            invalidated = rag_engine.generate_answer("What is stated?", authorized_documents=changed_docs, cache_scope="user:1")
        with rag_engine._answer_cache_lock:
            rag_engine._answer_cache.clear()
        self.assertEqual(first, repeated)
        self.assertEqual(other_user, first)
        self.assertEqual(invalidated, first)
        self.assertEqual(generated.call_count, 3)
        self.assertEqual(rag_engine._ANSWER_CACHE_VERSION, "rag-answer-v3")

    def test_unsupported_numeric_claim_is_replaced_with_cited_source_text(self):
        q = "Explain a policy fact using this passage."
        doc = {"source": "policy.pdf", "page_number": 2, "section": "Policy", "content": "The policy states that the employee must submit the written request."}
        with patch.object(rag_engine, "call_ollama", return_value={
            "answer": "The policy grants 99 days of leave.",
            "evidence": [{"source": "policy.pdf", "quote": "The policy states that the employee must submit the written request."}],
        }):
            answer, sources = rag_engine.generate_answer(
                q, retrieved_documents=[doc], authorized_documents=[doc]
            )
        self.assertNotIn("99", answer)
        self.assertIn("written request", answer)
        self.assertIn("Source: policy.pdf, page 2", answer)
        self.assertEqual(sources, ["policy.pdf"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
