"""Контракт MarketForge v0.1: граница между ядром (Андрей) и MCP-адаптером (Barbar).

Статус: ПРЕДЛОЖЕНИЕ. После согласования переезжает в код:
  * модели       -> src/marketforge/domain/contract.py
  * сигнатуры    -> src/marketforge/workflows/__init__.py (тела пишет Андрей)
  * ошибки       -> src/marketforge/domain/errors.py

Правила (подробно в docs/MCP_INTEGRATION.md):
  1. UI и MCP вызывают только функции из раздела "Use cases" ниже.
  2. Вход и выход — только модели отсюда; каждый use case возвращает одну модель.
  3. Внутри use cases нет вызовов LLM: факты и расчёты детерминированы.
  4. У каждого вывода есть evidence_refs; get_evidence раскрывает их.
  5. Ответ с рыночными данными несёт meta.data_mode ("synthetic" пока данных нет).

Проверено: модели проходят через mcp 2.3 (MCPServer) и pydantic 2.14 без потерь,
structured output MCP == model_dump(mode="json") прямого вызова.
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

CONTRACT_VERSION = "0.1"

DataMode = Literal["synthetic", "live"]
EntityKind = Literal["business", "company", "niche", "product"]
Level = Literal["low", "medium", "high"]
FindingType = Literal[
    "trend_up", "trend_down", "niche_overheat", "price_war",
    "competitor_weakening", "complaint_spike",
    "possible_dumping", "price_synchronization",  # всегда requires_human_review=True
]


class Meta(BaseModel):
    contract_version: str = CONTRACT_VERSION
    data_mode: DataMode                      # synthetic = демо-данные, UI обязан это показать
    generated_at: datetime
    limitations: list[str] = Field(default_factory=list)


class EntityRef(BaseModel):
    id: str                                  # "company:nordline", "niche:women-outerwear"
    kind: EntityKind
    name: str


class Evidence(BaseModel):                   # = Core record contract из ARCHITECTURE_SKELETON
    id: str                                  # "ev_000123"
    source_id: str                           # "simulated", "wb", "maps", "site"...
    source_url: str | None = None
    observed_at: datetime
    effective_at: datetime | None = None
    entity: EntityRef
    payload: dict[str, Any]                  # цена, наличие, текст отзыва и т.п.
    quality: str = "ok"


class Change(BaseModel):
    entity: EntityRef
    metric: str                              # "median_price", "in_stock_share", "rating", "assortment_size"
    unit: str                                # "RUB", "%", "шт", "звёзды"
    before: float | None
    after: float | None
    delta_pct: float | None
    significance: Level
    evidence_refs: list[str]


class Finding(BaseModel):                    # поля из ARCHITECTURE_SKELETON
    id: str
    finding_type: FindingType
    subject: EntityRef
    summary: str                             # детерминированный шаблон, НЕ текст LLM
    metrics: dict[str, float]
    calculation: str                         # как посчитано, человеческим языком
    evidence_refs: list[str]
    assumptions: list[str] = Field(default_factory=list)
    unknowns: list[str] = Field(default_factory=list)
    confidence: Level
    requires_human_review: bool = False
    created_at: datetime


class ComplaintCluster(BaseModel):
    topic: str                               # "размерная сетка"
    count: int
    share: float                             # доля среди негативных отзывов, 0..1
    trend: Literal["rising", "stable", "falling"]
    sample_quotes: list[str]
    evidence_refs: list[str]


class TimePoint(BaseModel):
    t: datetime
    value: float
    evidence_ref: str | None = None


class BusinessProfile(BaseModel):
    name: str
    niche_id: str
    channels: list[str]                      # ["wb", "offline_store"]
    price_segment: Literal["low", "mid", "high"]
    goals: list[str]                         # ["маржа не ниже 30%", "рост продаж зимой"]
    unit_cost: float | None = None           # себестоимость единицы, RUB
    current_price: float | None = None
    monthly_fixed_costs: float | None = None
    competitor_ids: list[str] = Field(default_factory=list)


class PriceScenario(BaseModel):
    label: str                               # "снизить цену до уровня конкурента A"
    price: float
    expected_volume_change_pct: float = 0.0  # допущение пользователя или агента


class ScenarioResult(BaseModel):
    label: str
    price: float
    unit_margin: float
    margin_pct: float
    monthly_profit_change: float | None      # к текущему сценарию
    breakeven_units_per_month: float | None


class AnalysisDraft(BaseModel):
    title: str
    author: Literal["ui", "internal_agent", "external_agent", "user"]
    question: str | None = None
    facts: list[str] = Field(default_factory=list)
    calculations: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    hypotheses: list[str] = Field(default_factory=list)
    recommendation: str | None = None
    evidence_refs: list[str]                 # обязательны: без источников вывод не сохраняем
    provider: str | None = None              # "anthropic:claude-sonnet-5-5", если писала LLM


class Analysis(AnalysisDraft):
    id: str
    created_at: datetime


# ---- Ответы use cases: каждый use case возвращает ровно одну модель ----

class EntityList(BaseModel):
    meta: Meta
    entities: list[EntityRef]


class SnapshotRun(BaseModel):
    meta: Meta
    observed_at: datetime
    records_added: int
    entities: list[EntityRef]


class ChangeReport(BaseModel):
    meta: Meta
    since: datetime
    until: datetime
    changes: list[Change]


class TimeSeries(BaseModel):
    meta: Meta
    entity: EntityRef
    metric: str
    unit: str
    points: list[TimePoint]


class SignalsReport(BaseModel):
    meta: Meta
    findings: list[Finding]


class ReviewInsights(BaseModel):
    meta: Meta
    company: EntityRef
    period_from: datetime
    period_to: datetime
    reviews_total: int
    avg_rating: float | None
    clusters: list[ComplaintCluster]
    evidence_refs: list[str]


class NicheAssessment(BaseModel):
    meta: Meta
    niche: EntityRef
    score: float                             # 0..100, выше = привлекательнее для входа
    drivers: dict[str, float]                # supply_growth_pct, demand_growth_pct, hhi_proxy, ...
    thresholds: dict[str, float]             # пороги, по которым считался score
    findings: list[Finding]
    evidence_refs: list[str]


class EconomicsReport(BaseModel):
    meta: Meta
    market_median_price: float
    current: ScenarioResult
    scenarios: list[ScenarioResult]
    assumptions: list[str]
    evidence_refs: list[str]


class InvestorView(BaseModel):
    meta: Meta
    subject: EntityRef
    momentum: dict[str, float]               # рост отзывов, ассортимента, цены за период
    concentration: dict[str, float] | None
    distress_signals: list[Finding]
    risks: list[str]
    disclaimer: str = "Сигналы для исследования, не инвестиционная рекомендация."


class EvidenceList(BaseModel):
    meta: Meta
    evidence: list[Evidence]


class AnalysisList(BaseModel):
    meta: Meta
    analyses: list[Analysis]


# ---- Ошибки: текст сообщения показывается пользователю и внешнему агенту как есть ----

class MarketForgeError(Exception):
    """Базовая ошибка use case. Трейсбеки наружу не отдаём."""


class NotFound(MarketForgeError):
    """Нет сущности, анализа или evidence с таким id."""


class InvalidInput(MarketForgeError):
    """Аргументы корректны по типам, но бессмысленны (since > until и т.п.)."""


class NoData(MarketForgeError):
    """Данных за период нет: сначала run_snapshot или другой период."""


# ---- Use cases: ТОЧКА ИНТЕГРАЦИИ ----
# Андрей реализует тела в marketforge.workflows. UI вызывает их напрямую,
# MCP-адаптер оборачивает каждую функцию в инструмент с тем же именем.
# Функции синхронные: так проще и Streamlit, и MCPServer (он принимает sync-инструменты).

def list_entities(kind: EntityKind | None = None) -> EntityList:
    """Отслеживаемые бизнес, конкуренты, ниши и товары."""
    raise NotImplementedError


def get_business_profile() -> BusinessProfile:
    """Профиль бизнеса пользователя: ниша, каналы, цели, себестоимость."""
    raise NotImplementedError


def set_business_profile(profile: BusinessProfile) -> BusinessProfile:
    """Сохранить профиль бизнеса (запись)."""
    raise NotImplementedError


def run_snapshot(entity_ids: list[str] | None = None) -> SnapshotRun:
    """Снять срез сейчас (запись). В synthetic-режиме двигает симуляцию на один день."""
    raise NotImplementedError


def get_changes(since: datetime, until: datetime | None = None,
                entity_ids: list[str] | None = None,
                min_significance: Level = "medium") -> ChangeReport:
    """Что изменилось у отслеживаемых компаний за период."""
    raise NotImplementedError


def get_timeseries(entity_id: str, metric: str, since: datetime,
                   until: datetime | None = None) -> TimeSeries:
    """Ряд значений метрики во времени (для графиков и своих расчётов агента)."""
    raise NotImplementedError


def get_signals(scope_id: str | None = None, since: datetime | None = None,
                types: list[FindingType] | None = None) -> SignalsReport:
    """Рыночные сигналы: тренды, перегрев, ценовая война, ослабление, подозрительные практики."""
    raise NotImplementedError


def get_review_insights(company_id: str, since: datetime | None = None,
                        top_n: int = 5) -> ReviewInsights:
    """Повторяющиеся жалобы в отзывах компании (своей или конкурента)."""
    raise NotImplementedError


def assess_niche_entry(niche_id: str) -> NicheAssessment:
    """Показатели для решения о входе в нишу: спрос, предложение, концентрация, цены."""
    raise NotImplementedError


def get_business_economics(scenarios: list[PriceScenario] | None = None) -> EconomicsReport:
    """Юнит-экономика бизнеса пользователя и сравнение ценовых сценариев."""
    raise NotImplementedError


def get_investor_view(entity_id: str) -> InvestorView:
    """Инвестиционные сигналы по компании или нише (не рекомендация)."""
    raise NotImplementedError


def get_evidence(evidence_ids: list[str]) -> EvidenceList:
    """Источники выводов: откуда, когда, что именно наблюдали."""
    raise NotImplementedError


def list_analyses(since: datetime | None = None, author: str | None = None) -> AnalysisList:
    """Прошлые анализы: отчёты UI, выводы внутреннего и внешних агентов."""
    raise NotImplementedError


def get_analysis(analysis_id: str) -> Analysis:
    """Один прошлый анализ целиком."""
    raise NotImplementedError


def save_analysis(draft: AnalysisDraft) -> Analysis:
    """Сохранить анализ в историю (запись). Без evidence_refs не сохраняется."""
    raise NotImplementedError


USE_CASES = [
    list_entities, get_business_profile, set_business_profile, run_snapshot,
    get_changes, get_timeseries, get_signals, get_review_insights,
    assess_niche_entry, get_business_economics, get_investor_view,
    get_evidence, list_analyses, get_analysis, save_analysis,
]
WRITE_USE_CASES = {"set_business_profile", "run_snapshot", "save_analysis"}
