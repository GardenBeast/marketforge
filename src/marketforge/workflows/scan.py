from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256

from marketforge.domain import Evidence, NoData, ScanResult, Snapshot, SourceError
from marketforge.language import say
from marketforge.sources.base import SourceConnector
from marketforge.storage import Repository


def run_market_scan(repository: Repository, connector: SourceConnector) -> ScanResult:
    watchlist = repository.list_watchlist()
    if not watchlist:
        raise NoData(say("The watchlist is empty: confirm competitors first", "Watchlist пуст: сначала подтверди конкурентов"))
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
            quality="low" if observation.raw_payload.get("collection_method") == "search_snippet_fallback" or observation.raw_payload.get("price_source") == "visible_text" else "ok",
        ))
        observations.append(observation)
        if observation.raw_payload.get("collection_method") == "search_snippet_fallback":
            limitations.append(f"{candidate.name}: " + say("only a search snippet was received; numbers may be missing or incomplete.", "получен только сниппет поисковика; числовые поля могут отсутствовать или быть неполными."))
        elif observation.raw_payload.get("price_source") == "visible_text":
            limitations.append(f"{candidate.name}: " + say("the price is the median of prices in the page text, not the price of one product; this is a weak observation.", "цена — медиана цен в тексте страницы, а не цена конкретного товара; это слабое наблюдение."))
    snapshot_id = "snapshot:" + sha256((observed_at.isoformat() + "|" + "|".join(sorted(item.evidence_id for item in observations))).encode()).hexdigest()[:16]
    snapshot = Snapshot(id=snapshot_id, observed_at=observed_at, data_mode=getattr(connector, "data_mode", "live"), observations=observations)
    # An empty snapshot is not history: storing it would erase the baseline for the next run.
    added = repository.save_snapshot(snapshot) if observations else 0
    if not observations:
        limitations.append(say("No source returned an observation; the snapshot is empty and was not saved.", "Ни один источник не вернул доступное наблюдение; snapshot пустой и не сохранён."))
    return ScanResult(snapshot=snapshot, records_added=added, limitations=limitations)
