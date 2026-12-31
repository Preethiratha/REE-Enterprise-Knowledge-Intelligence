
import importlib
import requests

import rag_engine

from backend.core.logger import get_logger

logger = get_logger("REE.RAG")


class RAGServiceError(RuntimeError):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code


def ask_question(question: str, workspace_user_id: int | None = None):

    try:

        logger.info("Received employee question")

        if not question or not question.strip():

            return {
                "success": False,
                "answer": "Please enter a question.",
                "sources": []
            }

        # Use the latest RAG engine module
        current_engine = importlib.import_module("rag_engine")
        cache_scope = (
            "shared-workspace"
            if workspace_user_id is None
            else f"private-workspace:{workspace_user_id}"
        )

        if workspace_user_id is None:
            answer, sources = current_engine.generate_answer(
                question.strip(), cache_scope=cache_scope
            )
        else:
            from backend.services import user_workspace_service

            private_documents = user_workspace_service.retrieve_documents(
                workspace_user_id, question.strip()
            )
            private_chunks = user_workspace_service.authorized_chunks(workspace_user_id)
            answer, sources = current_engine.generate_answer(
                question.strip(),
                retrieved_documents=private_documents,
                authorized_documents=private_chunks,
                cache_scope=cache_scope,
            )

        logger.info("AI answer generated successfully")

        return {
            "success": True,
            "answer": answer,
            "sources": sources
        }

    except requests.Timeout as error:
        logger.exception("AI request timed out")
        raise RAGServiceError(504, "AI generation timed out. Please try again.") from error

    except requests.ConnectionError as error:
        logger.exception("Ollama is unavailable")
        raise RAGServiceError(503, "Ollama is unavailable. Check the local AI service.") from error

    except requests.HTTPError as error:
        logger.exception("Ollama returned an HTTP error")
        raise RAGServiceError(502, "Ollama returned an error while generating the answer.") from error

    except ValueError as error:
        logger.exception("Ollama returned an invalid response")
        raise RAGServiceError(502, "Ollama returned an invalid answer format.") from error

    except Exception as error:
        logger.exception(
            "Error while generating AI answer"
        )
        raise RAGServiceError(500, "Unable to process the AI request.") from error
