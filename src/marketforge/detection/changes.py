from datetime import datetime, timezone
from typing import Literal

from marketforge.domain import Change, Observation

Significance = Literal["low", "medium", "high"]


def _pct(before: float | None, after: float | None) -> float | None:
    if before is None or after is None or before == 0:
        return None
    return (after - before) / before * 100


def _significance(delta_pct: float | None, threshold: float = 5.0) -> Significance:
    if delta_pct is None:
        return "low"
    magnitude = abs(delta_pct)
    return "high" if magnitude >= threshold * 2 else "medium" if magnitude >= threshold else "low"


def detect_changes(previous: list[Observation], current: list[Observation], threshold: float = 5.0) -> list[Change]:
    before_by_id = {item.entity_id: item for item in previous}
    changes: list[Change] = []
    for item in current:
        old = before_by_id.get(item.entity_id)
        if old is None:
            continue
        for metric, unit, before, after in (
            ("price", "RUB", old.price, item.price),
            ("rating", "stars", old.rating, item.rating),
            ("review_count", "reviews", old.review_count, item.review_count),
        ):
            delta = _pct(before, after)
            if delta is not None and abs(delta) >= threshold:
                changes.append(Change(entity_id=item.entity_id, entity_name=item.entity_name, metric=metric, unit=unit, before=before, after=after, delta_pct=round(delta, 2), significance=_significance(delta, threshold), evidence_refs=[old.evidence_id, item.evidence_id]))
    return changes
