import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import pymupdf
from PIL import Image, ImageDraw, ImageFont

from backend.core.config import settings
import rag_engine
from read_documents import read_pdf


class RAGDocumentFixTests(unittest.TestCase):
    def test_pdf_table_cells_and_page_number_are_preserved(self):
        with tempfile.TemporaryDirectory(prefix="ree-pdf-table-") as folder:
            path = Path(folder) / "table.pdf"
            doc = pymupdf.open()
            page = doc.new_page()
            page.insert_text((50, 50), "Selectable text on the same page.")
            xs, ys = [50, 200, 350], [80, 115, 150, 185]
            for x in xs:
                page.draw_line((x, 80), (x, 185), color=(0, 0, 0), width=1)
            for y in ys:
                page.draw_line((50, y), (350, y), color=(0, 0, 0), width=1)
            rows = [["Index", "Value"], ["Alpha", "100"], ["Beta", "200"]]
            for row_num, row in enumerate(rows):
                for col_num, value in enumerate(row):
                    page.insert_text((xs[col_num] + 5, ys[row_num] + 22), value)
            doc.save(path)
            doc.close()

            text = read_pdf(str(path))
            self.assertIn("=== PAGE 1 ===", text)
            self.assertIn("| Alpha |", text)
            self.assertIn("| Beta |", text)
            self.assertIn("| Value |", text)

    def test_table_answer_does_not_repeat_a_contradictory_model_value(self):
        document = {
            "source": "Indexes.pdf",
            "section": "Index Values",
            "page_number": 4,
            "content": "| Index | Value |\n| Alpha | 100 |",
        }
        with patch.object(rag_engine, "call_ollama", return_value={
            "answer": "The Alpha value is 200.",
            "evidence": [{"source": "Indexes.pdf", "quote": "| Index | Value |\n| Alpha | 100 |"}],
        }):
            answer, sources = rag_engine.generate_answer(
                "What is the exact value in this table?",
                retrieved_documents=[document],
                authorized_documents=[document],
            )
        self.assertIn("100", answer)
        self.assertNotIn("200", answer)
        self.assertIn("Indexes.pdf, pages 4", answer)
        self.assertEqual(sources, ["Indexes.pdf"])

    def test_ocr_reads_sql_image_on_page_with_selectable_text(self):
        with tempfile.TemporaryDirectory(prefix="ree-pdf-sql-ocr-") as folder:
            path = Path(folder) / "mixed.pdf"
            image_path = Path(folder) / "sql.png"
            image = Image.new("RGB", (1500, 360), "white")
            draw = ImageDraw.Draw(image)
            font_path = Path("C:/Windows/Fonts/arial.ttf")
            font = ImageFont.truetype(str(font_path), 58) if font_path.exists() else ImageFont.load_default()
            draw.text((35, 55), "CREATE TABLE indexes (", fill="black", font=font)
            draw.text((85, 145), "index_name VARCHAR(80)", fill="black", font=font)
            draw.text((85, 235), ");", fill="black", font=font)
            image.save(image_path)

            doc = pymupdf.open()
            page = doc.new_page()
            page.insert_text((50, 45), "This PDF page also contains searchable narrative text.")
            page.insert_image(pymupdf.Rect(45, 95, 565, 235), filename=str(image_path))
            doc.save(path)
            doc.close()

            text = read_pdf(str(path))
            self.assertIn("searchable narrative text", text)
            self.assertIn("CREATE TABLE", text.upper())
            self.assertIn("INDEX_NAME", text.upper())

    def test_sql_lookup_uses_only_the_supplied_authorized_workspace(self):
        original_chunks = rag_engine.chunks
        try:
            rag_engine.chunks = [{
                "source": "company-private.pdf", "content": "CREATE TABLE shared_secret (x INT);"
            }]
            answer = rag_engine.extract_sql_from_documents(
                "Show the SQL syntax to create a table",
                [{"source": "my-workspace.pdf", "page_number": 2,
                  "content": "CREATE TABLE my_table (id INT);"}],
            )
            self.assertIsNotNone(answer)
            text, sources = answer
            self.assertIn("CREATE TABLE my_table (id INT);", text)
            self.assertNotIn("shared_secret", text)
            self.assertIn("my-workspace.pdf, page 2", text)
            self.assertEqual(sources, ["my-workspace.pdf"])
        finally:
            rag_engine.chunks = original_chunks

    def test_exact_create_index_syntax_is_extracted_without_rewriting(self):
        answer = rag_engine.extract_sql_from_documents(
            "What is the exact SQL syntax for creating an index?",
            [{"source": "Indexes.pdf", "page_number": 3,
              "content": "```text\nCREATE UNIQUE NONCLUSTERED INDEX idx_name ON records (name);\n```"}],
        )
        self.assertIsNotNone(answer)
        self.assertIn("CREATE UNIQUE NONCLUSTERED INDEX idx_name ON records (name);", answer[0])
        self.assertIn("Indexes.pdf, page 3", answer[0])

    def test_full_summary_processes_and_labels_each_page_in_bounded_batches(self):
        previous_budget = settings.RAG_MAX_CONTEXT_CHARS
        settings.RAG_MAX_CONTEXT_CHARS = 1500
        chunks = [
            {"source": "Indexes.pdf", "page_number": page, "section": "General",
             "content": f"Page {page} unique fact. " + ("detail " * 90), "chunk_id": f"c{page}"}
            for page in (1, 2, 3)
        ]
        calls = []

        def summarize(prompt, **kwargs):
            calls.append(prompt)
            page_match = re.search(r"PASSAGE:\s*PAGE (\d+)", prompt)
            return {
                "summary": f"Page {page_match.group(1)}: Grounded page summary." if page_match else "Grounded page summary.",
                "pages": [int(page_match.group(1))] if page_match else [],
            }

        try:
            with patch.object(rag_engine, "call_ollama", side_effect=summarize):
                answer, sources = rag_engine.summarize_documents(
                    "Summarize Indexes.pdf completely", chunks, [chunks[0]]
                )
        finally:
            settings.RAG_MAX_CONTEXT_CHARS = previous_budget

        self.assertEqual(len(calls), 3)
        self.assertTrue(all("Indexes.pdf" in prompt for prompt in calls))
        for page in (1, 2, 3):
            self.assertTrue(any(f"PAGE {page}" in prompt for prompt in calls))
            self.assertIn(f"Page {page}:", answer)
        self.assertIn("pages 1-3", answer)
        self.assertEqual(sources, ["Indexes.pdf"])

    def test_truncated_ollama_json_gets_one_bounded_retry(self):
        first, second = Mock(), Mock()
        first.raise_for_status.return_value = None
        first.json.return_value = {"response": '{"answer":"cut', "eval_count": 256}
        second.raise_for_status.return_value = None
        second.json.return_value = {
            "response": '{"answer":"Recovered answer","evidence":[]}', "eval_count": 40
        }
        with patch.object(settings, "RAG_OUTPUT_RETRIES", 1), patch.object(
            rag_engine.requests, "post", side_effect=[first, second]
        ) as post:
            result = rag_engine.call_ollama("Test prompt", num_predict=256, response_schema="answer")
        self.assertEqual(result["answer"], "Recovered answer")
        self.assertEqual(post.call_count, 2)
        self.assertEqual(post.call_args.kwargs["json"]["options"]["num_predict"], 512)


if __name__ == "__main__":
    unittest.main(verbosity=2)
