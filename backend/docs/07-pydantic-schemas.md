# backend/07 — Pydantic Schemas (DTOs)

> The request/response DTOs that mirror the wire contract
> ([`10-api-contract.md`](10-api-contract.md)). Pydantic v2, `snake_case` (ADR-006), strict
> (`extra="forbid"` on inputs). These are the **only** types that cross the HTTP/WS boundary —
> never ORM rows ([`06-orm-models.md`](06-orm-models.md)).

---

## 1. Conventions

```python
# app/schemas/base.py
from pydantic import BaseModel, ConfigDict

class InModel(BaseModel):
    """Request bodies: reject unknown fields, strip whitespace."""
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

class OutModel(BaseModel):
    """Responses: built from ORM via from_attributes."""
    model_config = ConfigDict(from_attributes=True)
```

- **Inputs** use `InModel` (`extra="forbid"`) → unknown/typo fields 422 instead of silently
  ignored. **Outputs** use `OutModel` (`from_attributes=True`) → built straight off ORM rows.
- **No `camelCase` here** — the *client* maps casing at its edge
  ([`frontend/docs/05-api-client-and-types.md`](../../frontend/docs/05-api-client-and-types.md)).
- Validation errors render as the contract's `validation_error` envelope (§3 of the contract)
  via a custom `RequestValidationError` handler.

---

## 2. Shared / enums

```python
# app/schemas/common.py
from typing import Literal, Annotated
from pydantic import Field
from app.schemas.base import OutModel

Role = Literal["admin", "learner"]
UiLang = Literal["id", "en"]
CardTypeT = Literal["kanji", "vocab", "grammar", "production"]
FuriganaMode = Literal["off", "all", "smart"]
Rating = Annotated[int, Field(ge=1, le=4)]            # again|hard|good|easy

class Citation(OutModel):
    source_id: str
    file_name: str
    page: int
    lesson: int | None

class Page[T](OutModel):                               # generic cursor page
    items: list[T]
    next_cursor: str | None = None
```

---

## 3. Auth & user

```python
# app/schemas/user.py
from app.schemas.base import OutModel
from app.schemas.common import Role, UiLang

class QuotaView(OutModel):
    daily_audio_limit_seconds: int
    daily_token_limit: int
    audio_seconds_used_today: int
    tokens_used_today: int
    monthly_audio_limit_seconds: int
    audio_seconds_used_month: int

class Me(OutModel):
    id: str
    email: str
    display_name: str | None
    role: Role
    ui_lang: UiLang
    quota: QuotaView

class TokenRefreshIn(InModel):
    refresh_token: str

class TokenOut(OutModel):
    access_token: str
    expires_in: int
```

`Me` is assembled in the service from `User` + `Quota` + today's `UsageDaily` (the `*_used_*`
fields are computed, not columns).

---

## 4. Tutor & grammar

```python
# app/schemas/tutor.py
from pydantic import Field
from app.schemas.base import InModel, OutModel
from app.schemas.common import UiLang, Citation

class TutorAskIn(InModel):
    question: str = Field(min_length=1, max_length=2000)
    ui_lang: UiLang | None = None        # default → user's
    lesson: int | None = None
    grammar_point_id: str | None = None

class Example(OutModel):
    ja: str
    furigana: str | None = None
    gloss: str | None = None

class TutorAnswer(OutModel):
    answer: str
    citations: list[Citation]
    examples: list[Example]
    grounded: bool                       # false → honest fallback was returned
```

```python
# app/schemas/grammar.py
from typing import Literal
from pydantic import Field
from app.schemas.base import InModel, OutModel

DrillTypeT = Literal["fill_particle", "transform", "mcq", "free_text"]

class DrillGenerateIn(InModel):
    grammar_point_id: str
    style: str = "ujian"
    count: int = Field(default=8, ge=1, le=30)
    types: list[DrillTypeT] = Field(default_factory=lambda: ["mcq", "transform", "fill_particle"])

class DrillItemOut(OutModel):
    id: str
    type: DrillTypeT
    prompt: str
    choices: list[str] | None = None
    lesson: int | None = None

class DrillSetOut(OutModel):
    drill_set_id: str
    items: list[DrillItemOut]

class DrillGradeIn(InModel):
    item_id: str
    answer: str = Field(min_length=1)

class DrillGradeOut(OutModel):
    correct: bool
    corrected_form: str | None
    explanation: str
    can_mint_card: bool
```

---

## 5. SRS, reader, speaking, translator, admin

These mirror the contract sections directly. Representative ones:

```python
# app/schemas/srs.py
from typing import Literal
from datetime import datetime
from pydantic import Field
from app.schemas.base import InModel, OutModel
from app.schemas.common import Rating

class ReviewIn(InModel):
    card_id: str
    rating: Rating
    reviewed_at: datetime
    mode: Literal["recognition", "production", "spoken"] = "recognition"
    spoken_reading: str | None = None              # mode=spoken only

class ReviewOut(OutModel):
    card_id: str
    next_due: datetime
    fsrs_state: dict
    spoken_correct: bool | None = None

class SyncReviewItem(InModel):
    client_id: str                                 # idempotency key (offline)
    card_id: str
    rating: Rating
    reviewed_at: datetime
    mode: Literal["recognition", "production", "spoken"] = "recognition"

class SyncIn(InModel):
    reviews: list[SyncReviewItem] = Field(max_length=500)

class SyncApplied(OutModel):
    client_id: str
    card_id: str
    next_due: datetime
    fsrs_state: dict

class SyncOut(OutModel):
    applied: list[SyncApplied]
    conflicts: list[dict] = Field(default_factory=list)
```

```python
# app/schemas/admin.py
from app.schemas.base import InModel, OutModel

class QuotaPatchIn(InModel):
    daily_audio_limit_seconds: int | None = None
    daily_token_limit: int | None = None
    monthly_audio_limit_seconds: int | None = None
    enabled: bool | None = None                    # all-optional PATCH

class UsageRow(OutModel):
    user_id: str
    email: str
    audio_seconds: int
    tokens_in: int
    tokens_out: int
    est_cost_usd: float

class AdminUsageOut(OutModel):
    ceiling_usd: float
    users: list[UsageRow]
    totals: dict
```

WebSocket frame models (speaking + **translator**) are defined alongside their handlers
([`48-realtime-tutor-websocket.md`](48-realtime-tutor-websocket.md),
[`17-translator-websocket.md`](17-translator-websocket.md)) as discriminated unions on `type`:

```python
# app/schemas/ws.py  (translator example — discriminated by "type")
from typing import Literal, Annotated, Union
from pydantic import Field, BaseModel

class TStart(BaseModel):
    type: Literal["start"]
    access_token: str
    direction: Literal["id_en_to_ja", "ja_to_id_en"]
    source_lang: Literal["id", "en", "ja"]
    ui_lang: Literal["id", "en"]
    save_transcript: bool = False
    speak_target: bool = True

class TSetDirection(BaseModel):
    type: Literal["set_direction"]
    direction: Literal["id_en_to_ja", "ja_to_id_en"]
    source_lang: Literal["id", "en", "ja"]

class TEnd(BaseModel):
    type: Literal["end"]

TranslatorClientMsg = Annotated[Union[TStart, TSetDirection, TEnd], Field(discriminator="type")]
```

---

## 6. Mapping ORM → DTO

Services build DTOs explicitly; computed fields (e.g. `Me.quota.*_used_*`) are filled from
queries, not columns:

```python
# in a service
me = Me.model_validate(user)                       # base fields via from_attributes
me.quota = QuotaView(
    **quota_columns,
    audio_seconds_used_today=usage.audio_seconds_used,
    tokens_used_today=usage.input_tokens_used + usage.output_tokens_used,
    audio_seconds_used_month=month_audio,
)
```

## 7. Open questions / to verify
- Whether to auto-generate the TS contract types from these schemas (FastAPI OpenAPI →
  `openapi-typescript`) to keep FE/BE in lockstep — likely yes; tracked in
  [`frontend/docs/05-api-client-and-types.md`](../../frontend/docs/05-api-client-and-types.md).
- Max lengths / rate caps per field (anti-abuse) — finalize with quota design.

> Next: [`08-repositories.md`](08-repositories.md).
