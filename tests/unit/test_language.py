import pytest

from marketforge.agent import AgentSettings
from marketforge.agent.grounding import numbers_in_data, ungrounded_numbers
from marketforge.language import say
from marketforge.sources.simulated import SimulatedMarketConnector, pages


@pytest.mark.parametrize(("value", "expected"), [(None, "en"), ("", "en"), ("English", "en"), ("Deutsch", "en"), ("русский", "ru"), ("Russian", "ru"), ("ru", "ru")])
def test_screens_are_english_unless_russian_is_asked_for(monkeypatch, value, expected):
    monkeypatch.delenv("MARKETFORGE_LANGUAGE", raising=False)
    if value is not None:
        monkeypatch.setenv("MARKETFORGE_LANGUAGE", value)
    assert say("en", "ru") == expected
    assert AgentSettings.from_env().language == (value or "English")


def test_thousands_separated_by_commas_are_one_number():
    assert numbers_in_data("from 6,990 ₽ to 5,940 ₽, then 1,234,567.5") == {6990.0, 5940.0, 1234567.5}
    assert numbers_in_data("рейтинг 4,6 и цена 6 990 ₽") == {4.6, 6990.0}
    assert ungrounded_numbers(["The price fell to 5,940."], {5940.0}) == []
    assert ungrounded_numbers(["The price fell to 5,941."], {5940.0}) == ["5,941"]


def test_the_fictional_market_is_the_same_in_both_languages(monkeypatch):
    russian = pages()
    monkeypatch.setenv("MARKETFORGE_LANGUAGE", "English")
    english = pages()
    for one, two in zip(russian, english, strict=True):
        assert (one.url, one.links) == (two.url, two.links)
        assert [(day.price, day.rating, day.reviews) for day in one.days] == [(day.price, day.rating, day.reviews) for day in two.days]
        for first, second in zip(one.days, two.days, strict=True):
            assert numbers_in_data(first.text) == numbers_in_data(second.text), one.url
    found = {item.url for item in SimulatedMarketConnector().search("women's winter jacket", 10)}
    assert found == {item.url for item in SimulatedMarketConnector().search("женская зимняя куртка", 10)}
