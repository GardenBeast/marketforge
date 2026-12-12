"""Fictional market with two stored snapshots, so a public demo or a new screen has data at once.

No LLM is involved and no analysis is written: what the changes mean is left to the agent.
"""

from __future__ import annotations

from pathlib import Path

from marketforge.domain import BusinessProfile
from marketforge.sources.simulated import SimulatedMarketConnector
from marketforge.storage import Repository
from marketforge.workflows.scan import run_market_scan

from .state import AgentState

DEMO_PROFILE = BusinessProfile(
    name="Север (вымышленный бренд)", product="женская зимняя куртка", niche="женская верхняя одежда", region="Россия",
    channels=["маркетплейс", "свой магазин"], goals=["маржа не ниже 50%", "рост продаж зимой"], unit_cost=3100, current_price=6790,
)
DEMO_WATCHLIST = ("https://nordline.invalid/zhenskie-zimnie-kurtki", "https://velora.invalid/puhoviki-zhenskie", "https://boreal.invalid/zimnie-parki")


def seed_demo(db_path: str | Path) -> bool:
    """Fill an empty database. Returns False and changes nothing if it already has a profile or snapshots."""
    state = AgentState(db_path)
    repo = Repository(db_path)
    try:
        if repo.get_business_profile() or repo.list_snapshots():
            return False
        repo.save_business_profile(DEMO_PROFILE)
        found = SimulatedMarketConnector().search("женская зимняя куртка купить магазин", 10)
        repo.save_candidates(found)
        repo.save_watchlist([item.id for item in found if item.url in DEMO_WATCHLIST])
        for day in range(2):
            scan = run_market_scan(repo, SimulatedMarketConnector(day=day))
            if day == 0:
                state.mark_reviewed(scan.snapshot.id)
        return True
    finally:
        repo.close()
