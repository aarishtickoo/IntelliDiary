from threading import Lock

EMBEDDING_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


class SemanticSearch:

    def __init__(self, model_name=EMBEDDING_MODEL_NAME):
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self.model = SentenceTransformer(model_name)

    def embed(self, text):
        return self.model.encode(
            text,
            normalize_embeddings=True
        )

    def embed_batch(self, texts):
        return self.model.encode(
            texts,
            normalize_embeddings=True
        )


_engine: SemanticSearch | None = None
_engine_lock = Lock()


def get_semantic_search() -> SemanticSearch:
    global _engine
    with _engine_lock:
        if _engine is None:
            _engine = SemanticSearch()
        return _engine
