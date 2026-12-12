from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from marketforge.domain import BusinessProfile, Candidate, Evidence


def test_business_profile_rejects_negative_cost():
    with pytest.raises(ValidationError):
        BusinessProfile(name="Brand", product="Куртка", niche="outerwear", unit_cost=-1)


def test_candidate_normalizes_aware_timestamp_to_utc():
    candidate = Candidate(
        id="candidate:1",
        name="Brand",
        url="https://example.com/item",
        source_id="public-search",
        observed_at=datetime(2026, 12, 11, 12, tzinfo=timezone.utc),
    )
    assert candidate.observed_at.tzinfo == timezone.utc


def test_evidence_requires_entity_and_payload():
    evidence = Evidence(
        id="ev:1",
        source_id="public-search",
        entity_id="candidate:1",
        observed_at=datetime.now(timezone.utc),
        payload={"title": "Brand"},
    )
    assert evidence.payload["title"] == "Brand"
