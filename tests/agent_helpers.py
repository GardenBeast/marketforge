"""A scripted LLM: real orchestrator, tools, validation and journal; only the model is fake."""

from __future__ import annotations

import json
from typing import Any, Callable

from pydantic_ai.messages import ModelResponse, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from marketforge.agent import AgentOrchestrator, AgentSettings
from marketforge.domain import BusinessProfile
from marketforge.sources.simulated import SimulatedMarketConnector
from marketforge.storage import Repository

PROFILE = BusinessProfile(
    name="Север (вымышленный)", product="женская зимняя куртка", niche="женская верхняя одежда",
    goals=["маржа не ниже 50%"], unit_cost=3100, current_price=6790,
)
FAST = AgentSettings(scan_retries=1, retry_delay_seconds=0, timeout_seconds=30)
Step = tuple[str, dict[str, Any]]


def synthetic_factory(repo: Repository) -> SimulatedMarketConnector:
    return SimulatedMarketConnector(day=len(repo.list_snapshots()))


def results(messages, tool: str) -> list[dict[str, Any]]:
    """What the model has received from one tool so far."""
    found = []
    for message in messages:
        for part in message.parts:
            if isinstance(part, ToolReturnPart) and part.tool_name == tool:
                content = part.content
                if hasattr(content, "model_dump"):
                    content = content.model_dump(mode="json")
                found.append(content if isinstance(content, dict) else {"error": str(content)})
    return found


def scripted(*moves: Callable[[list], Step | list[Step]]) -> FunctionModel:
    """Each move sees the conversation and returns the next tool call(s); ("final", {...}) ends the run."""
    turn = {"n": 0}

    def respond(messages, info: AgentInfo) -> ModelResponse:
        move = moves[min(turn["n"], len(moves) - 1)]
        turn["n"] += 1
        calls = move(messages)
        calls = calls if isinstance(calls, list) else [calls]
        output_tool = info.output_tools[0].name
        return ModelResponse(parts=[ToolCallPart(output_tool if name == "final" else name, json.dumps(args, ensure_ascii=False)) for name, args in calls])

    return FunctionModel(respond)


def seed(db, *, watch: tuple[str, ...] = ()) -> None:
    repo = Repository(db)
    repo.save_business_profile(PROFILE)
    if watch:
        found = SimulatedMarketConnector().search("женская зимняя куртка купить магазин", 10)
        chosen = [item for item in found if item.url in watch]
        assert len(chosen) == len(watch)
        repo.save_candidates(chosen)
        repo.save_watchlist([item.id for item in chosen])
    repo.close()


def orchestrator(db, model=None, settings: AgentSettings = FAST, factory=synthetic_factory) -> AgentOrchestrator:
    return AgentOrchestrator(db, factory, settings, model=model)


NORDLINE = "https://nordline.invalid/zhenskie-zimnie-kurtki"
VELORA = "https://velora.invalid/puhoviki-zhenskie"


def analysis_moves(*, fact: Callable[[dict], str] | None = None) -> list:
    """get_changes, then a grounded analysis built from what the tool returned."""

    def final(messages):
        report = results(messages, "get_changes")[-1]
        changes = report["changes"]
        if not changes:
            refs = results(messages, "calculate_business_impact")[-1]["evidence_refs"]
            return "final", {
                "title": "Базовый срез", "enough_evidence": True, "significant_change": False,
                "facts": [{"text": "Первый срез сохранён.", "evidence_refs": refs}], "recommendation": "Повторить наблюдение.",
                "next_actions": [{"action": "снять второй срез", "condition": "прошли сутки"}], "unknowns": ["Изменения во времени."],
            }
        top = changes[0]
        text = fact(top) if fact else f"{top['entity_name']}: {top['metric']} {top['before']} → {top['after']} ({top['delta_pct']}%)."
        return "final", {
            "title": "Конкурент изменил цену", "enough_evidence": True, "significant_change": True,
            "facts": [{"text": text, "evidence_refs": top["evidence_refs"]}],
            "hypotheses": [{"text": "Возможно, распродажа остатков.", "confidence": "medium", "evidence_refs": top["evidence_refs"], "how_to_check": "прочитать страницу акции"}],
            "recommendation": "Не снижать цену до проверки сроков акции.",
            "next_actions": [{"action": "повторить срез через сутки", "condition": "акция ещё идёт"}], "unknowns": ["Продажи конкурента."],
        }

    return [lambda m: [("get_changes", {}), ("calculate_business_impact", {})], final]
