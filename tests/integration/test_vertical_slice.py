from datetime import datetime, timezone

from marketforge.domain import BusinessProfile, Candidate, Observation
from marketforge.domain.models import DataMode
from marketforge.sources.base import SourceConnector
from marketforge.storage import Repository
from marketforge.workflows import analyze, confirm, discover, scan, set_business_profile


class FixtureConnector:
    source_id = "fixture"
    data_mode: DataMode = "synthetic"

    def __init__(self):
        self.run = 0

    def search(self, query, limit=10):
        now = datetime.now(timezone.utc)
        return [Candidate(id="c:1", name="Nordline jacket", url="https://example.com/nordline", source_id=self.source_id, observed_at=now, snippet="winter jacket", relevance=1), Candidate(id="c:2", name="Velora jacket", url="https://example.com/velora", source_id=self.source_id, observed_at=now, snippet="winter jacket", relevance=1)]

    def fetch_candidate(self, candidate):
        self.run += 1
        price = 100 if self.run <= 2 else 85
        return Observation(entity_id=candidate.id, entity_name=candidate.name, source_id=self.source_id, source_url=candidate.url, observed_at=datetime.now(timezone.utc), price=price, evidence_id=f"ev:{self.run}")


def test_first_analysis_does_not_claim_changes_without_a_prior_snapshot(tmp_path):
    repo = Repository(tmp_path / "first-run.sqlite")
    connector = FixtureConnector()
    set_business_profile(repo, BusinessProfile(name="Brand", product="winter jacket", niche="outerwear"))
    result = discover(repo, connector, limit=2)
    confirm(repo, [candidate.id for candidate in result.candidates])
    scan(repo, connector)
    analysis = analyze(repo, connector, "Что изменилось?")
    assert any("нет предыдущего снимка" in item.lower() for item in analysis.unknowns)
    assert not any("не найдено изменений" in item.lower() for item in analysis.facts)


def test_vertical_slice_persists_profile_discovers_scans_and_analyzes(tmp_path):
    repo = Repository(tmp_path / "state.sqlite")
    connector = FixtureConnector()
    set_business_profile(repo, BusinessProfile(name="Brand", product="winter jacket", niche="outerwear", current_price=120, unit_cost=60))
    result = discover(repo, connector, limit=2)
    assert len(result.candidates) == 2
    confirm(repo, [candidate.id for candidate in result.candidates])
    scan(repo, connector)
    scan(repo, connector)
    analysis = analyze(repo, connector, "Что изменилось и что делать?")
    assert analysis.facts
    assert analysis.evidence_refs
    assert analysis.data_mode == "synthetic"
