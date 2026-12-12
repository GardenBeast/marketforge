from datetime import datetime, timezone
from typing import Literal, cast

from marketforge.domain import Candidate, Observation
from marketforge.domain.models import DataMode
from marketforge.storage import Repository
from marketforge.sources.base import SourceConnector
from marketforge.workflows.scan import run_market_scan


class Connector:
    data_mode: DataMode = "live"
    def __init__(self):
        self.n = 0

    def fetch_candidate(self, candidate):
        self.n += 1
        return Observation(entity_id=candidate.id, entity_name=candidate.name, source_id="test", source_url=candidate.url, observed_at=datetime.now(timezone.utc), price=100 - (15 if self.n > 1 else 0), evidence_id=f"ev:{self.n}")


def test_scan_persists_observations_and_is_repeatable_for_same_evidence(tmp_path):
    repo = Repository(tmp_path / "state.sqlite")
    candidate = Candidate(id="c:1", name="C", url="https://example.com", source_id="test", observed_at=datetime.now(timezone.utc))
    repo.save_candidates([candidate])
    repo.save_watchlist([candidate.id])
    connector = Connector()
    first = run_market_scan(repo, cast(SourceConnector, connector))
    assert first.records_added == 1
    assert first.snapshot.observations[0].price == 100
    second = run_market_scan(repo, connector)
    assert second.snapshot.observations[0].price == 85
    assert len(repo.list_snapshots()) == 2


def test_scan_continues_when_one_candidate_is_blocked(tmp_path):
    from marketforge.domain import SourceError

    class PartialConnector:
        source_id = "test"
        data_mode: DataMode = "live"
        def search(self, query, limit=10):
            return []
        def fetch_candidate(self, candidate):
            if candidate.id == "c:blocked":
                raise SourceError("HTTP 401")
            return Observation(entity_id=candidate.id, entity_name=candidate.name, source_id="test", observed_at=datetime.now(timezone.utc), evidence_id="ev:ok")

    repo = Repository(tmp_path / "partial.sqlite")
    candidates = [
        Candidate(id="c:ok", name="OK", url="https://example.com", source_id="test", observed_at=datetime.now(timezone.utc)),
        Candidate(id="c:blocked", name="Blocked", url="https://example.org", source_id="test", observed_at=datetime.now(timezone.utc)),
    ]
    repo.save_candidates(candidates)
    repo.save_watchlist([item.id for item in candidates])
    result = run_market_scan(repo, PartialConnector())
    assert len(result.snapshot.observations) == 1
    assert result.records_added == 1
    assert any("HTTP 401" in item for item in result.limitations)


def test_scan_marks_search_snippet_fallback_evidence_low_quality(tmp_path):
    class SnippetConnector:
        source_id = "search"
        data_mode: DataMode = "live"
        def search(self, query, limit=10):
            return []
        def fetch_candidate(self, candidate):
            return Observation(entity_id=candidate.id, entity_name=candidate.name, source_id="search", source_url="https://example.com", observed_at=datetime.now(timezone.utc), snippet="result snippet", evidence_id="ev:snippet", raw_payload={"collection_method": "search_snippet_fallback"})

    repo = Repository(tmp_path / "snippet.sqlite")
    candidate = Candidate(id="c:snippet", name="Snippet", url="https://example.com", source_id="search", observed_at=datetime.now(timezone.utc))
    repo.save_candidates([candidate])
    repo.save_watchlist([candidate.id])
    run_market_scan(repo, SnippetConnector())
    assert repo.get_evidence(["ev:snippet"])[0].quality == "low"
