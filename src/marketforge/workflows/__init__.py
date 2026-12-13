from __future__ import annotations

from datetime import datetime, timezone

from marketforge.analysis import calculate_business_impact
from marketforge.domain import AgentAnalysis, BusinessProfile, Change, Evidence, NoData
from marketforge.intelligence.agent import AgentBackend, RuleBasedAgent
from marketforge.language import say
from marketforge.sources.base import SourceConnector
from marketforge.storage import Repository
from .compare import compare_with_baseline
from .discovery import confirm_watchlist, discover_competitors
from .scan import run_market_scan


def set_business_profile(repository: Repository, profile: BusinessProfile) -> BusinessProfile:
    repository.save_business_profile(profile)
    return profile


def discover(repository: Repository, connector: SourceConnector, limit: int = 10, ranker=None):
    profile = repository.get_business_profile()
    if profile is None:
        raise NoData(say("Set up the business profile first", "Сначала задайте профиль бизнеса"))
    return discover_competitors(profile, connector, repository, limit, ranker=ranker)


def confirm(repository: Repository, candidate_ids: list[str]):
    return confirm_watchlist(repository, candidate_ids)


def scan(repository: Repository, connector: SourceConnector):
    return run_market_scan(repository, connector)


def changes(repository: Repository, threshold: float = 5.0) -> list[Change]:
    report = compare_with_baseline(repository, threshold)
    if not report.baseline_available:
        raise NoData(say("At least two snapshots are needed for a comparison", "Нужно минимум два snapshot для сравнения"))
    return report.changes


def analyze(repository: Repository, connector: SourceConnector, question: str, backend: AgentBackend | None = None) -> AgentAnalysis:
    profile = repository.get_business_profile()
    if profile is None:
        raise NoData(say("Set up the business profile first", "Сначала задайте профиль бизнеса"))
    snapshots = repository.list_snapshots()
    if not snapshots:
        scanned = scan(repository, connector)
        snapshots = [scanned.snapshot]
    current = snapshots[-1]
    if not current.observations:
        raise NoData(say("The last snapshot is empty: a market analysis needs observations", "Последний snapshot пуст: анализ рынка невозможен без наблюдений"))
    comparison = compare_with_baseline(repository)
    found_changes = comparison.changes
    evidence_ids = list(dict.fromkeys([ref for item in found_changes for ref in item.evidence_refs] + [item.evidence_id for item in current.observations]))
    evidence = repository.get_evidence(evidence_ids)
    market_prices = [item.price for item in current.observations if item.price is not None]
    impact = calculate_business_impact(profile, market_prices, evidence_ids)
    result = (backend or RuleBasedAgent()).analyze(question=question, profile=profile, changes=found_changes, impact=impact, evidence=evidence, baseline_available=comparison.baseline_available, data_mode=current.data_mode)
    return result
