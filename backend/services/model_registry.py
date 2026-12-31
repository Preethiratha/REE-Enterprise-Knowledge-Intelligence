"""Process-wide cached access to the sentence-transformer model."""

import threading
import time

from sentence_transformers import SentenceTransformer

from backend.core.logger import get_logger


logger = get_logger("REE.MODEL")
_model_cache = {}
_model_lock = threading.Lock()


def get_embedding_model(model_name: str) -> SentenceTransformer:
    with _model_lock:
        if model_name in _model_cache:
            return _model_cache[model_name]

        started = time.perf_counter()
        model = SentenceTransformer(model_name)
        logger.info(
            "Embedding model loaded: %s in %.3f seconds",
            model_name,
            time.perf_counter() - started,
        )
        _model_cache[model_name] = model
        return model
