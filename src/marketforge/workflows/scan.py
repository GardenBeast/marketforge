from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256

from marketforge.domain import Evidence, ScanResult, Snapshot, SourceError
from marketforge.sources.base import SourceConnector
from marketforge.storage import Repository


def run_market_scan(repository: Repository, connector: SourceConnector) -> ScanResult:
    watchlist = repository.list_watchlist()
    if not watchlist:
        raise ValueError("Watchlist is empty; confirm competitors before scanning")
    observed_at = datetime.now(timezone.utc)
    observations = []
    limitations: list[str] = []
    for candidate in watchlist:
        try:
            observation = connector.fetch_candidate(candidate)
        except SourceError as exc:
            limitations.append(f"{candidate.name}: {exc}")
            continue
        repository.save_evidence(Evidence(
            id=observation.evidence_id,
            source_id=observation.source_id,
            source_url=observation.source_url,
            observed_at=observation.observed_at,
            entity_id=observation.entity_id,
            payload=observation.raw_payload,
            quality="low" if observation.raw_payload.get("collection_method") == "search_snippet_fallback" else "ok",
        ))
        observations.append(observation)
        if observation.raw_payload.get("collection_method") == "search_snippet_fallback":
            limitations.append(f"{candidate.name}: получен только сниппет поисковика; числовые поля могут отсутствовать или быть неполными.")
    snapshot_id = "snapshot:" + sha256((observed_at.isoformat() + "|" + "|".join(sorted(item.evidence_id for item in observations))).encode()).hexdigest()[:16]
    snapshot = Snapshot(id=snapshot_id, observed_at=observed_at, data_mode=getattr(connector, "data_mode", "live"), observations=observations)
    added = repository.save_snapshot(snapshot)
    if not observations:
        limitations.append("Ни один источник не вернул доступное наблюдение; snapshot пустой.")
    return ScanResult(snapshot=snapshot, records_added=added, limitations=limitations)
