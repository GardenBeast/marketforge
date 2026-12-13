from __future__ import annotations

from datetime import datetime, timezone

from marketforge.domain import Candidate, Observation, SourceError
from marketforge.domain.models import DataMode
from marketforge.language import say
from marketforge.sources.base import PageContent


class DemoConnector:
    """Deterministic synthetic source for repeatable offline presentations."""

    source_id = "marketforge-demo"
    data_mode: DataMode = "synthetic"

    @staticmethod
    def rows() -> tuple[tuple[str, str, str, str], ...]:
        """Id, name, URL and snippet of each fictional shop in the current language."""
        return (
            ("candidate:demo-nordline", say("Nordline — winter jackets", "Nordline — зимние куртки"), "https://demo.marketforge.invalid/nordline",
             say("Synthetic example: warm jackets for women, example price 4,490 ₽.", "Синтетический пример: утеплённые женские куртки, пример цены 4 490 ₽.")),
            ("candidate:demo-velora", say("Velora — outerwear", "Velora — верхняя одежда"), "https://demo.marketforge.invalid/velora",
             say("Synthetic example: winter parkas and coats, example price 5,290 ₽.", "Синтетический пример: зимние парки и пальто, пример цены 5 290 ₽.")),
            ("candidate:demo-boreal", say("Boreal — city clothing", "Boreal — городская одежда"), "https://demo.marketforge.invalid/boreal",
             say("Synthetic example: city down jackets, example price 6,190 ₽.", "Синтетический пример: городские пуховики, пример цены 6 190 ₽.")),
        )

    def __init__(self, *, prior_snapshots: int = 0) -> None:
        self.prior_snapshots = max(prior_snapshots, 0)

    def search(self, query: str, limit: int = 10) -> list[Candidate]:
        observed_at = datetime.now(timezone.utc)
        candidates = []
        for identifier, name, url, snippet in self.rows()[:max(0, limit)]:
            candidates.append(Candidate(
                id=identifier,
                name=name,
                url=url,
                snippet=snippet,
                source_id=self.source_id,
                observed_at=observed_at,
                relevance=0.9,
                reasons=[say("Synthetic scenario for a repeatable demo.", "Синтетический сценарий для воспроизводимого демо.")],
            ))
        return candidates


    def fetch_candidate(self, candidate: Candidate) -> Observation:
        baseline = {"candidate:demo-nordline": 4490.0, "candidate:demo-velora": 5290.0, "candidate:demo-boreal": 6190.0}
        price = baseline.get(candidate.id, 4490.0)
        if self.prior_snapshots > 0 and candidate.id == "candidate:demo-nordline":
            price = 3890.0
        observed_at = datetime.now(timezone.utc)
        evidence_id = f"ev:demo:{candidate.id.rsplit(':', 1)[-1]}:{self.prior_snapshots}"
        return Observation(
            entity_id=candidate.id,
            entity_name=candidate.name,
            source_id=self.source_id,
            source_url=candidate.url,
            observed_at=observed_at,
            price=price,
            rating=4.6,
            review_count=812,
            snippet=say(f"SYNTHETIC DEMO DATA: price {price:.0f} ₽; an example, not a real observation.", f"СИНТЕТИЧЕСКИЕ ДЕМО-ДАННЫЕ: цена {price:.0f} ₽; пример, не реальное наблюдение."),
            evidence_id=evidence_id,
            raw_payload={"title": candidate.name, "url": candidate.url, "price": price, "rating": 4.6, "review_count": 812, "collection_method": "synthetic_demo", "notice": "Fictional fixture. Not live market data."},
        )

    def fetch_page(self, url: str) -> PageContent:
        raise SourceError(say("DemoConnector cannot read pages; for the agent demo use SimulatedMarketConnector", "DemoConnector не умеет читать страницы; для агентного демо используй SimulatedMarketConnector"))
