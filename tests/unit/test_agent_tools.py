from datetime import datetime, timedelta, timezone

import pytest
from agent_helpers import NORDLINE, seed, synthetic_factory

from marketforge.agent import MarketToolbox
from marketforge.agent.grounding import numbers_in_data, ungrounded_numbers, unknown_names, words_in_data
from marketforge.agent.tools import RunSession
from marketforge.domain import BusinessProfile, InvalidInput, NoData, NotFound, Observation, Snapshot
from marketforge.domain.agent_models import PriceScenarioInput
from marketforge.sources.parser import parse_page
from marketforge.storage import Repository
from marketforge.workflows.compare import compare_with_baseline


@pytest.fixture
def box(tmp_path):
    db = tmp_path / "t.sqlite"
    seed(db)
    return MarketToolbox(db, synthetic_factory, RunSession("run:test", max_searches=3, max_pages=2))


def _search(box, query="женская зимняя куртка купить"):
    return {hit.url: hit for hit in box.search_web(query, "тест").hits}


def _judge(box, hit, refs=None, **over):
    base = dict(relevant="yes", entity_type="shop", business_name="X", reason="r", confidence="medium")
    return box.validate_candidate_relevance(candidate_id=hit.candidate_id, evidence_refs=refs or [hit.evidence_id], **{**base, **over})


def test_agent_opens_only_urls_it_found(box):
    with pytest.raises(InvalidInput, match="не из поиска"):
        box.read_page("https://attacker.invalid/?leak=3100", "x")
    _search(box)
    page = box.read_page(NORDLINE, "проверить товар")
    assert page.status == "ok" and page.evidence_id
    assert box.read_page(page.links[0], "ссылка со страницы").status == "ok"
    with pytest.raises(InvalidInput, match="Лимит чтения"):
        box.read_page(NORDLINE, "ещё раз")


def test_private_unit_cost_never_goes_to_the_search_engine(box):
    with pytest.raises(InvalidInput, match="себестоимость"):
        box.search_web("куртка себестоимость 3 100 рублей", "x")
    assert box.session.searches == 0


def test_repeated_query_and_search_limit(box):
    _search(box)
    with pytest.raises(InvalidInput, match="уже был"):
        _search(box, "Женская  зимняя куртка КУПИТЬ")
    _search(box, "пуховик женский")
    _search(box, "парка женская")
    with pytest.raises(InvalidInput, match="Лимит поисков"):
        _search(box, "куртка бренд")


def test_relevance_judgement_is_checked_against_evidence(box):
    hits = _search(box)
    hit = hits[NORDLINE]
    with pytest.raises(InvalidInput, match="Нет такого evidence"):
        _judge(box, hit, refs=["ev:invented"])
    with pytest.raises(InvalidInput, match="не продаёт"):
        _judge(box, hit, entity_type="article")
    with pytest.raises(InvalidInput, match="confidence=high"):
        _judge(box, hit, confidence="high")
    page = box.read_page(NORDLINE, "x")
    assert _judge(box, hit, refs=[page.evidence_id], confidence="high").confidence == "high"


def test_proposal_rejects_unjudged_irrelevant_and_duplicate_businesses(box):
    hits = _search(box)
    main = hits[NORDLINE]
    sale = next(hit for url, hit in hits.items() if url.endswith("/rasprodazha"))
    with pytest.raises(InvalidInput, match="сначала оцени"):
        box.propose_watchlist([main.candidate_id], "x")
    _judge(box, main)
    _judge(box, sale)
    with pytest.raises(InvalidInput, match="одного сайта"):
        box.propose_watchlist([main.candidate_id, sale.candidate_id], "x")
    _judge(box, sale, relevant="no")
    with pytest.raises(InvalidInput, match="нерелевантный"):
        box.propose_watchlist([sale.candidate_id], "x")
    proposal = box.propose_watchlist([main.candidate_id], "x")
    assert proposal.status == "pending" and box.get_watchlist().items == []


def test_price_scenarios_show_margin_and_required_volume(box):
    report = box.calculate_price_scenarios([PriceScenarioInput(label="как у Nordline", price=5940), PriceScenarioInput(label="ниже себестоимости", price=3000)])
    match, loss = report.scenarios
    assert match.unit_margin == 2840
    assert match.margin_pct == pytest.approx(47.81)
    assert match.required_volume_change_pct == pytest.approx(29.9)  # 3690 / 2840 - 1
    assert loss.unit_margin == -100 and loss.required_volume_change_pct is None
    assert "29.9% больше штук" in match.meaning and "убыток" in loss.meaning
    raised, same = box.calculate_price_scenarios([PriceScenarioInput(label="медиана", price=7490), PriceScenarioInput(label="как сейчас", price=6790)]).scenarios
    assert "упадут не больше чем на 15.9%" in raised.meaning and "не меняется" in same.meaning


def test_volume_is_not_calculated_when_the_current_price_already_loses_money(box):
    with box._repo() as repo:
        repo.save_business_profile(repo.get_business_profile().model_copy(update={"current_price": 3000.0}))
    scenario = box.calculate_price_scenarios([PriceScenarioInput(label="выше себестоимости", price=3600)]).scenarios[0]
    assert scenario.required_volume_change_pct is None and "не посчитано" in scenario.meaning


def test_names_come_from_tools_and_not_from_the_agents_own_labels():
    known = words_in_data({"entity_name": "Nordline — куртки Arctic", "label": "как у Ullrich", "url": "https://velora.invalid/"})
    assert unknown_names(["Nordline снизил цену на Arctic, а Velora нет [ev:sim:Boreal:day0:1]"], known) == []
    assert unknown_names(["У Ullrich без изменений"], known) == ["Ullrich"]
    assert unknown_names(["Women's Winter Jackets at Nordline are cheaper"], known) == []


def test_a_competitor_price_cannot_be_labelled_as_the_users_own(box):
    for label in ("текущая цена", "Наша текущая цена", "current price"):
        with pytest.raises(InvalidInput, match="6790"):
            box.calculate_price_scenarios([PriceScenarioInput(label=label, price=7490)])
    allowed = [PriceScenarioInput(label="текущая цена", price=6790), PriceScenarioInput(label="текущая цена Nordline", price=5940)]
    assert len(box.calculate_price_scenarios(allowed).scenarios) == 2


def test_unknown_ids_are_expected_errors(box):
    with pytest.raises(NotFound):
        box.get_analysis("analysis:none")
    with pytest.raises(InvalidInput):
        box.get_evidence(["ev:none"])
    with pytest.raises(NoData):
        box.get_changes()


def test_grounding_accepts_rounding_and_ignores_ids_dates_and_small_counts():
    known = numbers_in_data({"delta": -15.02, "text": "цена 6 990 ₽", "price": 5940.0})
    assert ungrounded_numbers(["С 6990 до 5 940 ₽, минус 15%", "15,0%", "3 магазина на 2026-12-12 (ev:page:77aa99)"], known) == []
    assert ungrounded_numbers(["рост на 5%", "продали 1 200 штук"], known) == ["5", "1 200"]


# ---- comparison with each entity's own baseline ----

def _snap(repo, number, rows, mode="live"):
    at = datetime(2026, 12, 1, tzinfo=timezone.utc) + timedelta(days=number)
    repo.save_snapshot(Snapshot(id=f"s{number}", observed_at=at, data_mode=mode, observations=[
        Observation(entity_id=key, entity_name=key, source_id="t", observed_at=at, price=price, evidence_id=f"ev:{number}:{key}", raw_payload={"collection_method": method}) for key, price, method in rows]))


def test_one_blocked_day_does_not_erase_the_baseline(tmp_path):
    repo = Repository(tmp_path / "c.sqlite")
    _snap(repo, 1, [("a", 100, "direct_page"), ("b", 100, "direct_page")])
    _snap(repo, 2, [("b", 100, "direct_page")])
    _snap(repo, 3, [("a", 80, "direct_page"), ("b", 100, "direct_page")])
    report = compare_with_baseline(repo)
    assert [(item.entity_id, item.delta_pct) for item in report.changes] == [("a", -20)]
    assert report.changes[0].evidence_refs == ["ev:1:a", "ev:3:a"]
    assert report.unchanged_entities == ["b"]
    repo.close()


def test_synthetic_and_live_prices_are_never_compared(tmp_path):
    repo = Repository(tmp_path / "d.sqlite")
    _snap(repo, 1, [("a", 100, "x")], mode="synthetic")
    _snap(repo, 2, [("a", 50, "x")], mode="live")
    report = compare_with_baseline(repo)
    assert not report.baseline_available and report.changes == []
    repo.close()


def test_prices_collected_differently_are_not_reported_as_a_change(tmp_path):
    repo = Repository(tmp_path / "e.sqlite")
    _snap(repo, 1, [("a", 100, "direct_page")])
    _snap(repo, 2, [("a", 50, "search_snippet_fallback")])
    report = compare_with_baseline(repo)
    assert report.changes == [] and "разными способами" in report.limitations[0]
    repo.close()


def test_median_of_an_even_number_of_prices():
    from marketforge.analysis import calculate_business_impact

    impact = calculate_business_impact(BusinessProfile(name="B", product="P", niche="N"), [100, 200, 300, 1000])
    assert impact.market_median_price == 250


def test_page_parser_prefers_structured_prices_and_keeps_links_on_the_same_site():
    html = """<html><head><title>Куртки</title><script type="application/ld+json">
    {"@type":"Product","offers":{"price":"6 990","priceCurrency":"RUB"},"aggregateRating":{"ratingValue":"4.7","reviewCount":"812"}}</script></head>
    <body><script>var x = 1;</script>Доставка от 500 ₽ <a href="/sale">sale</a><a href="https://other.example/">o</a><a href="javascript:x()">j</a></body></html>"""
    page = parse_page(html, "https://shop.example/catalog")
    assert page.metrics == {"price": 6990.0, "price_samples": 1, "rating": 4.7, "review_count": 812}
    assert page.price_source == "json_ld"
    assert page.links == ["https://shop.example/sale"]
    assert "var x" not in page.text
    assert parse_page("<p>Доставка от 500 ₽</p>", "https://shop.example/").price_source == "visible_text"


def test_visible_price_is_typical_for_the_page_not_the_first_number():
    """Seen on live shops: the first number was a delivery threshold, and "25.000" was read as 0."""
    html = """<p>Бесплатная доставка от 25.000 РУБ.</p>
    <div>Пуховик 16 740 ₽ <s>27 900 ₽</s></div><div>Парка 39 900 ₽</div><div>Пальто 44 900 ₽</div><div>Куртка 27&nbsp;900 ₽</div>"""
    page = parse_page(html, "https://shop.example/")
    assert page.price_source == "visible_text"
    assert page.metrics == {"price": 27900.0, "price_samples": 5}  # 25000, 16740, 39900, 44900, 27900
    assert "price" not in parse_page("<p>Подарок за 000 ₽</p>", "https://shop.example/").metrics
