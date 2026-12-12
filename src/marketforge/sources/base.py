from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from marketforge.domain import Candidate, Observation
from marketforge.domain.models import DataMode


@dataclass(frozen=True)
class PageContent:
    url: str
    title: str
    text: str
    observed_at: datetime
    links: list[str] = field(default_factory=list)
    metrics: dict[str, float | int] = field(default_factory=dict)
    price_source: str | None = None


class SourceConnector(Protocol):
    source_id: str
    data_mode: DataMode

    def search(self, query: str, limit: int = 10) -> list[Candidate]: ...

    def fetch_candidate(self, candidate: Candidate) -> Observation: ...

    def fetch_page(self, url: str) -> PageContent: ...
