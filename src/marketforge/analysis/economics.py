from statistics import median as _median

from marketforge.domain import BusinessImpact, BusinessProfile
from marketforge.language import say


def calculate_business_impact(profile: BusinessProfile, market_prices: list[float], evidence_refs: list[str] | None = None) -> BusinessImpact:
    median = float(_median(market_prices)) if market_prices else None
    current_margin = None
    if profile.current_price is not None and profile.unit_cost is not None:
        current_margin = profile.current_price - profile.unit_cost
    scenarios: list[dict[str, float | str]] = []
    prices = [value for value in [profile.current_price, median] if value is not None]
    for price in dict.fromkeys(prices):
        margin = price - profile.unit_cost if profile.unit_cost is not None else None
        if margin is None:
            continue
        scenarios.append({"label": "current" if price == profile.current_price else "market_median", "price": price, "unit_margin": margin, "margin_pct": round(margin / price * 100, 2) if price else 0.0})
    assumptions = [say("The prices are observed values of the available candidates, not an estimate of the whole market.", "Перечень цен — наблюдаемые значения доступных кандидатов, а не оценка всего рынка.")]
    if profile.unit_cost is None:
        assumptions.append(say("No unit cost is set: margin is not calculated.", "Себестоимость не задана: маржа не рассчитана."))
    return BusinessImpact(market_median_price=median, current_price=profile.current_price, current_unit_margin=current_margin, suggested_scenarios=scenarios, assumptions=assumptions, evidence_refs=evidence_refs or [])
