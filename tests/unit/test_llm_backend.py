import json

import pytest

from marketforge.domain import BusinessImpact, BusinessProfile, Candidate, Change, Evidence, SourceError
from marketforge.intelligence.openai_compatible import OpenAICompatibleBackend
from datetime import datetime, timezone


class Response:
    def __init__(self, value): self.value = value
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self): return json.dumps(self.value).encode()


def backend_for(output):
    seen = {}
    response = {"choices": [{"message": {"content": json.dumps(output)}}]}
    def opener(request, timeout):
        seen["headers"] = request.headers
        seen["body"] = json.loads(request.data)
        seen["timeout"] = timeout
        return Response(response)
    return OpenAICompatibleBackend(api_key="test-secret", base_url="https://api.example.test/v1", model="test-model", opener=opener), seen


def test_llm_backend_rejects_plain_http_remote_provider():
    with pytest.raises(SourceError, match="HTTPS"):
        OpenAICompatibleBackend(api_key="test", base_url="http://localhost.attacker.test/v1")


def test_llm_backend_rejects_missing_api_key(monkeypatch):
    monkeypatch.delenv("MARKETFORGE_API_KEY", raising=False)
    with pytest.raises(SourceError, match="MARKETFORGE_API_KEY"):
        OpenAICompatibleBackend(api_key="", base_url="https://api.example.test/v1")


def test_llm_analysis_requires_known_evidence_reference():
    backend, _ = backend_for({"title":"x", "facts":[], "calculations":[], "hypotheses":[], "recommendation":"x", "assumptions":[], "unknowns":[], "evidence_refs":["ev:invented"]})
    profile = BusinessProfile(name="B", product="P", niche="N")
    impact = BusinessImpact(market_median_price=None, current_price=None, current_unit_margin=None, suggested_scenarios=[], assumptions=[], evidence_refs=[])
    with pytest.raises(SourceError, match="not present"):
        backend.analyze(question="q", profile=profile, changes=[], impact=impact, evidence=[])


def test_llm_request_marks_source_text_as_untrusted_and_sends_auth_header():
    backend, seen = backend_for({"title":"x", "facts":["observed"], "calculations":[], "hypotheses":[], "recommendation":"x", "assumptions":[], "unknowns":[], "evidence_refs":["ev:1"]})
    profile = BusinessProfile(name="B", product="P", niche="N")
    impact = BusinessImpact(market_median_price=None, current_price=None, current_unit_margin=None, suggested_scenarios=[], assumptions=[], evidence_refs=["ev:1"])
    result = backend.analyze(question="q", profile=profile, changes=[], impact=impact, evidence=[])
    assert result.provider == "openai-compatible:test-model"
    assert result.evidence_refs == ["ev:1"]
    assert "Authorization" in seen["headers"]
    assert "недоверенные данные" in seen["body"]["messages"][0]["content"]


def test_llm_competitor_ranking_must_cover_known_candidates():
    backend, _ = backend_for({"candidates": [{"id": "c:1", "relevance": 0.9, "reason": "Товар совпадает"}]})
    profile = BusinessProfile(name="B", product="Jacket", niche="outerwear")
    candidate = Candidate(id="c:1", name="Store", url="https://example.com", source_id="search", observed_at=datetime.now(timezone.utc))
    ranked = backend.rank_competitors(profile, [candidate])
    assert ranked[0].relevance == 0.9
    assert ranked[0].reasons == ["Товар совпадает"]


def test_llm_competitor_ranking_rejects_unknown_ids():
    backend, _ = backend_for({"candidates": [{"id": "c:invented", "relevance": 0.9, "reason": "x"}]})
    profile = BusinessProfile(name="B", product="Jacket", niche="outerwear")
    candidate = Candidate(id="c:1", name="Store", url="https://example.com", source_id="search", observed_at=datetime.now(timezone.utc))
    with pytest.raises(SourceError, match="unknown candidate"):
        backend.rank_competitors(profile, [candidate])
