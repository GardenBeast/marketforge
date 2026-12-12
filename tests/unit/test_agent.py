from datetime import datetime, timezone

from marketforge.domain import BusinessImpact, BusinessProfile, Change, Evidence
from marketforge.intelligence.agent import RuleBasedAgent


def test_agent_does_not_claim_no_change_without_baseline():
    profile = BusinessProfile(name="Brand", product="Jacket", niche="outerwear")
    impact = BusinessImpact(market_median_price=None, current_price=None, current_unit_margin=None, suggested_scenarios=[], assumptions=[], evidence_refs=["ev:1"])
    evidence = [Evidence(id="ev:1", source_id="search", entity_id="c:1", observed_at=datetime.now(timezone.utc), payload={"snippet": "result"})]
    result = RuleBasedAgent().analyze(question="Что изменилось?", profile=profile, changes=[], impact=impact, evidence=evidence, baseline_available=False)
    assert any("нет предыдущего снимка" in item.lower() for item in result.unknowns)
    assert not any("не найдено изменений" in item.lower() for item in result.facts)


def test_agent_separates_fact_hypothesis_and_unknown():
    change = Change(entity_id="c:1", entity_name="Competitor", metric="price", unit="RUB", before=100, after=85, delta_pct=-15, significance="high", evidence_refs=["ev:1", "ev:2"])
    profile = BusinessProfile(name="Brand", product="Jacket", niche="outerwear", current_price=120, unit_cost=60)
    impact = BusinessImpact(market_median_price=85, current_price=120, current_unit_margin=60, suggested_scenarios=[], assumptions=["Observed candidates only"], evidence_refs=["ev:2"])
    evidence = [Evidence(id="ev:1", source_id="search", entity_id="c:1", observed_at=datetime.now(timezone.utc), payload={"before": 100}), Evidence(id="ev:2", source_id="search", entity_id="c:1", observed_at=datetime.now(timezone.utc), payload={"after": 85})]
    result = RuleBasedAgent().analyze(question="Что делать?", profile=profile, changes=[change], impact=impact, evidence=evidence)
    assert result.facts and result.hypotheses and result.unknowns
    assert result.evidence_refs == ["ev:1", "ev:2"]
