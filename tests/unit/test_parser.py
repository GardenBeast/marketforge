from pathlib import Path

from marketforge.sources.parser import extract_market_metrics, parse_search_results

FIXTURE = Path(__file__).parents[1] / "fixtures" / "public_search.html"


def test_parser_extracts_candidates_and_unwraps_search_redirects():
    results = parse_search_results(FIXTURE.read_text(encoding="utf-8"), observed_at="2026-12-11T12:00:00Z")
    assert len(results) == 3
    assert results[0].name == "Nordline winter jackets"
    assert results[0].url == "https://example.com/brand-a"
    assert results[1].url == "https://example.org/brand-b"
    assert all(result.source_id == "duckduckgo" for result in results)




def test_metric_extraction_does_not_invent_missing_fields():
    assert extract_market_metrics("price 4 490 ₽, rating 4.6, 812 reviews") == {"price": 4490.0, "rating": 4.6, "review_count": 812}
    assert extract_market_metrics("no numeric market data") == {}


def test_metric_extraction_ignores_scripts_and_hidden_metadata():
    html = '<script>price 999 ₽</script><p>Стоимость 4 490 ₽</p>'
    assert extract_market_metrics(html) == {"price": 4490.0}
