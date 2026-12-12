from __future__ import annotations

from typing import Protocol

from marketforge.domain import Candidate, Observation
from marketforge.domain.models import DataMode


class SourceConnector(Protocol):
    source_id: str
    data_mode: DataMode

    def search(self, query: str, limit: int = 10) -> list[Candidate]: ...

    def fetch_candidate(self, candidate: Candidate) -> Observation: ...
