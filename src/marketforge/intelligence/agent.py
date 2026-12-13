from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol
from uuid import uuid4

from marketforge.domain import AgentAnalysis, BusinessImpact, BusinessProfile, Change, Evidence
from marketforge.domain.models import DataMode
from marketforge.language import say


class AgentBackend(Protocol):
    provider: str

    def analyze(self, *, question: str, profile: BusinessProfile, changes: list[Change], impact: BusinessImpact, evidence: list[Evidence], baseline_available: bool = True, data_mode: DataMode = "live") -> AgentAnalysis: ...


class RuleBasedAgent:
    provider = "rule-based"

    def analyze(self, *, question: str, profile: BusinessProfile, changes: list[Change], impact: BusinessImpact, evidence: list[Evidence], baseline_available: bool = True, data_mode: DataMode = "live") -> AgentAnalysis:
        refs = list(dict.fromkeys([ref for change in changes for ref in change.evidence_refs] + impact.evidence_refs))
        facts = [f"{change.entity_name}: {change.metric} {say('changed from', 'изменился с')} {change.before} {say('to', 'до')} {change.after} ({change.delta_pct}%)." for change in changes]
        if data_mode != "live":
            facts.insert(0, say(f"Note: this is {data_mode} data, not confirmed live observations of a market.", f"Внимание: это {data_mode} данные, не подтверждённые live-наблюдения рынка."))
        if not facts and baseline_available:
            facts.append(say("No changes above the threshold were found for this period.", "За выбранный период не найдено изменений выше порога."))
        calculations = [say("Median observed price: ", "Медианная наблюдаемая цена: ") + f"{impact.market_median_price} RUB." if impact.market_median_price is not None else say("The median price is not calculated.", "Медианная цена не рассчитана.")]
        hypotheses = []
        if changes:
            hypotheses.append(say("The change may point to growing price pressure, but its causes and its effect on sales are not observed directly.", "Изменение может указывать на усиление ценового давления, но причины и эффект на продажи не наблюдаются напрямую."))
        recommendation = say("Do not change the price automatically: first compare the scenario with the target margin and check the available sources.", "Не менять цену автоматически: сначала сравнить сценарий с целевой маржой и проверить доступные источники.") if profile.unit_cost is not None else say("Set the unit cost and the target margin before any decision about the price.", "Задать себестоимость и целевую маржу перед ценовым решением.")
        unknowns = [say("Real sales, advertising costs and returns are not observed by this source.", "Реальные продажи, рекламные расходы и возвраты не наблюдаются этим источником."), say("Search coverage is not the whole market.", "Покрытие поиска не равно всему рынку.")]
        if not baseline_available:
            unknowns.append(say("There is no earlier snapshot: change over time cannot be determined yet.", "Нет предыдущего снимка: изменение во времени пока нельзя определить."))
        return AgentAnalysis(id=f"analysis:{uuid4().hex[:16]}", title=say("Market research result", "Результат исследования рынка"), question=question, data_mode=data_mode, facts=facts, calculations=calculations, hypotheses=hypotheses, recommendation=recommendation, assumptions=impact.assumptions, unknowns=unknowns, evidence_refs=refs or [item.id for item in evidence], provider=self.provider, created_at=datetime.now(timezone.utc))
