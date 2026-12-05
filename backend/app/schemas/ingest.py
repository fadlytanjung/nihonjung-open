from datetime import datetime

from pydantic import BaseModel


class UploadAccepted(BaseModel):
    source_id: str
    status: str = "pending"


class SourceView(BaseModel):
    id: str
    file_name: str
    original_name: str
    page_start: int | None
    page_end: int | None
    lesson: int | None
    status: str
    chunk_count: int
    page_count: int | None
    cache_hit: bool
    error: str | None
    ingested_at: datetime | None
