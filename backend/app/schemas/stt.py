"""Speech-to-Text schemas."""
from pydantic import BaseModel, Field


class SttOut(BaseModel):
    """Response from STT transcription."""

    text: str = Field(..., description="Transcribed text from audio")
    language: str = Field(..., description="Language code used for transcription")
    model: str = Field(..., description="Model used for transcription")
