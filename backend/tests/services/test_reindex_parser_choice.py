"""Rebuild picks the parser adapter that produced the cached parse — offline (ADR-018, doc 09 §6).

A LandingAI parse must never be read by the LlamaParse adapter (or vice versa), and choosing an
adapter must never call a parser API.
"""
import uuid
from types import SimpleNamespace

import pytest

from app.models import RawParse
from app.providers.parser_landingai import LandingAIProvider
from app.providers.parser_llamaparse import LlamaParseProvider
from app.services import ingestion_service
from app.services.ingestion_service import _params_hash, _parser_for_cache


def _settings(landing_key: str = "landing-test-key") -> SimpleNamespace:
    return SimpleNamespace(
        llama_cloud_api_key="llx-test", llama_base_url="https://llama.invalid",
        landing_ai_api_key=landing_key, landing_ai_model="dpt-2",
    )


def _raw(params_hash: str) -> RawParse:
    return RawParse(id=uuid.uuid4(), params_hash=params_hash, raw_json={})


@pytest.fixture
def settings(monkeypatch):
    s = _settings()
    monkeypatch.setattr(ingestion_service, "get_settings", lambda: s)
    return s


def test_llamaparse_cache_maps_to_llamaparse_adapter(settings):
    ph = _params_hash(LlamaParseProvider("k", "https://x").build_params(None))
    assert isinstance(_parser_for_cache(_raw(ph)), LlamaParseProvider)


def test_landingai_cache_maps_to_landingai_adapter(settings):
    ph = _params_hash(LandingAIProvider("k", "dpt-2").build_params(None))
    assert isinstance(_parser_for_cache(_raw(ph)), LandingAIProvider)


def test_unknown_params_hash_is_refused_not_reparsed(settings):
    with pytest.raises(LookupError, match="no parser adapter matches"):
        _parser_for_cache(_raw("0000000000000000"))


def test_landingai_cache_without_key_is_refused(monkeypatch):
    monkeypatch.setattr(ingestion_service, "get_settings", lambda: _settings(landing_key=""))
    ph = _params_hash(LandingAIProvider("k", "dpt-2").build_params(None))
    with pytest.raises(LookupError):
        _parser_for_cache(_raw(ph))
