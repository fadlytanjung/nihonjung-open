from fastapi import APIRouter

from app.core.deps import CurrentUserDep
from app.schemas.retrieve import RetrieveHit, RetrieveIn, RetrieveOut
from app.services.retrieval_service import search

router = APIRouter(prefix="/retrieve", tags=["retrieve"])


@router.post("", response_model=RetrieveOut)
async def retrieve(body: RetrieveIn, user: CurrentUserDep):
    _ = user  # auth gate — retrieval reads the shared corpus (visibility filter in the repo)
    hits = await search(body.query, limit=body.limit, lesson=body.lesson, lang=body.lang)
    results = [
        RetrieveHit(
            score=h["score"], point_id=h["id"],
            source_id=p.get("source_id"), file_name=p.get("file_name"), page=p.get("page"),
            section_path=p.get("section_path") or [], chunk_index=p.get("chunk_index"),
            content_type=p.get("content_type"), block_types=p.get("block_types") or [],
            lang=p.get("lang"), text=p.get("text"), md=p.get("md"),
            table_html=p.get("table_html"), bbox=p.get("bbox") or [],
        )
        for h in hits
        for p in [h["payload"]]
    ]
    return RetrieveOut(query=body.query, count=len(results), results=results)
