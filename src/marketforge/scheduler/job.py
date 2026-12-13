"""The scheduled job. It is orchestrator.monitor plus a notification, nothing else.

Lock, timeout, budget, retries and the journal live in the orchestrator, so a manual run and
a scheduled run cannot behave differently.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from marketforge.agent.orchestrator import AgentOrchestrator
from marketforge.agent.settings import build_model
from marketforge.agent.state import new_id, now_utc
from marketforge.domain import MarketForgeError
from marketforge.domain.agent_models import AgentRun, Notification
from marketforge.language import say
from marketforge.storage import Repository


def default_question() -> str:
    return say("What changed at the competitors since the last time and how does it affect my business?", "Что изменилось у конкурентов с прошлого раза и как это влияет на мой бизнес?")


@dataclass(frozen=True)
class JobCheck:
    ready: bool
    lines: list[str]


def check_job(orchestrator: AgentOrchestrator) -> JobCheck:
    """Dry run: what would happen, without network, LLM calls or writes to market history."""
    repo = Repository(orchestrator.db_path)
    try:
        profile, watchlist, snapshots = repo.get_business_profile(), repo.list_watchlist(), repo.list_snapshots()
    finally:
        repo.close()
    try:
        build_model(orchestrator.settings)
        model_line, model_ok = f"LLM: {orchestrator.settings.model} " + say("(set up, not called)", "(настроена, вызов не проверялся)"), True
    except MarketForgeError as exc:
        model_line, model_ok = f"LLM: {exc}", False
    budget = orchestrator.settings
    lines = [
        say("business profile: ", "профиль бизнеса: ") + (profile.name if profile else say("not set", "не задан")),
        say(f"watchlist: competitors {len(watchlist)}", f"watchlist: {len(watchlist)} конкурентов"),
        say("snapshots in history: ", "срезов в истории: ") + str(len(snapshots)) + ("" if snapshots else say(" (the first run creates the baseline)", " (первый запуск создаст базовый)")),
        model_line,
        say(f"limits: {budget.max_llm_requests} LLM requests, {budget.max_tool_calls} tool calls, {budget.timeout_seconds} s", f"лимиты: {budget.max_llm_requests} обращений к LLM, {budget.max_tool_calls} вызовов инструментов, {budget.timeout_seconds} с"),
    ]
    return JobCheck(ready=bool(profile and watchlist and model_ok), lines=lines)


def run_job(orchestrator: AgentOrchestrator, *, trigger: str = "schedule", question: str | None = None, reports_dir: str | Path | None = None) -> AgentRun:
    run = orchestrator.monitor(question or default_question(), trigger=trigger)
    analysis = None
    if run.analysis_id:
        repo = Repository(orchestrator.db_path)
        try:
            analysis = next((item for item in repo.list_analyses(50) if item.id == run.analysis_id), None)
        finally:
            repo.close()

    if run.status == "skipped_locked":
        return run  # the run that holds the lock will notify
    if run.error:
        level, text = "error", (run.summary or say("The agent did not finish the analysis.", "Агентный анализ не выполнен.")) + say(" Reason: ", " Причина: ") + run.error
    elif analysis is not None and analysis.significant_change:
        level, text = "change", f"{analysis.title}. {analysis.recommendation}"
    elif analysis is not None:
        level, text = "info", say("No significant changes. ", "Значимых изменений нет. ") + analysis.title
    else:
        level, text = "info", run.summary or say("Not enough data for an analysis.", "Данных для анализа недостаточно.")
    if run.data_mode == "synthetic":
        text = say("[SYNTHETIC DATA] ", "[СИНТЕТИЧЕСКИЕ ДАННЫЕ] ") + text
    orchestrator.state.notify(Notification(id=new_id("note"), run_id=run.id, level=level, text=text, created_at=now_utc()))

    if reports_dir is not None:
        folder = Path(reports_dir)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{run.started_at:%Y%m%d_%H%M%S}_{run.id.split(':')[1]}.md").write_text(render_report(run, analysis, text), encoding="utf-8")
    return run


def analysis_sections(analysis) -> tuple[tuple[str, list[str]], ...]:
    return (
        (say("Facts", "Факты"), analysis.facts), (say("Calculations", "Расчёты"), analysis.calculations), (say("Hypotheses", "Гипотезы"), analysis.hypotheses),
        (say("Next steps", "Следующие шаги"), analysis.next_actions), (say("Assumptions", "Допущения"), analysis.assumptions), (say("Unknown", "Неизвестно"), analysis.unknowns),
    )


def render_report(run: AgentRun, analysis, headline: str) -> str:
    out = [
        f"# {headline}", "", say("- run: ", "- запуск: ") + f"`{run.id}` ({run.trigger}), " + say("status: ", "статус: ") + f"**{run.status}**",
        say("- provider: ", "- провайдер: ") + (run.provider or say("the LLM was not called", "LLM не вызывалась")), say("- data: ", "- данные: ") + f"**{run.data_mode}**",
        say("- time: ", "- время: ") + f"{run.started_at:%Y-%m-%d %H:%M} UTC", "",
    ]
    if analysis is not None:
        for title, rows in analysis_sections(analysis):
            if rows:
                out += [f"## {title}", "", *[f"- {row}" for row in rows], ""]
        out += [say("## Recommendation", "## Рекомендация"), "", analysis.recommendation, ""]
    if run.limitations:
        out += [say("## Limits of the sources", "## Ограничения источников"), "", *[f"- {row}" for row in run.limitations], ""]
    return "\n".join(out)
