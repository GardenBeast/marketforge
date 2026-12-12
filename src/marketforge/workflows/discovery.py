from __future__ import annotations

from datetime import datetime, timezone
import hashlib

from marketforge.domain import BusinessProfile, Candidate, DiscoveryResult, Evidence
from marketforge.intelligence.ranking import rank_candidates
from marketforge.sources.base import SourceConnector
from marketforge.storage import Repository


def discover_competitors(profile: BusinessProfile, connector: SourceConnector, repository: Repository, limit: int = 10, ranker=None) -> DiscoveryResult:
    query = f"{profile.niche} {profile.product} {profile.region}"
    candidates = rank_candidates(profile, connector.search(query, limit=limit), ranker=ranker)
    repository.save_candidates(candidates)
    refs: list[str] = []
    now = datetime.now(timezone.utc)
    for candidate in candidates:
        evidence = Evidence(id=f"ev:{hashlib.sha256((candidate.id + candidate.url).encode()).hexdigest()[:16]}", source_id=candidate.source_id, source_url=candidate.url, observed_at=now, entity_id=candidate.id, payload={"title": candidate.name, "snippet": candidate.snippet, "query": query})
        repository.save_evidence(evidence)
        refs.append(evidence.id)
    return DiscoveryResult(data_mode=getattr(connector, "data_mode", "live"), query=query, candidates=candidates, evidence_refs=refs, limitations=["Search results are candidate discovery, not proof of market-wide coverage."])


def confirm_watchlist(repository: Repository, candidate_ids: list[str]) -> list[Candidate]:
    repository.save_watchlist(candidate_ids)
    return repository.list_watchlist()
