from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request

from marketforge.domain import Candidate
from marketforge.sources.parser import parse_search_results
from marketforge.sources.public_search import PublicSearchConnector

FIXTURE = Path(__file__).parents[1] / "fixtures" / "public_search.html"


def test_parser_extracts_candidates_and_unwraps_search_redirects():
    results = parse_search_results(FIXTURE.read_text(encoding="utf-8"), observed_at="2026-12-11T12:00:00Z")
    assert len(results) == 3
    assert results[0].name == "Nordline winter jackets"
    assert results[0].url == "https://example.com/brand-a"
    assert results[1].url == "https://example.org/brand-b"
    assert all(result.source_id == "duckduckgo" for result in results)


def test_parser_rejects_unsafe_urls():
    for url in ["javascript:alert(1)", "http://example.com/item", "https://user@example.com/item", "https://127.0.0.1/"]:
        html = f'<a class="result__a" href="{url}">x</a>'
        assert parse_search_results(html, observed_at="2026-12-11T12:00:00Z") == []


def test_search_connector_builds_public_request_without_credentials(monkeypatch):
    seen = {}

    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self): return FIXTURE.read_bytes()

    def opener(request, timeout):
        seen["request"] = request
        seen["timeout"] = timeout
        return Response()

    from marketforge.sources.public_search import PublicSearchConnector
    results = PublicSearchConnector(timeout=3, opener=opener).search("женские куртки", limit=2)
    assert len(results) == 2
    assert seen["timeout"] == 3
    assert "q=" in seen["request"].full_url
    assert "Authorization" not in seen["request"].headers


def test_blocked_page_uses_current_search_snippet_with_labeled_provenance():
    def opener(request, timeout):
        if "lite.duckduckgo.com" not in request.full_url:
            raise OSError("HTTP 401")
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self): return FIXTURE.read_bytes()
        return Response()

    connector = PublicSearchConnector(opener=opener)
    observed = parse_search_results(FIXTURE.read_text(), "2026-12-11T12:00:00Z")[0].observed_at
    candidate = Candidate(id="c:1", name="Lite market result", url="https://example.net/lite", source_id="duckduckgo", observed_at=observed)
    observation = connector.fetch_candidate(candidate)
    assert observation.raw_payload["collection_method"] == "search_snippet_fallback"
    assert observation.price == 3500
