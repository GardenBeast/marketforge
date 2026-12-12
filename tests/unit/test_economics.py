from datetime import datetime, timezone

from marketforge.analysis import calculate_business_impact
from marketforge.domain import BusinessProfile


def test_business_impact_keeps_calculations_transparent():
    profile = BusinessProfile(name="Brand", product="Jacket", niche="outerwear", current_price=500, unit_cost=300)
    impact = calculate_business_impact(profile, [400, 450, 500], ["ev:1"])
    assert impact.market_median_price == 450
    assert impact.current_unit_margin == 200
    assert any(item["label"] == "market_median" and item["unit_margin"] == 150 for item in impact.suggested_scenarios)
    assert impact.evidence_refs == ["ev:1"]
