
from functools import lru_cache

from fastembed import TextEmbedding


MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
VECTOR_SIZE = 384


@lru_cache(maxsize=1)
def get_embedding_model() -> TextEmbedding:
    """Создаёт модель эмбеддингов один раз."""
    return TextEmbedding(model_name=MODEL_NAME)


def embed_passages(texts: list[str]) -> list[list[float]]:
    """Создаёт эмбеддинги документов."""
    model = get_embedding_model()

    return [
        vector.tolist()
        for vector in model.embed(texts)
    ]


def embed_query(text: str) -> list[float]:
    """Создаёт эмбеддинг пользовательского запроса."""
    model = get_embedding_model()

    vector = next(model.query_embed(text))

    return vector.tolist()
