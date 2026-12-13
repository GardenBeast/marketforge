"""AgentOrchestrator owns the decision loop: the LLM picks the steps, Python limits and records them.

There is no rule-based substitute here. If the LLM cannot finish, the run ends with an
explicit status and no analysis is stored.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel
from pydantic_ai import Agent, ModelRetry, capture_run_messages
from pydantic_ai.exceptions import (
    ModelAPIError, ModelHTTPError, RunTimedOut, ToolFailed, UnexpectedModelBehavior, UsageLimitExceeded, UserError,
)
from pydantic_ai.messages import RetryFeedbackPart, ToolReturnPart
from pydantic_ai.toolsets import FunctionToolset, WrapperToolset
from pydantic_ai.usage import RunUsage, UsageLimits

from marketforge.domain import AgentUnavailable, InvalidInput, MarketForgeError, NoData, NotFound, ScanResult
from marketforge.domain.agent_models import (
    AgentRun, AgentStep, AnalysisDraft, ResearchOutcome, RunKind, RunStatus, Watchlist,
)
from marketforge.language import say
from marketforge.workflows.scan import run_market_scan

from .grounding import ungrounded_numbers
from .settings import AgentSettings, build_model, load_skill
from .state import AgentState, new_id, now_utc
from .tools import ConnectorFactory, MarketToolbox, RunSession, ToolSpec, tool_registry

StepListener = Callable[[AgentStep], None]
MONITOR_LOCK = "monitor"
MIN_SEARCHES = 2


def summarize(tool: str, data: Any) -> str:
    """Short human-readable result for the journal."""
    if not isinstance(data, dict):
        return str(data)[:300]
    if "hits" in data:
        return say(f"{len(data['hits'])} results: ", f"{len(data['hits'])} результатов: ") + ", ".join(dict.fromkeys(hit["host"] for hit in data["hits"]))
    if "untrusted_text" in data:
        return say("read: ", "прочитано: ") + data["title"] if data["status"] == "ok" else say("page is closed: ", "страница закрыта: ") + data["limitations"][0]
    if tool == "validate_candidate_relevance":
        same = say(", same business as ", ", тот же бизнес, что ") + data["same_business_as"] if data.get("same_business_as") else ""
        return f"{data['business_name']}: relevant={data['relevant']}, {data['entity_type']}, {say('confidence', 'уверенность')} {data['confidence']}{same}"
    if "baseline_available" in data:
        if not data["baseline_available"]:
            return say("first snapshot, nothing to compare with", "первый срез, сравнивать не с чем")
        return "; ".join(f"{item['entity_name']}: {item['metric']} {item['before']} → {item['after']} ({item['delta_pct']}%)" for item in data["changes"]) or say("no changes above the threshold", "изменений выше порога нет")
    if tool == "propose_watchlist":
        count = len(data["candidate_ids"])
        return f"{data['id']}: " + say(f"{count} proposed, waiting for a human decision", f"предложено {count}, ждёт решения человека")
    if "snapshot" in data:
        rows = data["snapshot"]["observations"]
        return say("market snapshot, observations: ", "срез рынка, наблюдений: ") + str(len(rows)) + (": " + ", ".join(f"{item['entity_name']} {_money(item['price'])}" for item in rows) if rows else "")
    if tool == "get_business_profile":
        return f"{data['name']}: {data['product']}, {say('price', 'цена')} {_money(data['current_price'])}, {say('unit cost', 'себестоимость')} {_money(data['unit_cost'])}"
    if tool == "get_watchlist":
        return say(f"watching {len(data['items'])}: ", f"под наблюдением {len(data['items'])}: ") + ", ".join(item["name"] for item in data["items"])
    if tool == "list_candidates":
        return say("known candidates: ", "известно кандидатов: ") + str(len(data["candidates"]))
    if tool == "get_price_history":
        return f"{data['entity_name']}: " + " → ".join(_money(item["price"]) for item in data["points"])
    if tool == "calculate_business_impact":
        return say("median price ", "медиана цен ") + f"{_money(data['market_median_price'])}; " + ", ".join(f"{item['label']}: {say('margin', 'маржа')} {item['margin_pct']}%" for item in data["suggested_scenarios"])
    if tool == "calculate_price_scenarios":
        return "; ".join(f"{item['label']} ({_money(item['price'])}): {say('margin', 'маржа')} {item['margin_pct']}%" for item in data["scenarios"])
    if tool == "get_evidence":
        return say("sources opened: ", "открыто источников: ") + f"{len(data['evidence'])}: " + ", ".join(dict.fromkeys(item["source_url"] or item["source_id"] for item in data["evidence"]))
    return json.dumps(data, ensure_ascii=False)[:300]


def _money(value: float | None) -> str:
    if value is None:
        return say("unknown", "цена неизвестна")
    return say(f"{value:,.0f} ₽", f"{value:,.0f} ₽".replace(",", " "))


class Journal:
    """Writes every tool call of one run. Used by the internal agent and by the MCP server."""

    def __init__(self, state: AgentState, session: RunSession, listener: StepListener | None = None) -> None:
        self.state, self.session, self.listener = state, session, listener

    def record(self, *, actor: str, tool: str, args: dict[str, Any], ok: bool, summary: str, started: float) -> None:
        shown = {key: (value[:300] if isinstance(value, str) else value) for key, value in args.items() if key != "reason"}
        step = self.state.add_step(AgentStep(
            run_id=self.session.run_id, index=0, actor=actor, tool=tool, args=json.loads(json.dumps(shown, ensure_ascii=False, default=str)),
            reason=args.get("reason") if isinstance(args.get("reason"), str) else None, ok=ok, result_summary=summary[:600],
            started_at=now_utc(), duration_ms=int((time.monotonic() - started) * 1000),
        ))
        if self.listener:
            self.listener(step)

    def success(self, tool: str, args: dict[str, Any], result: Any, started: float, actor: str = "agent") -> None:
        data = result.model_dump(mode="json") if isinstance(result, BaseModel) else result
        self.session.absorb(data)
        self.record(actor=actor, tool=tool, args=args, ok=True, summary=summarize(tool, data), started=started)


def _journal_rejected_answers(journal: Journal, messages: list[Any]) -> None:
    """Final answers that were sent back. Without them an "invalid_output" run gives no hint of what went wrong."""
    for part in (part for message in messages for part in message.parts):
        # Plain text instead of an answer comes back as feedback, a wrong answer as a retried call of the output tool.
        wrong_answer = isinstance(part, ToolReturnPart) and part.outcome == "retried" and part.tool_name.startswith("final_result")
        if not wrong_answer and not isinstance(part, RetryFeedbackPart):
            continue
        # Validation errors carry the whole rejected input, so only the place and the reason are kept.
        why = part.content if isinstance(part.content, str) else "; ".join(f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in part.content if isinstance(item, dict))
        journal.record(actor="system", tool="check_answer", args={}, ok=False, summary=say("answer sent back for correction: ", "ответ возвращён на доработку: ") + why, started=time.monotonic())


class _JournaledToolset(WrapperToolset):
    journal: Journal

    def __init__(self, wrapped, journal: Journal) -> None:
        super().__init__(wrapped)
        self.journal = journal

    async def call_tool(self, name, tool_args, ctx, tool):
        started = time.monotonic()
        try:
            result = await super().call_tool(name, tool_args, ctx, tool)
        except MarketForgeError as exc:
            self.journal.record(actor="agent", tool=name, args=tool_args, ok=False, summary=str(exc), started=started)
            raise ToolFailed(str(exc)) from None
        self.journal.success(name, tool_args, result, started)
        return result


def _toolset(specs: list[ToolSpec], journal: Journal) -> _JournaledToolset:
    inner = FunctionToolset(sequential=True, max_retries=3, docstring_format="google")
    for item in specs:
        inner.add_function(item.handler, name=item.name, metadata={"cost": item.cost, "risk": item.risk})
    return _JournaledToolset(inner, journal)


def describe_failure(exc: BaseException) -> tuple[RunStatus, str]:
    """Status and a message without provider payloads, which may echo keys or prompts."""
    if isinstance(exc, AgentUnavailable):
        return "agent_unavailable", str(exc)
    if isinstance(exc, KeyboardInterrupt):
        return "failed", say("Stopped by the user", "Остановлено пользователем")
    if isinstance(exc, (TimeoutError, RunTimedOut)):
        return "timed_out", say("The time of the run is over", "Время запуска вышло")
    if isinstance(exc, UsageLimitExceeded):
        return "budget_exhausted", say("The budget of steps or tokens ran out before the agent finished", "Бюджет шагов или токенов исчерпан раньше, чем агент закончил")
    if isinstance(exc, ModelHTTPError):
        hint = {
            401: say("the key was not accepted", "ключ не принят"), 403: say("no access", "нет доступа"),
            404: say("the model was not found", "модель не найдена"), 429: say("the request limit is reached", "превышен лимит запросов"),
        }.get(exc.status_code, say("provider failure", "сбой провайдера"))
        return "agent_unavailable", say("The LLM provider answered", "Провайдер LLM ответил") + f" HTTP {exc.status_code}: {hint}"
    if isinstance(exc, (ModelAPIError, UserError)):
        return "agent_unavailable", say("The LLM provider is not available", "Провайдер LLM недоступен") + f" ({type(exc).__name__})"
    if isinstance(exc, UnexpectedModelBehavior):
        return "invalid_output", say("The LLM gave no answer that passes the checks", "LLM не дала ответа, который проходит проверку")
    if isinstance(exc, MarketForgeError):
        return "failed", str(exc)
    return "failed", say("Internal error: ", "Внутренняя ошибка: ") + type(exc).__name__


class AgentOrchestrator:
    def __init__(self, db_path: str | Path, connector_factory: ConnectorFactory, settings: AgentSettings | None = None, *, model: Any = None, on_step: StepListener | None = None) -> None:
        self.db_path = Path(db_path)
        self.connector_factory = connector_factory
        self.settings = settings or AgentSettings.from_env()
        self.state = AgentState(db_path)
        self.state.close_stale_runs(self._lock_ttl)
        self.on_step = on_step
        self._model = model  # injected in tests; otherwise built from settings

    @property
    def _lock_ttl(self) -> float:
        return self.settings.timeout_seconds + 120

    # ---- public operations ----

    def toolbox(self) -> MarketToolbox:
        """The same read functions the agent and MCP use. For screens: get_watchlist, get_changes, get_price_history..."""
        return self._box(RunSession("run:screen"))

    def research(self, goal: str, *, trigger: str = "manual") -> AgentRun:
        """Discovery: the agent searches, reads, judges and proposes a watchlist. A human confirms it."""
        run, box, journal = self._start("research", goal, trigger)
        try:
            box.get_business_profile()
            agent = self._agent(run, box, journal, "research", ResearchOutcome)

            @agent.output_validator
            def check(outcome: ResearchOutcome) -> ResearchOutcome:
                session = box.session
                if session.searches < min(MIN_SEARCHES, self.settings.max_searches):
                    raise ModelRetry(say("Make at least one more search with a different query, then finish", "Сделай хотя бы ещё один поиск с другим запросом, потом заканчивай"))
                if outcome.enough_candidates and session.proposal_id is None:
                    raise ModelRetry(say("enough_candidates=true, but there is no proposal: call propose_watchlist or set false", "enough_candidates=true, но предложения нет: вызови propose_watchlist или поставь false"))
                bad = ungrounded_numbers([outcome.summary], session.numbers)
                if bad:
                    raise ModelRetry(say(f"No tool returned these numbers: {', '.join(bad)}. Remove them from summary", f"Этих чисел не возвращал ни один инструмент: {', '.join(bad)}. Убери их из summary"))
                return outcome

            outcome = self._loop(run, agent, journal, say(f"Goal of the user: {goal}\nFind competitors to watch and propose a watchlist.", f"Цель пользователя: {goal}\nНайди конкурентов для наблюдения и предложи watchlist."), self.settings.timeout_seconds)
            run.proposal_id = box.session.proposal_id
            run.summary = outcome.summary
            run.limitations = [outcome.stop_reason, *outcome.unknowns, *([say("Question to you: ", "Вопрос к пользователю: ") + outcome.question_to_user] if outcome.question_to_user else [])]
            return self._finish(run, "needs_confirmation" if run.proposal_id else "insufficient_data")
        except (Exception, KeyboardInterrupt) as exc:
            # A proposal made before the failure is still the agent's own validated work.
            run.proposal_id = box.session.proposal_id
            return self._fail(run, exc)

    def monitor(self, question: str, *, trigger: str = "manual") -> AgentRun:
        """Observe the watchlist, then let the agent explain what changed. Same code for manual and scheduled runs."""
        run, box, journal = self._start("monitor", question, trigger)
        if not self.state.acquire_lock(MONITOR_LOCK, run.id, self._lock_ttl):
            run.error = say("Another run is still going", "Другой запуск ещё идёт")
            return self._finish(run, "skipped_locked")
        deadline = time.monotonic() + self.settings.timeout_seconds
        try:
            box.get_business_profile()
            scan = self._collect(box, journal, deadline)
            run.limitations = list(scan.limitations)
            if not scan.snapshot.observations:
                run.summary = say("No source answered. There was no analysis.", "Ни один источник не ответил. Анализ не выполнялся.")
                return self._finish(run, "insufficient_data")
            # From here on the snapshot is stored: an LLM outage never costs market history.
            run.snapshot_id = scan.snapshot.id
            with box._repo() as repo:
                history = [item.id for item in repo.list_snapshots() if item.data_mode == scan.snapshot.data_mode]
            if len(history) == 1:
                self.state.mark_reviewed(scan.snapshot.id)  # the baseline has nothing to explain
            agent = self._agent(run, box, journal, "monitor", AnalysisDraft)
            compared = False

            @agent.output_validator
            def check(draft: AnalysisDraft) -> AnalysisDraft:
                nonlocal compared
                compared = compared or any(step.tool == "get_changes" and step.ok for step in self.state.list_steps(run.id))
                if not compared:
                    raise ModelRetry(say("Call get_changes first: without it nobody knows what changed", "Сначала вызови get_changes: без него неизвестно, что изменилось"))
                try:
                    box.check_draft(draft)
                except InvalidInput as exc:
                    raise ModelRetry(str(exc)) from None
                return draft

            count = len(scan.snapshot.observations)
            prompt = say(
                f"Question of the user: {question}\nA fresh market snapshot is already taken ({count} observations). Find out what changed, why it may have happened and what it means for the business.",
                f"Вопрос пользователя: {question}\nСвежий срез рынка уже снят ({count} наблюдений). Разберись, что изменилось, почему это возможно и что это значит для бизнеса.",
            )
            if scan.limitations:
                prompt += say("\nLimits of the snapshot: ", "\nОграничения среза: ") + " ".join(scan.limitations)
            draft = self._loop(run, agent, journal, prompt, deadline - time.monotonic())
            run.summary = draft.title
            try:
                run.analysis_id = box.store_analysis(draft, question=question, provider=run.provider or "unknown").id
            except NoData:
                run.limitations += draft.unknowns
            self.state.mark_reviewed(scan.snapshot.id)
            return self._finish(run, "completed" if draft.enough_evidence and run.analysis_id else "insufficient_data")
        except (Exception, KeyboardInterrupt) as exc:
            return self._fail(run, exc)
        finally:
            self.state.release_lock(MONITOR_LOCK, run.id)

    def confirm(self, proposal_id: str, *, keep: list[str] | None = None) -> Watchlist:
        """Human decision. Deliberately not a tool: neither the agent nor an MCP client can call it."""
        proposal = self.state.get_proposal(proposal_id)
        if proposal.status != "pending":
            raise InvalidInput(say("The proposal is already decided: ", "Предложение уже обработано: ") + proposal.status)
        chosen = proposal.candidate_ids if keep is None else list(dict.fromkeys(keep))
        extra = set(chosen) - set(proposal.candidate_ids)
        if not chosen or extra:
            raise InvalidInput(say("Choose candidates from the proposal; not in it: ", "Выбери кандидатов из предложения; лишние: ") + (", ".join(sorted(extra)) or say("the list is empty", "список пуст")))
        started = time.monotonic()
        box = self._box(RunSession(proposal.run_id))
        with box._repo() as repo:
            repo.save_watchlist(chosen)
        self.state.save_proposal(proposal.model_copy(update={"status": "confirmed", "decided_at": now_utc()}))
        self._decided(proposal.run_id, box, "confirm_watchlist", {"candidate_ids": chosen}, say(f"a human confirmed {len(chosen)} of {len(proposal.candidate_ids)}", f"человек подтвердил {len(chosen)} из {len(proposal.candidate_ids)}"), started)
        return box.get_watchlist()

    def reject(self, proposal_id: str) -> None:
        proposal = self.state.get_proposal(proposal_id)
        if proposal.status != "pending":
            raise InvalidInput(say("The proposal is already decided: ", "Предложение уже обработано: ") + proposal.status)
        self.state.save_proposal(proposal.model_copy(update={"status": "rejected", "decided_at": now_utc()}))
        self._decided(proposal.run_id, self._box(RunSession(proposal.run_id)), "reject_watchlist", {}, say("a human rejected the proposal", "человек отклонил предложение"), time.monotonic())

    # ---- internals ----

    def _box(self, session: RunSession) -> MarketToolbox:
        return MarketToolbox(self.db_path, self.connector_factory, session, state=self.state)

    def _decided(self, run_id: str, box: MarketToolbox, tool: str, args: dict, summary: str, started: float) -> None:
        Journal(self.state, box.session, self.on_step).record(actor="human", tool=tool, args=args, ok=True, summary=summary, started=started)
        try:
            run = self.state.get_run(run_id)
        except NotFound:
            return
        if run.status == "needs_confirmation":
            self.state.save_run(run.model_copy(update={"status": "completed"}))

    def _start(self, kind: RunKind, goal: str, trigger: str) -> tuple[AgentRun, MarketToolbox, Journal]:
        session = RunSession(new_id("run"), max_searches=self.settings.max_searches, max_pages=self.settings.max_pages)
        box = self._box(session)
        with box._repo() as repo:
            mode = self.connector_factory(repo).data_mode
        run = AgentRun(id=session.run_id, kind=kind, trigger=trigger, status="running", goal=goal, data_mode=mode, started_at=now_utc())
        return self.state.save_run(run), box, Journal(self.state, session, self.on_step)

    def _collect(self, box: MarketToolbox, journal: Journal, deadline: float) -> ScanResult:
        """Deterministic observation step with retries for a temporary source outage."""
        for attempt in range(self.settings.scan_retries + 1):
            started = time.monotonic()
            with box._repo() as repo:
                result = run_market_scan(repo, self.connector_factory(repo))
            journal.success("run_market_scan", {"attempt": attempt + 1}, result, started, actor="system")
            delay = self.settings.retry_delay_seconds * 2 ** attempt
            if result.snapshot.observations or time.monotonic() + delay >= deadline:
                break
            if attempt < self.settings.scan_retries:
                time.sleep(delay)
        return result

    def _agent(self, run: AgentRun, box: MarketToolbox, journal: Journal, phase: str, output_type: type) -> Agent:
        model = self._model if self._model is not None else build_model(self.settings)
        # Ollama and other compatible endpoints report "openai"; the configured name is the honest one.
        run.provider = self.settings.model if self._model is None else f"{model.system}:{model.model_name}"
        self.state.save_run(run)
        specs = [item for item in tool_registry(box) if phase in item.used_by]
        now = say("looking for competitors", "поиск конкурентов") if phase == "research" else say("analysis of changes", "анализ изменений")
        instructions = f"{load_skill()}\n\n" + say(
            f"Now: {now}. Write every text for the user in this language: {self.settings.language}. When there is enough data, hand in the result with the result tool at once: plain text is not accepted, and there is no need to collect the same data again.",
            f"Сейчас: {now}. Язык всех текстов для пользователя: {self.settings.language}. Когда данных достаточно, сразу сдай итог вызовом инструмента с результатом: обычный текст не принимается, повторно собирать те же данные не нужно.",
        )
        return Agent(model, output_type=output_type, instructions=instructions, toolsets=[_toolset(specs, journal)], retries=4)

    def _loop(self, run: AgentRun, agent: Agent, journal: Journal, prompt: str, seconds: float) -> Any:
        limits = UsageLimits(request_limit=self.settings.max_llm_requests, tool_calls_limit=self.settings.max_tool_calls, total_tokens_limit=self.settings.max_total_tokens)
        usage = RunUsage()

        async def go():
            return await asyncio.wait_for(agent.run(prompt, usage_limits=limits, usage=usage), timeout=max(seconds, 0.01))

        messages: list[Any] = []
        try:
            with capture_run_messages() as messages:
                return asyncio.run(go()).output
        finally:
            _journal_rejected_answers(journal, messages)
            run.llm_requests, run.tool_calls, run.total_tokens = usage.requests, usage.tool_calls, usage.total_tokens

    def _finish(self, run: AgentRun, status: RunStatus) -> AgentRun:
        run.status, run.finished_at = status, now_utc()
        return self.state.save_run(run)

    def _fail(self, run: AgentRun, exc: BaseException) -> AgentRun:
        status, message = ("insufficient_data", str(exc)) if isinstance(exc, NoData) else describe_failure(exc)
        run.error = message
        run.summary = say("The agent did not finish the analysis.", "Агентный анализ не выполнен.") + (say(" The market snapshot is saved.", " Срез рынка сохранён.") if run.snapshot_id else "")
        self._finish(run, status)
        if isinstance(exc, KeyboardInterrupt):
            raise exc                         # the run is closed in the journal; what to do next is up to the caller
        return run
