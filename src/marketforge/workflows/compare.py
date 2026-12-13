"""Compare the latest snapshot with each entity's own earlier observation."""

from __future__ import annotations

from collections.abc import Collection
from datetime import datetime

from marketforge.detection import detect_changes
from marketforge.domain import NoData, Observation, Snapshot
from marketforge.domain.agent_models import ChangeReport
from marketforge.language import say
from marketforge.storage import Repository


def _since_last_review(snapshots: list[Snapshot], reviewed: Collection[str]) -> tuple[list[Snapshot], int]:
    """Drop snapshots nobody has analysed yet from the baseline candidates.

    After an LLM outage the previous snapshot may already contain a price drop the user was
    never told about. Comparing with it would hide that drop for good.
    """
    earlier = snapshots[:-1]
    for index in range(len(earlier) - 1, -1, -1):
        if earlier[index].id in reviewed:
            return [*earlier[:index + 1], snapshots[-1]], len(earlier) - 1 - index
    return snapshots, 0


def baseline_observations(snapshots: list[Snapshot]) -> list[Observation]:
    """Last earlier observation per entity, same data mode only.

    Comparing just the two last snapshots loses the baseline whenever a site was blocked
    once, and could compare synthetic numbers with live ones.
    """
    if not snapshots:
        return []
    current = snapshots[-1]
    wanted = {item.entity_id for item in current.observations}
    found: dict[str, Observation] = {}
    for snapshot in reversed(snapshots[:-1]):
        if snapshot.data_mode != current.data_mode:
            continue
        for item in snapshot.observations:
            if item.entity_id in wanted:
                found.setdefault(item.entity_id, item)
    return list(found.values())


def _method(item: Observation) -> tuple:
    return item.raw_payload.get("collection_method"), item.raw_payload.get("price_source")


def compare_with_baseline(repository: Repository, threshold: float = 5.0, reviewed: Collection[str] = ()) -> ChangeReport:
    snapshots = repository.list_snapshots()
    if not snapshots or not snapshots[-1].observations:
        raise NoData(say("There are no observations: a market snapshot is needed first (run_market_scan)", "Нет наблюдений: сначала нужен срез рынка (run_market_scan)"))
    snapshots, skipped = _since_last_review([item for item in snapshots if item.data_mode == snapshots[-1].data_mode], reviewed)
    current = snapshots[-1]
    baseline = baseline_observations(snapshots)
    before = {item.entity_id: item for item in baseline}
    limitations: list[str] = []
    changes = []
    for change in detect_changes(baseline, current.observations, threshold):
        new = next(item for item in current.observations if item.entity_id == change.entity_id)
        if change.metric == "price" and _method(before[change.entity_id]) != _method(new):
            limitations.append(f"{change.entity_name}: " + say("the prices were collected in different ways and cannot be compared; the price change is not counted.", "цены собраны разными способами, сравнивать их нельзя; изменение цены не засчитано."))
            continue
        changes.append(change)
    changes.sort(key=lambda item: abs(item.delta_pct or 0), reverse=True)
    if skipped:
        limitations.append(say(
            f"Earlier snapshots nobody analysed: {skipped}. The comparison is with the last analysed snapshot; the values in between are in the price history.",
            f"Срезов без разбора перед этим: {skipped}. Сравнение идёт с последним разобранным срезом; промежуточные значения есть в истории цен.",
        ))
    if not baseline:
        limitations.append(say("This is the first snapshot: there is nothing to compare with yet, changes over time are unknown.", "Это первый срез: сравнивать пока не с чем, изменения во времени неизвестны."))
    changed = {item.entity_id for item in changes}
    seen = {item.entity_id for item in current.observations}
    moments: list[datetime] = [item.observed_at for item in baseline]
    return ChangeReport(
        data_mode=current.data_mode, baseline_available=bool(baseline), baseline_at=min(moments) if moments else None,
        current_at=current.observed_at, threshold_pct=threshold, changes=changes,
        unchanged_entities=[item.entity_name for item in current.observations if item.entity_id in before and item.entity_id not in changed],
        not_observed_entities=[item.name for item in repository.list_watchlist() if item.id not in seen],
        limitations=limitations,
    )
