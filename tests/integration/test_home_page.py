"""The page of the public demo server: same data as the tools, nothing from the visitor, nothing about a real business."""

import re

import pytest
from agent_helpers import synthetic_factory
from starlette.testclient import TestClient

from marketforge.agent.demo import seed_demo
from marketforge.mcp import build_server
from marketforge.mcp.home import public_address, read_price

BROWSER = {"accept": "text/html,application/xhtml+xml"}


class LiveMarket:
    data_mode = "live"


def client(db, *, read_only=True, factory=synthetic_factory):
    return TestClient(build_server(db, factory, read_only=read_only).streamable_http_app(stateless_http=True), base_url="https://demo.example.test")


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("MARKETFORGE_LANGUAGE", "English")
    path = tmp_path / "demo.sqlite"
    assert seed_demo(path)
    return path


def test_page_shows_changes_with_sources_and_how_to_connect(db):
    page = client(db).get("/", headers=BROWSER)
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    text = page.text
    assert "Nordline cut its price by 15%" in text and "Now it is 850 ₽ cheaper" in text
    assert "every company and number here is fictional" in text
    assert "ev:sim:nordline.invalid:day0" in text and "runs one size small" in text
    assert "https://demo.example.test/mcp" in text
    assert re.findall("[А-Яа-яЁё]+", text) == []
    assert "<script" not in text and "default-src 'none'" in page.headers["content-security-policy"]


def test_price_form_uses_the_calculation_tool(db):
    web = client(db)
    assert "29.9% more units" in web.get("/?price=5940", headers=BROWSER).text
    assert "A sale at a loss" in web.get("/?price=3000", headers=BROWSER).text


def test_text_from_the_visitor_never_becomes_markup(db):
    web = client(db)
    evil = '"><script>alert(1)</script>'
    for page in (web.get("/", params={"price": evil}, headers=BROWSER), web.get("/", headers={**BROWSER, "host": evil}), web.get("/", headers={**BROWSER, "host": "[bad"})):
        assert page.status_code == 200 and "<script" not in page.text
    assert [read_price(value) for value in (None, "", "nan", "inf", "-5", "0", "1e9", "x", "5,940")] == [None] * 8 + [5940.0]


def test_only_the_public_fictional_market_has_a_page(db, tmp_path):
    for web in (client(db, read_only=False), client(db, factory=lambda repo: LiveMarket()), client(tmp_path / "empty.sqlite")):
        page = web.get("/", headers=BROWSER)
        assert page.status_code == 200 and page.headers["content-type"].startswith("text/plain")
        assert "Nordline" not in page.text
    assert client(db).get("/").headers["content-type"].startswith("text/plain")  # health checks and curl


def test_address_is_https_except_on_this_computer():
    assert public_address("marketforge-mcp.onrender.com") == "https://marketforge-mcp.onrender.com"
    assert public_address("127.0.0.1:8000") == "http://127.0.0.1:8000"
