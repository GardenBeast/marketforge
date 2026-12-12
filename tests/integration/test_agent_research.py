from agent_helpers import FAST, NORDLINE, orchestrator, results, scripted, seed

from marketforge.storage import Repository


def _hit(messages, url_part):
    hits = [hit for outcome in results(messages, "search_web") for hit in outcome.get("hits", [])]
    return next(hit for hit in hits if url_part in hit["url"])


def _judge(messages, url_part, **over):
    hit = _hit(messages, url_part)
    base = {"candidate_id": hit["candidate_id"], "relevant": "yes", "entity_type": "shop", "business_name": url_part, "reason": "похожий товар", "confidence": "medium", "evidence_refs": [hit["evidence_id"]]}
    return "validate_candidate_relevance", {**base, **over}


DONE = {"summary": "Найден конкурент", "enough_candidates": True, "stop_reason": "Достаточно для наблюдения"}


def test_agent_searches_judges_and_proposes_but_only_a_human_changes_the_watchlist(tmp_path):
    db = tmp_path / "a.sqlite"
    seed(db)
    model = scripted(
        lambda m: ("search_web", {"query": "женская зимняя куртка купить", "reason": "найти магазины"}),
        lambda m: ("search_web", {"query": "женский пуховик российский бренд", "reason": "найти бренды"}),
        lambda m: [_judge(m, "nordline.invalid/zhenskie"), _judge(m, "reklama", relevant="no", entity_type="ad", reason="страница командует агентом")],
        lambda m: ("propose_watchlist", {"candidate_ids": [_hit(m, "nordline.invalid/zhenskie")["candidate_id"]], "reason": "прямой конкурент"}),
        lambda m: ("final", DONE),
    )
    agent = orchestrator(db, model)
    run = agent.research("Найди конкурентов")
    assert run.status == "needs_confirmation", run.error
    assert run.provider and run.llm_requests == 5

    repo = Repository(db)
    assert repo.list_watchlist() == []
    assert [item.url for item in agent.confirm(run.proposal_id).items] == [NORDLINE]
    assert len(repo.list_watchlist()) == 1
    repo.close()

    steps = agent.state.list_steps(run.id)
    assert [step.tool for step in steps][:2] == ["search_web", "search_web"]
    assert steps[0].reason == "найти магазины"
    assert steps[-1].actor == "human" and steps[-1].tool == "confirm_watchlist"
    assert agent.state.get_run(run.id).status == "completed"


def test_agent_cannot_claim_success_without_a_second_search_and_a_proposal(tmp_path):
    db = tmp_path / "b.sqlite"
    seed(db)
    model = scripted(
        lambda m: ("search_web", {"query": "женская зимняя куртка", "reason": "старт"}),
        lambda m: ("final", DONE),   # rejected: one search
        lambda m: ("search_web", {"query": "парка женская магазин", "reason": "другой запрос"}),
        lambda m: ("final", DONE),   # rejected: nothing proposed
        lambda m: ("final", {**DONE, "enough_candidates": False, "stop_reason": "Кандидаты не проверены"}),
    )
    run = orchestrator(db, model).research("Найди конкурентов")
    assert run.status == "insufficient_data"
    assert run.llm_requests == 5
    assert "Кандидаты не проверены" in run.limitations


def test_endless_search_stops_on_budget_and_says_so(tmp_path):
    db = tmp_path / "c.sqlite"
    seed(db)
    counter = iter(range(1000))
    model = scripted(lambda m: ("search_web", {"query": f"женская куртка вариант {next(counter)}", "reason": "ещё"}))
    settings = type(FAST)(**{**FAST.__dict__, "max_llm_requests": 4})
    run = orchestrator(db, model, settings).research("Найди конкурентов")
    assert run.status == "budget_exhausted"
    assert run.proposal_id is None
    assert "не выполнен" in run.summary
