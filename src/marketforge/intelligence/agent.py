from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol
from uuid import uuid4

from marketforge.domain import AgentAnalysis, BusinessImpact, BusinessProfile, Change, Evidence
from marketforge.domain.models import DataMode


class AgentBackend(Protocol):
    provider: str

    def analyze(self, *, question: str, profile: BusinessProfile, changes: list[Change], impact: BusinessImpact, evidence: list[Evidence], baseline_available: bool = True, data_mode: DataMode = "live") -> AgentAnalysis: ...


class RuleBasedAgent:
    provider = "rule-based"

    def analyze(self, *, question: str, profile: BusinessProfile, changes: list[Change], impact: BusinessImpact, evidence: list[Evidence], baseline_available: bool = True, data_mode: DataMode = "live") -> AgentAnalysis:
        refs = list(dict.fromkeys([ref for change in changes for ref in change.evidence_refs] + impact.evidence_refs))
        facts = [f"{change.entity_name}: {change.metric} изменился с {change.before} до {change.after} ({change.delta_pct}%)." for change in changes]
        if data_mode != "live":
            facts.insert(0, f"Внимание: это {data_mode} данные, не подтверждённые live-наблюдения рынка.")
        if not facts and baseline_available:
            facts.append("За выбранный период не найдено изменений выше порога.")
        calculations = [f"Медианная наблюдаемая цена: {impact.market_median_price} RUB." if impact.market_median_price is not None else "Медианная цена не рассчитана."]
        hypotheses = []
        if changes:
            hypotheses.append("Изменение может указывать на усиление ценового давления, но причины и эффект на продажи не наблюдаются напрямую.")
        recommendation = "Не менять цену автоматически: сначала сравнить сценарий с целевой маржой и проверить доступные источники." if profile.unit_cost is not None else "Задать себестоимость и целевую маржу перед ценовым решением."
        unknowns = ["Реальные продажи, рекламные расходы и возвраты не наблюдаются этим источником.", "Покрытие поиска не равно всему рынку."]
        if not baseline_available:
            unknowns.append("Нет предыдущего снимка: изменение во времени пока нельзя определить.")
        return AgentAnalysis(id=f"analysis:{uuid4().hex[:16]}", title="Результат исследования рынка", question=question, data_mode=data_mode, facts=facts, calculations=calculations, hypotheses=hypotheses, recommendation=recommendation, assumptions=impact.assumptions, unknowns=unknowns, evidence_refs=refs or [item.id for item in evidence], provider=self.provider, created_at=datetime.now(timezone.utc))
