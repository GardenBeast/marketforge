import json
import threading
import time
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from agent_helpers import NORDLINE, VELORA, analysis_moves, orchestrator, scripted, seed, synthetic_factory
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.models.function import FunctionModel

from marketforge.agent import AgentSettings
from marketforge.agent.orchestrator import MONITOR_LOCK, summarize
from marketforge.agent.state import AgentState, now_utc
from marketforge.domain import SourceError
from marketforge.domain.agent_models import AgentRun, AnalysisDraft, PriceScenarioInput
from marketforge.scheduler import check_job, run_job
from marketforge.storage import Repository


def _analyses(db):
    repo = Repository(db)
    try:
        return repo.list_analyses()
    finally:
        repo.close()


def _snapshots(db):
    repo = Repository(db)
    try:
        return repo.list_snapshots()
    finally:
        repo.close()


def test_second_scheduled_run_compares_with_the_first_and_notifies(tmp_path):
    db = tmp_path / "a.sqlite"
    seed(db, watch=(NORDLINE, VELORA))
    first = run_job(orchestrator(db, scripted(*analysis_moves())))
    assert first.status == "completed", first.error
    second = run_job(orchestrator(db, scripted(*analysis_moves())), reports_dir=tmp_path / "reports")
    assert second.status == "completed", second.error
    assert len(_snapshots(db)) == 2
    latest = _analyses(db)[0]
    assert latest.run_mode == "agent" and latest.run_id == second.id
    assert latest.data_mode == "synthetic"
    assert "6990.0 → 5940.0 (-15.02%)" in latest.facts[0]
    agent = orchestrator(db)
    assert [item.level for item in agent.state.list_notifications()] == ["change", "info"]
    assert "СИНТЕТИЧЕСКИЕ" in agent.state.list_notifications()[0].text
    report = next((tmp_path / "reports").glob("*.md")).read_text(encoding="utf-8")
    assert "## Гипотезы" in report and second.id in report


@pytest.mark.parametrize("status_code", [401, 429, 503])
def test_llm_outage_keeps_the_snapshot_but_never_fakes_an_analysis(tmp_path, status_code):
    db = tmp_path / "b.sqlite"
    seed(db, watch=(NORDLINE,))

    def broken(messages, info):
        raise ModelHTTPError(status_code=status_code, model_name="m", body={"error": "bad key sk-secret-123"})

    agent = orchestrator(db, FunctionModel(broken))
    run = run_job(agent)
    assert run.status == "agent_unavailable"
    assert run.analysis_id is None and _analyses(db) == []
    assert len(_snapshots(db)) == 1 and run.snapshot_id
    assert "не выполнен" in run.summary
    note = agent.state.list_notifications()[0]
    assert note.level == "error"
    assert "sk-secret" not in run.model_dump_json() + note.text


def test_missing_llm_configuration_is_reported_not_replaced(tmp_path):
    db = tmp_path / "c.sqlite"
    seed(db, watch=(NORDLINE,))
    run = orchestrator(db, None).monitor("Что изменилось?")
    assert run.status == "agent_unavailable"
    assert "MARKETFORGE_MODEL" in run.error
    assert _analyses(db) == []


def test_invented_number_is_sent_back_and_the_run_fails_if_it_stays(tmp_path):
    db = tmp_path / "d.sqlite"
    seed(db, watch=(NORDLINE,))
    run_job(orchestrator(db, scripted(*analysis_moves())))

    invented = analysis_moves(fact=lambda change: "Продажи конкурента выросли на 37%.")
    run = orchestrator(db, scripted(*invented)).monitor("Что изменилось?")
    assert run.status == "invalid_output"
    assert run.analysis_id is None and len(_analyses(db)) == 1
    rejected = [step for step in AgentState(db).list_steps(run.id) if step.tool == "check_answer"]
    assert rejected and not rejected[0].ok and "37" in rejected[0].result_summary

    moves = [*analysis_moves(fact=lambda change: "Продажи выросли на 37%."), analysis_moves()[1]]
    fixed = orchestrator(db, scripted(*moves)).monitor("Что изменилось?")
    assert fixed.status == "completed", fixed.error


def test_analysis_without_get_changes_is_rejected(tmp_path):
    db = tmp_path / "e.sqlite"
    seed(db, watch=(NORDLINE,))
    final = {"title": "x", "enough_evidence": False, "significant_change": False, "facts": [], "recommendation": "x", "next_actions": [{"action": "a", "condition": "c"}], "unknowns": ["u"]}
    run = orchestrator(db, scripted(lambda m: ("final", final))).monitor("Что изменилось?")
    assert run.status == "invalid_output"
    assert any("get_changes" in step.result_summary for step in AgentState(db).list_steps(run.id))

    broken = orchestrator(db, scripted(lambda m: ("final", {**final, "unknowns": [], "title": "secret draft"}))).monitor("Что изменилось?")
    steps = [step.result_summary for step in AgentState(db).list_steps(broken.id) if step.tool == "check_answer"]
    assert any("unknowns" in text for text in steps) and not any("secret draft" in text for text in steps)


def test_only_one_monitoring_run_at_a_time_and_a_dead_lock_expires(tmp_path):
    db = tmp_path / "f.sqlite"
    seed(db, watch=(NORDLINE,))
    agent = orchestrator(db, scripted(*analysis_moves()))
    assert agent.state.acquire_lock(MONITOR_LOCK, "other", ttl_seconds=60)
    assert run_job(agent).status == "skipped_locked"
    assert _snapshots(db) == [] and agent.state.list_notifications() == []
    agent.state.release_lock(MONITOR_LOCK, "other")
    assert agent.state.acquire_lock(MONITOR_LOCK, "crashed", ttl_seconds=-1)
    assert run_job(agent).status == "completed"
    assert agent.state.acquire_lock(MONITOR_LOCK, "next", ttl_seconds=1), "the lock must be released after a run"


def test_temporary_source_outage_is_retried(tmp_path):
    db = tmp_path / "g.sqlite"
    seed(db, watch=(NORDLINE,))
    calls = {"n": 0}

    def flaky(repo):
        source = synthetic_factory(repo)
        real = source.fetch_candidate

        def fetch(candidate):
            calls["n"] += 1
            if calls["n"] == 1:
                raise SourceError("HTTP 503")
            return real(candidate)

        source.fetch_candidate = fetch
        return source

    agent = orchestrator(db, scripted(*analysis_moves()), factory=flaky)
    assert agent.monitor("Что изменилось?").status == "completed"
    assert calls["n"] == 2 and len(_snapshots(db)) == 1


def test_dead_source_stops_before_the_llm(tmp_path):
    db = tmp_path / "h.sqlite"
    seed(db, watch=(NORDLINE,))

    def dead(repo):
        source = synthetic_factory(repo)

        def fetch(candidate):
            raise SourceError("HTTP 403")

        source.fetch_candidate = fetch
        return source

    run = orchestrator(db, scripted(*analysis_moves()), factory=dead).monitor("Что изменилось?")
    assert run.status == "insufficient_data"
    assert run.llm_requests == 0 and _snapshots(db) == []
    assert any("HTTP 403" in item for item in run.limitations)


def test_slow_llm_is_cut_by_the_timeout(tmp_path):
    db = tmp_path / "i.sqlite"
    seed(db, watch=(NORDLINE,))

    async def slow(messages, info):
        import asyncio

        await asyncio.sleep(30)

    started = time.monotonic()
    settings = AgentSettings(timeout_seconds=1, scan_retries=0)
    run = orchestrator(db, FunctionModel(slow), settings).monitor("Что изменилось?")
    assert run.status == "timed_out"
    assert time.monotonic() - started < 10


def test_dry_run_reports_readiness_without_touching_history(tmp_path):
    db = tmp_path / "j.sqlite"
    seed(db)
    check = check_job(orchestrator(db))
    assert not check.ready
    assert any("watchlist: 0" in line for line in check.lines)
    seed(db, watch=(NORDLINE,))
    assert check_job(orchestrator(db, settings=AgentSettings(model="ollama:any"))).ready
    assert _snapshots(db) == [] and orchestrator(db).state.list_runs() == []


def test_change_seen_during_an_llm_outage_is_explained_by_the_next_run(tmp_path):
    """The price drop lands in a snapshot nobody analysed; the next run must still report it."""
    db = tmp_path / "k.sqlite"
    seed(db, watch=(NORDLINE,))
    assert run_job(orchestrator(db, scripted(*analysis_moves()))).status == "completed"

    def broken(messages, info):
        raise ModelHTTPError(status_code=503, model_name="m")

    assert run_job(orchestrator(db, FunctionModel(broken))).status == "agent_unavailable"
    run = run_job(orchestrator(db, scripted(*analysis_moves())))
    assert run.status == "completed", run.error
    assert "6990.0 → 5940.0" in _analyses(db)[0].facts[0]
    assert any("без разбора" in item for item in orchestrator(db).toolbox().get_changes().limitations)

    # Once explained, the same drop is not reported again.
    again = run_job(orchestrator(db, scripted(*analysis_moves())))
    assert orchestrator(db).toolbox().get_changes().changes == [], again.error


def test_outage_on_the_very_first_run_keeps_that_snapshot_as_the_baseline(tmp_path):
    db = tmp_path / "l.sqlite"
    seed(db, watch=(NORDLINE,))
    for _ in range(2):
        assert orchestrator(db, None).monitor("Что изменилось?").status == "agent_unavailable"
    run = run_job(orchestrator(db, scripted(*analysis_moves())))
    assert run.status == "completed", run.error
    assert "6990.0 → 5940.0" in _analyses(db)[0].facts[0]


def test_run_of_a_killed_process_does_not_stay_running(tmp_path):
    db = tmp_path / "m.sqlite"
    seed(db, watch=(NORDLINE,))
    state = orchestrator(db).state
    fresh = AgentRun(id="run:fresh", kind="monitor", trigger="manual", status="running", goal="q", data_mode="synthetic", started_at=now_utc())
    state.save_run(fresh)
    state.save_run(fresh.model_copy(update={"id": "run:dead", "started_at": now_utc() - timedelta(hours=2)}))
    state = orchestrator(db).state
    assert state.get_run("run:fresh").status == "running"
    dead = state.get_run("run:dead")
    assert dead.status == "failed" and "прерван" in dead.error and dead.finished_at


def test_empty_facts_are_sent_back_with_an_example_of_what_to_add(tmp_path):
    db = tmp_path / "facts.sqlite"
    seed(db, watch=(NORDLINE,))
    baseline, final = analysis_moves()

    def without_facts(messages):
        name, draft = final(messages)
        return name, {**draft, "facts": []}

    run = orchestrator(db, scripted(baseline, without_facts, final)).monitor("Что изменилось?")
    assert run.status == "completed", run.error
    refused = [step.result_summary for step in AgentState(db).list_steps(run.id) if step.tool == "check_answer"]
    assert len(refused) == 1 and "evidence_refs" in refused[0]
    assert "facts" in AnalysisDraft.model_json_schema()["required"]


def test_invented_competitor_and_all_wrong_numbers_are_reported_together(tmp_path):
    db = tmp_path / "names.sqlite"
    seed(db, watch=(NORDLINE,))
    baseline, final = analysis_moves()

    def invented(messages):
        name, draft = final(messages)
        refs = draft["facts"][0]["evidence_refs"]
        texts = ("У Ullrich цена не изменилась.", "Nordline получил 777 отзывов.", "Ещё у Nordline 888 заказов.")
        return name, {**draft, "facts": [{"text": text, "evidence_refs": refs} for text in texts]}

    run = orchestrator(db, scripted(baseline, invented, final)).monitor("Что изменилось?")
    assert run.status == "completed", run.error
    (refused,) = [step.result_summary for step in AgentState(db).list_steps(run.id) if step.tool == "check_answer"]
    assert all(part in refused for part in ("Ullrich", "777", "888")) and "имён" in refused
    assert "Ullrich" not in " ".join(_analyses(db)[0].facts)


def test_invented_number_in_the_title_is_rejected(tmp_path):
    db = tmp_path / "n.sqlite"
    seed(db, watch=(NORDLINE,))
    baseline, final = analysis_moves()

    def titled(messages):
        name, draft = final(messages)
        return name, {**draft, "title": "Рынок вырос на 48%"}

    assert orchestrator(db, scripted(baseline, titled)).monitor("Что изменилось?").status == "invalid_output"


class _StrictServer(BaseHTTPRequestHandler):
    """An OpenAI-compatible server with a Qwen-like template: one system message, at the start only."""

    requests: list[dict] = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.requests.append(body)
        late = [item for item in body["messages"][1:] if item["role"] in ("system", "developer")]
        answer = {"error": {"message": "System message must be at the beginning."}} if late else {
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            "id": "1", "object": "chat.completion", "created": 1, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "просто текст вместо итога"}}],
        }
        data = json.dumps(answer).encode()
        self.send_response(500 if late else 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        return None


def test_retry_works_on_servers_that_allow_one_system_message(tmp_path):
    db = tmp_path / "o.sqlite"
    seed(db, watch=(NORDLINE,))
    _StrictServer.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _StrictServer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        settings = AgentSettings(model="ollama:strict", base_url=f"http://127.0.0.1:{server.server_port}/v1", scan_retries=0, timeout_seconds=30)
        run = orchestrator(db, None, settings).monitor("Что изменилось?")
    finally:
        server.shutdown()
        server.server_close()
    assert run.status == "invalid_output", run.error
    assert len(_StrictServer.requests) > 1


def test_journal_is_readable_for_a_person(tmp_path):
    db = tmp_path / "p.sqlite"
    seed(db, watch=(NORDLINE, VELORA))
    box = orchestrator(db).toolbox()
    run_job(orchestrator(db, scripted(*analysis_moves())))
    entity = box.get_watchlist().items[0].entity_id
    refs = [item.evidence_id for item in box.get_price_history(entity).points]
    calls = {
        "get_business_profile": {}, "get_watchlist": {}, "list_candidates": {}, "get_price_history": {"entity_id": entity},
        "calculate_business_impact": {}, "get_evidence": {"evidence_ids": refs}, "run_market_scan": {"reason": "r"},
        "calculate_price_scenarios": {"scenarios": [PriceScenarioInput(label="как у Nordline", price=5940)]},
    }
    for name, args in calls.items():
        line = summarize(name, getattr(box, name)(**args).model_dump(mode="json"))
        assert line and "{" not in line, (name, line)
    assert "маржа 47.81%" in line
