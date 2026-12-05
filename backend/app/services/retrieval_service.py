"""Vector retrieval (embed query -> filtered pgvector search with metadata)."""
from app.core.config import get_settings
from app.providers.llm import Embeddings
from app.repositories.vector_repo import VectorRepo


async def search(query: str, *, limit: int = 8, lesson: int | None = None,
                 lang: str | None = None) -> list[dict]:
    s = get_settings()
    vector = VectorRepo()
    try:
        vec = await Embeddings.embed_query(query)
        return await vector.search(vec, owner_id=s.dev_owner_id, top_k=limit, lesson=lesson, lang=lang)
    finally:
        await vector.close()
