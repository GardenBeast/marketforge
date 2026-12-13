"""Fictional market with two stored snapshots, so a public demo or a new screen has data at once.

No LLM is involved and no analysis is written: what the changes mean is left to the agent.
"""

from __future__ import annotations

from pathlib import Path

from marketforge.domain import BusinessProfile
from marketforge.language import say
from marketforge.sources.simulated import SimulatedMarketConnector
from marketforge.storage import Repository
from marketforge.workflows.scan import run_market_scan

from .state import AgentState

DEMO_WATCHLIST = ("https://nordline.invalid/zhenskie-zimnie-kurtki", "https://velora.invalid/puhoviki-zhenskie", "https://boreal.invalid/zimnie-parki")


def demo_profile() -> BusinessProfile:
    return BusinessProfile(
        name=say("Sever (fictional brand)", "Север (вымышленный бренд)"), product=say("winter jacket for women", "женская зимняя куртка"),
        niche=say("outerwear for women", "женская верхняя одежда"), region=say("Russia", "Россия"),
        channels=[say("marketplace", "маркетплейс"), say("own shop", "свой магазин")],
        goals=[say("margin of at least 50%", "маржа не ниже 50%"), say("more sales in winter", "рост продаж зимой")], unit_cost=3100, current_price=6790,
    )


def seed_demo(db_path: str | Path) -> bool:
    """Fill an empty database. Returns False and changes nothing if it already has a profile or snapshots."""
    state = AgentState(db_path)
    repo = Repository(db_path)
    try:
        if repo.get_business_profile() or repo.list_snapshots():
            return False
        repo.save_business_profile(demo_profile())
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
