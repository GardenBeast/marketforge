from datetime import datetime, timezone

from marketforge.domain import BusinessProfile, Candidate
from marketforge.intelligence.ranking import rank_candidates


def test_ranking_returns_reasons_and_does_not_claim_unseen_relevance():
    profile = BusinessProfile(name="Brand", product="winter jacket", niche="outerwear")
    candidates = [
        Candidate(id="c:1", name="Outerwear jacket", url="https://example.com/1", source_id="test", observed_at=datetime.now(timezone.utc), snippet="winter jacket"),
        Candidate(id="c:2", name="Coffee shop", url="https://example.com/2", source_id="test", observed_at=datetime.now(timezone.utc)),
    ]
    ranked = rank_candidates(profile, candidates)
    assert ranked[0].id == "c:1"
    assert ranked[0].relevance and ranked[0].relevance > ranked[1].relevance
    assert ranked[1].reasons
