"""The installed `marketforge` command: English screens, Ctrl+C, switching providers. Only the model is scripted."""

import asyncio
import os
import re
import signal
from io import StringIO

import pytest
from agent_helpers import FAST, NORDLINE, VELORA, orchestrator, results, scripted, seed, synthetic_factory
from pydantic_ai.models.function import FunctionModel

from marketforge.agent import AgentOrchestrator, AgentSettings
from marketforge.agent.demo import demo_profile
from marketforge.agent.providers import Check, connect
from marketforge.agent.state import AgentState
from marketforge.storage import Repository
from marketforge.terminal import TerminalWorkspace


@pytest.fixture
def checked(monkeypatch):
    """Connections the interface checked, without network."""
    seen = []

    def check(connection):
        seen.append((connection.url, connection.key))
        return Check(True, "ready", f"{connection.provider.id} ready", ("model-a", "model-b"))

    monkeypatch.setattr("marketforge.terminal.check_connection", check)
    return seen


def workspace(db, *, keys=(), factory=None, stdin=""):
    replies = iter(keys)
    return TerminalWorkspace(source="simulated", db_path=db, stdin=StringIO(stdin), stdout=StringIO(), secret_reader=lambda _: next(replies), orchestrator_factory=factory)


def shown(ui):
    return ui.stdout.getvalue()


def _hit(messages, part):
    return next(hit for found in results(messages, "search_web") for hit in found.get("hits", []) if part in hit["url"])


def _judge(messages, part):
    hit = _hit(messages, part)
    return "validate_candidate_relevance", {
        "candidate_id": hit["candidate_id"], "relevant": "yes", "entity_type": "shop", "business_name": part, "reason": "similar product",
        "confidence": "medium", "evidence_refs": [hit["evidence_id"]],
    }


def _english_analysis(messages):
    changes = results(messages, "get_changes")[-1]["changes"]
    if not changes:
        refs = results(messages, "calculate_business_impact")[-1]["evidence_refs"]
        facts, recommendation = [{"text": "The first snapshot is saved.", "evidence_refs": refs}], "Observe again."
    else:
        top = changes[0]
        # Written the way an English model writes: a comma separates thousands.
        facts = [{"text": f"{top['entity_name']} cut its price from {top['before']:,.0f} ₽ to {top['after']:,.0f} ₽.", "evidence_refs": top["evidence_refs"]}]
        recommendation = "Keep the price until the sale ends."
    return "final", {
        "title": "Market check", "enough_evidence": True, "significant_change": bool(changes), "facts": facts, "recommendation": recommendation,
        "next_actions": [{"action": "take one more snapshot", "condition": "a day has passed"}], "unknowns": ["Sales of the competitor."],
    }


def test_the_whole_cycle_is_in_english_and_finds_the_price_cut(tmp_path, monkeypatch):
    monkeypatch.setenv("MARKETFORGE_LANGUAGE", "English")
    db = tmp_path / "market.sqlite"

    def factory(source, path, on_step):
        repo = Repository(path)
        watching = bool(repo.list_watchlist())
        repo.close()
        research = scripted(
            lambda m: ("search_web", {"query": "women's winter jacket buy", "reason": "find shops"}),
            lambda m: ("search_web", {"query": "down jacket brand", "reason": "find brands"}),
            lambda m: ("read_page", {"url": "https://super-kurtki-reklama.invalid/", "reason": "check the ad"}),
            lambda m: [_judge(m, "nordline.invalid/zhenskie"), _judge(m, "velora.invalid/puh")],
            lambda m: ("propose_watchlist", {"candidate_ids": [_hit(m, "nordline.invalid/zhenskie")["candidate_id"], _hit(m, "velora.invalid/puh")["candidate_id"]], "reason": "direct competitors"}),
            lambda m: ("final", {"summary": "Two competitors found", "enough_candidates": True, "stop_reason": "Enough to start"}),
        )
        monitor = scripted(lambda m: [("get_changes", {}), ("calculate_business_impact", {})], _english_analysis)
        return AgentOrchestrator(path, synthetic_factory, FAST, model=monitor if watching else research, on_step=on_step)

    ui = workspace(db, factory=factory)
    ui.render_startup()
    repo = Repository(db)
    repo.save_business_profile(demo_profile())
    repo.close()
    ui.render_startup()
    for command in ("/help", "/nonsense", "/runs", "/watchlist", "/research"):
        ui.handle(command)
    ui.handle(re.findall(r"/confirm proposal:\w+", shown(ui))[-1])
    for command in ("/watchlist", "/monitor", "/monitor", "/runs", "/model", "/source live", "/confirm proposal:none"):
        ui.handle(command)
    text = " ".join(shown(ui).split())                # long lines are wrapped to the width of the terminal
    assert "6,990 ₽ to 5,940 ₽" in text and "(-15.02%)" in text
    assert "a human confirmed 2 of 2" in text
    assert re.findall("[А-Яа-яЁё]+", text) == []


def test_invented_number_is_refused_in_english_too(tmp_path, monkeypatch):
    monkeypatch.setenv("MARKETFORGE_LANGUAGE", "English")
    db = tmp_path / "market.sqlite"
    seed(db, watch=(NORDLINE, VELORA))

    def invented(messages):
        kind, answer = _english_analysis(messages)
        refs = answer["facts"][0]["evidence_refs"]
        return kind, {**answer, "facts": [{"text": "The competitor sold 6,991 jackets.", "evidence_refs": refs}]}

    run = orchestrator(db, scripted(lambda m: [("get_changes", {}), ("calculate_business_impact", {})], invented)).monitor("What changed?")
    assert run.status == "invalid_output"
    assert any("6,991" in step.result_summary for step in AgentState(db).list_steps(run.id) if step.tool == "check_answer")


@pytest.mark.parametrize("command", ["/research", "/monitor"])
def test_ctrl_c_stops_the_run_and_keeps_the_program(tmp_path, command):
    db = tmp_path / "market.sqlite"
    seed(db, watch=(NORDLINE,))

    async def press_ctrl_c(messages, info):
        os.kill(os.getpid(), signal.SIGINT) if os.name != "nt" else signal.raise_signal(signal.SIGINT)
        await asyncio.sleep(20)

    ui = workspace(db, factory=lambda source, path, on_step: AgentOrchestrator(path, synthetic_factory, FAST, model=FunctionModel(press_ctrl_c), on_step=on_step))
    ui.handle(command)
    assert "Остановлено" in shown(ui)
    run = AgentState(db).list_runs(1)[0]
    assert (run.status, run.error) == ("failed", "Остановлено пользователем")
    assert run.finished_at is not None
    # Nothing is left locked: the next run starts at once.
    assert AgentState(db).acquire_lock("monitor", "next", 60)


def test_ctrl_c_in_a_form_returns_to_the_prompt(tmp_path):
    ui = workspace(tmp_path / "market.sqlite")

    def interrupted(*_):
        raise KeyboardInterrupt

    ui.secret_reader = interrupted
    ui.handle("/key")
    ui._ask = interrupted
    ui.handle("/profile")
    assert shown(ui).count("Остановлено") == 2


def current():
    settings = AgentSettings.from_env()
    connection = connect(settings.model, settings.base_url, settings.api_key)
    return connection.url, connection.key


def test_each_provider_keeps_its_own_key_and_switching_back_needs_no_typing(tmp_path, checked):
    ui = workspace(tmp_path / "market.sqlite", keys=("sk-ant-one", "AIza-two"))
    ui.handle("/model anthropic:claude-haiku-5-5")
    assert checked == [] and "/key" in shown(ui)
    ui.handle("/key")
    ui.handle("/model google:gemini-x")
    assert "MARKETFORGE_API_KEY" not in os.environ
    ui.handle("/key")
    assert current() == ("https://generativelanguage.googleapis.com/v1beta", "AIza-two")
    ui.handle("/model anthropic:claude-haiku-5-5")
    assert current() == ("https://api.anthropic.com/v1", "sk-ant-one")
    assert [key for _, key in checked] == ["sk-ant-one", "AIza-two", "sk-ant-one"]
    assert "sk-ant-one" not in shown(ui) and "AIza-two" not in shown(ui)


def test_an_address_can_be_removed_and_never_receives_another_key(tmp_path, checked):
    ui = workspace(tmp_path / "market.sqlite", keys=("AIza-two",))
    ui.handle("/model google:gemini-x")
    ui.handle("/key")
    ui.handle("/base-url http://localhost:9999/v1")
    assert "Google Gemini его не использует" in shown(ui)
    assert "MARKETFORGE_BASE_URL" not in os.environ
    ui.handle("/model custom:local http://localhost:9999/v1")
    assert "MARKETFORGE_API_KEY" not in os.environ
    assert all(url != "http://localhost:9999/v1" for url, _ in checked)
    ui.handle("/model ollama:qwen http://localhost:9998/v1")
    ui.handle("/base-url off")
    assert current() == ("http://127.0.0.1:11434/v1", None)
    ui.handle("/model google:gemini-x")
    assert current()[1] == "AIza-two"


def test_key_typed_before_the_model_goes_to_the_first_chosen_provider_only_if_it_fits(tmp_path, checked):
    ui = workspace(tmp_path / "market.sqlite", keys=("sk-ant-one",))
    ui.handle("/key")
    ui.handle("/model google:gemini-x")
    assert "Ключ не отправлен" in shown(ui) and checked == []
    ui.handle("/model anthropic:claude-haiku-5-5")
    assert checked == [("https://api.anthropic.com/v1", "sk-ant-one")]


def test_all_providers_are_accepted_and_models_are_listed(tmp_path, checked, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_x")
    ui = workspace(tmp_path / "market.sqlite")
    ui.handle("/model groq:llama")
    assert current() == ("https://api.groq.com/openai/v1", "gsk_x")
    ui.handle("/model list groq")
    assert "groq:model-b" in shown(ui)
    ui.handle("/model nonsense:x")
    assert "Неизвестный провайдер" in shown(ui)
    assert current()[0] == "https://api.groq.com/openai/v1"


def test_a_command_is_not_repeated_on_the_screen(tmp_path):
    ui = workspace(tmp_path / "market.sqlite")
    ui.handle("/runs")
    assert "/runs" not in shown(ui)                   # a real terminal already shows what the user typed
    piped = workspace(tmp_path / "market.sqlite", stdin="/runs\n/quit\n")
    piped.run()
    assert shown(piped).count("/runs") == 1           # piped input is not echoed by a terminal
