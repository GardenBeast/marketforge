import asyncio
import re

from agent_helpers import NORDLINE, VELORA, analysis_moves, orchestrator, scripted, seed, synthetic_factory
from mcp import Client
from starlette.testclient import TestClient

from marketforge.agent import MarketToolbox, tool_registry
from marketforge.agent.demo import seed_demo
from marketforge.agent.tools import RunSession
from marketforge.mcp import build_server


def call(server, *calls):
    async def go():
        async with Client(server) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            return tools, [await client.call_tool(name, args) for name, args in calls]

    return asyncio.run(go())


def _ready(db):
    seed(db, watch=(NORDLINE, VELORA))
    agent = orchestrator(db, scripted(*analysis_moves()))
    assert agent.monitor("базовый срез").status == "completed"
    assert orchestrator(db, scripted(*analysis_moves())).monitor("что изменилось").status == "completed"


def test_mcp_exposes_the_agents_own_tools_and_returns_the_same_data(tmp_path):
    db = tmp_path / "m.sqlite"
    _ready(db)
    box = MarketToolbox(db, synthetic_factory, RunSession("run:direct"))
    tools, (changes, impact) = call(build_server(db, synthetic_factory), ("get_changes", {}), ("calculate_business_impact", {}))
    registry = tool_registry(box)
    assert set(tools) == {item.name for item in registry if "mcp" in item.used_by}
    assert {item.name for item in registry if item.used_by & {"research", "monitor"}} <= set(tools)
    assert changes.structured_content == box.get_changes().model_dump(mode="json")
    assert impact.structured_content == box.calculate_business_impact().model_dump(mode="json")
    assert all(tool.output_schema for tool in tools.values())
    assert tools["get_changes"].annotations.read_only_hint is True
    assert tools["run_market_scan"].annotations.read_only_hint is False


def test_external_agent_cannot_confirm_a_watchlist(tmp_path):
    db = tmp_path / "n.sqlite"
    seed(db)
    tools, _ = call(build_server(db, synthetic_factory))
    assert not [name for name in tools if "confirm" in name]


def test_expected_errors_reach_the_external_agent_as_text(tmp_path):
    db = tmp_path / "o.sqlite"
    seed(db)
    _, (result,) = call(build_server(db, synthetic_factory), ("run_market_scan", {"reason": "срез"}))
    assert result.is_error and "Watchlist пуст" in result.content[0].text


def test_external_analysis_passes_the_same_checks_and_is_journaled(tmp_path):
    db = tmp_path / "p.sqlite"
    _ready(db)
    server = build_server(db, synthetic_factory)
    refs = MarketToolbox(db, synthetic_factory, RunSession("x")).get_changes().changes[0].evidence_refs

    def draft(text):
        return {"question": "q", "draft": {"title": "t", "enough_evidence": True, "significant_change": True, "facts": [{"text": text, "evidence_refs": refs}], "recommendation": "r", "next_actions": [{"action": "a", "condition": "c"}], "unknowns": ["u"]}}

    _, (unseen, _, invented, good) = call(
        server, ("save_analysis", draft("Цена изменилась.")), ("get_changes", {}),
        ("save_analysis", draft("Продажи выросли на 64%.")), ("save_analysis", draft("Цена упала до 5 940 ₽.")),
    )
    assert unseen.is_error and "не открывались" in unseen.content[0].text
    assert invented.is_error and "64" in invented.content[0].text
    assert not good.is_error and good.structured_content["provider"] == "external-agent"
    run = orchestrator(db).state.get_run(good.structured_content["run_id"])
    assert run.kind == "external" and run.tool_calls == 4


def test_public_read_only_server_has_no_network_or_write_tools(tmp_path):
    db = tmp_path / "q.sqlite"
    _ready(db)
    before = len(orchestrator(db).state.list_runs())
    tools, (changes,) = call(build_server(db, synthetic_factory, read_only=True), ("get_changes", {}))
    assert not {"search_web", "read_page", "run_market_scan", "save_analysis", "propose_watchlist", "validate_candidate_relevance"} & set(tools)
    assert changes.structured_content["changes"]
    assert len(orchestrator(db).state.list_runs()) == before


def test_address_opened_in_a_browser_explains_itself(tmp_path):
    db = tmp_path / "r.sqlite"
    seed(db)
    app = build_server(db, synthetic_factory, read_only=True).streamable_http_app(host="0.0.0.0")
    page = TestClient(app).get("/")
    assert page.status_code == 200
    assert "/mcp" in page.text and "SYNTHETIC" in page.text and "get_changes" in page.text
    assert "search_web" not in page.text


def test_a_real_number_of_another_competitor_is_rejected(tmp_path):
    """Seen in a live run: the agent gave Boreal the price of Velora. The number existed, the fact was false."""
    db = tmp_path / "s.sqlite"
    seed_demo(db)
    box = MarketToolbox(db, synthetic_factory, RunSession("x"))
    entity = {item.name.split(" ")[0]: item.entity_id for item in box.get_watchlist().items}
    ref = {name: box.get_price_history(entity_id).points[-1].evidence_id for name, entity_id in entity.items()}
    both = box.get_changes().changes[0].evidence_refs

    def save(text, refs, group="facts"):
        draft = {"title": "Итог", "enough_evidence": True, "significant_change": True, "facts": [{"text": "Есть наблюдения.", "evidence_refs": refs}], "recommendation": "r", "next_actions": [{"action": "a", "condition": "Если c"}, {"action": "b", "condition": "Чтобы понять d"}, {"action": "e", "condition": "акция закончилась"}], "unknowns": ["u"]}
        return "save_analysis", {"question": "q", "draft": {**draft, group: [{"text": text, "evidence_refs": refs}]}}

    looked = [("get_business_profile", {}), ("get_changes", {}), ("calculate_business_impact", {}), *(("get_price_history", {"entity_id": item}) for item in entity.values())]
    _, results = call(
        build_server(db, synthetic_factory), *looked,
        save("Boreal держит цену 7 490 ₽.", [ref["Boreal"]]),
        save("Boreal держит цену 8 290 ₽, наша цена 6 790 ₽.", [ref["Boreal"]]),
        save("Nordline снизил цену с 6 990 ₽ до 5 940 ₽ (-15,02%), распродажа до 20 декабря.", both),
        save("Velora стоит 7 490 ₽, Boreal 8 290 ₽.", [ref["Velora"], ref["Boreal"]]),
        save("Медиана цен 7 490 ₽, наша маржа 54,34%.", list(ref.values()), "calculations"),
    )
    wrong, *right = results[len(looked):]
    assert wrong.is_error and "7 490" in wrong.content[0].text and "Boreal" in wrong.content[0].text
    assert [item.content[0].text for item in right if item.is_error] == []
    assert right[0].structured_content["next_actions"] == ["a — если c", "b — чтобы понять d", "e — если акция закончилась"]


def test_english_analysis_has_no_russian_labels(tmp_path):
    db = tmp_path / "t.sqlite"
    seed_demo(db)
    refs = MarketToolbox(db, synthetic_factory, RunSession("x")).get_changes().changes[0].evidence_refs
    draft = {
        "title": "Nordline cut its price", "enough_evidence": True, "significant_change": True, "facts": [{"text": "The price fell to 5 940 ₽.", "evidence_refs": refs}],
        "hypotheses": [{"text": "May be a clearance sale.", "confidence": "medium", "evidence_refs": refs, "how_to_check": "look again after the sale"}],
        "recommendation": "Hold the price.", "next_actions": [{"action": "Scan again", "condition": "the sale is over"}], "unknowns": ["Sales"],
    }
    _, (_, saved) = call(build_server(db, synthetic_factory), ("get_changes", {}), ("save_analysis", {"question": "q", "draft": draft}))
    assert not saved.is_error, saved.content
    texts = " ".join([*saved.structured_content["hypotheses"], *saved.structured_content["next_actions"]])
    assert not re.search("[а-яё]", texts, re.I), texts
