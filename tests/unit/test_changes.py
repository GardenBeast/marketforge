from datetime import datetime, timezone

from marketforge.detection import detect_changes
from marketforge.domain import Observation


def observation(entity_id: str, price: float, evidence_id: str) -> Observation:
    return Observation(entity_id=entity_id, entity_name="Competitor", source_id="test", observed_at=datetime.now(timezone.utc), price=price, evidence_id=evidence_id)


def test_price_change_is_evidence_linked_and_significant():
    changes = detect_changes([observation("c:1", 100, "ev:old")], [observation("c:1", 85, "ev:new")])
    assert len(changes) == 1
    assert changes[0].delta_pct == -15
    assert changes[0].significance == "high"
    assert changes[0].evidence_refs == ["ev:old", "ev:new"]


def test_identical_observations_do_not_create_change():
    assert detect_changes([observation("c:1", 100, "ev:old")], [observation("c:1", 100, "ev:new")]) == []
