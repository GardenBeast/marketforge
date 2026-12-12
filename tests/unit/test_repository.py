from datetime import datetime, timezone

from marketforge.domain import BusinessProfile, Candidate, Evidence, Observation, Snapshot
from marketforge.storage import Repository


def test_repository_round_trips_profile_and_watchlist(tmp_path):
    repo = Repository(tmp_path / "state.sqlite")
    profile = BusinessProfile(name="Brand", product="Jacket", niche="outerwear")
    candidate = Candidate(id="candidate:1", name="Competitor", url="https://example.com", source_id="test", observed_at=datetime.now(timezone.utc))
    repo.save_business_profile(profile)
    repo.save_candidates([candidate])
    repo.save_watchlist([candidate.id])
    assert repo.get_business_profile() == profile
    assert repo.list_watchlist()[0].status == "confirmed"
    repo.close()


def test_rediscovery_does_not_demote_confirmed_watchlist_candidates(tmp_path):
    repo = Repository(tmp_path / "rediscovery.sqlite")
    candidate = Candidate(id="candidate:1", name="Competitor", url="https://example.com", source_id="test", observed_at=datetime.now(timezone.utc))
    repo.save_candidates([candidate])
    repo.save_watchlist([candidate.id])
    rediscovered = candidate.model_copy(update={"observed_at": datetime.now(timezone.utc).replace(microsecond=0)})
    repo.save_candidates([rediscovered])
    assert repo.list_candidates()[0].status == "confirmed"
    assert repo.list_candidates()[0].confirmed_at == repo.list_watchlist()[0].confirmed_at
    assert repo.list_watchlist()[0].status == "confirmed"


def test_candidate_confirmation_timestamp_is_optional_but_timezone_aware_when_present():
    candidate = Candidate(id="c:time", name="Time", url="https://example.com", source_id="test", observed_at=datetime.now(timezone.utc))
    assert candidate.confirmed_at is None
    try:
        Candidate(id="c:bad-time", name="Bad", url="https://example.com", source_id="test", observed_at=datetime.now(timezone.utc), confirmed_at=datetime(2026, 1, 1))
    except ValueError:
        pass
    else:
        raise AssertionError("naive confirmation time must be rejected")


def test_watchlist_confirmation_is_atomic_for_unknown_candidate(tmp_path):
    repo = Repository(tmp_path / "atomic.sqlite")
    candidate = Candidate(id="candidate:1", name="Competitor", url="https://example.com", source_id="test", observed_at=datetime.now(timezone.utc))
    repo.save_candidates([candidate])
    try:
        repo.save_watchlist([candidate.id, "candidate:missing"])
    except ValueError:
        pass
    else:
        raise AssertionError("unknown candidate should reject the whole confirmation")
    assert repo.list_watchlist() == []
    assert repo.list_candidates()[0].status == "candidate"


def test_identical_snapshot_is_idempotent(tmp_path):
    repo = Repository(tmp_path / "state.sqlite")
    now = datetime.now(timezone.utc)
    observation = Observation(entity_id="candidate:1", entity_name="C", source_id="test", observed_at=now, price=100, evidence_id="ev:1")
    snapshot = Snapshot(id="snapshot:1", observed_at=now, data_mode="live", observations=[observation])
    repo.save_snapshot(snapshot)
    repo.save_snapshot(snapshot)
    assert len(repo.list_snapshots()) == 1
    assert repo.save_snapshot(snapshot) == 0
