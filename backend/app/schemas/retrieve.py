from pydantic import BaseModel, Field


class RetrieveIn(BaseModel):
    query: str = Field(min_length=1)
    limit: int = Field(default=8, ge=1, le=30)
    lesson: int | None = None       # 0 / null == no lesson filter
    lang: str | None = None         # "id" | "en"; null == any language (UI passes ui_lang)


class RetrieveHit(BaseModel):
    score: float
    point_id: str
    source_id: str | None = None
    file_name: str | None = None
    page: int | None = None
    section_path: list[str] = []
    chunk_index: int | None = None
    content_type: str | None = None
    block_types: list[str] = []
    lang: str | None = None
    text: str | None = None
    md: str | None = None
    table_html: str | None = None
    bbox: list[dict] = []


class RetrieveOut(BaseModel):
    query: str
    count: int
    results: list[RetrieveHit]
