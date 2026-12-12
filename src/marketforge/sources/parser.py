from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from statistics import median
from typing import NamedTuple
from urllib.parse import parse_qs, unquote, urljoin, urlparse

from marketforge.domain import Candidate, SourceError
from marketforge.sources.security import validate_public_http_url


def _safe_url(value: str) -> str | None:
    value = value.strip()
    if value.startswith("//"):
        value = urljoin("https://duckduckgo.com", value)
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    if parsed.netloc.endswith("duckduckgo.com") and parsed.path == "/l/":
        target = parse_qs(parsed.query).get("uddg", [None])[0]
        if target:
            value = unquote(target)
            parsed = urlparse(value)
    try:
        validate_public_http_url(value, resolve=False)
    except SourceError:
        return None
    return value


class _ResultParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.results: list[tuple[str, str, str]] = []
        self._current_url: str | None = None
        self._title: list[str] = []
        self._snippet: list[str] = []
        self._in_title = False
        self._in_snippet = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_map = dict(attrs)
        classes = set((attrs_map.get("class") or "").split())
        if tag == "a" and ("result__a" in classes or "result-link" in classes):
            self._finish()
            self._current_url = _safe_url(attrs_map.get("href") or "")
            self._title = []
            self._in_title = True
        elif tag in {"a", "td"} and ({"result__snippet", "result-snippet"} & classes) and self._current_url:
            self._snippet = []
            self._in_snippet = True

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title.append(data)
        if self._in_snippet:
            self._snippet.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self._in_title = False
        elif tag == "td":
            self._in_snippet = False
        if tag == "a":
            self._in_snippet = False

    def _finish(self) -> None:
        if self._current_url and self._title:
            self.results.append((" ".join("".join(self._title).split()), self._current_url, " ".join("".join(self._snippet).split())))
        self._current_url = None
        self._title = []
        self._snippet = []

    def close(self) -> None:
        super().close()
        self._finish()


def parse_search_results(html: str, observed_at: datetime | str) -> list[Candidate]:
    parser = _ResultParser()
    parser.feed(html)
    parser.close()
    if isinstance(observed_at, str):
        observed_at = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=timezone.utc)
    seen: set[str] = set()
    candidates: list[Candidate] = []
    for title, url, snippet in parser.results:
        if url in seen:
            continue
        seen.add(url)
        stable_id = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
        candidates.append(Candidate(
            id=f"candidate:{stable_id}", name=title, url=url, snippet=snippet,
            source_id="duckduckgo", observed_at=observed_at,
        ))
    return candidates


class _VisibleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self._hidden += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"} and self._hidden:
            self._hidden -= 1

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self.parts.append(data)


_PRICE = re.compile(r"(?<![\d.,])(\d{1,3}(?:[\s.]\d{3})+|\d{3,6})\s*(?:₽|руб(?:\.|лей)?)", re.I)


def _visible_prices(text: str) -> list[float]:
    """Prices in reading order. Of two adjacent prices ("25 990 ₽ 35 990 ₽") only the lower, current one counts."""
    prices: list[float] = []
    end = None
    for match in _PRICE.finditer(text):
        value = float(re.sub(r"[\s.]", "", match.group(1)))
        if value <= 0:
            continue
        if end is not None and not text[end:match.start()].strip():
            prices[-1] = min(prices[-1], value)
        else:
            prices.append(value)
        end = match.end()
    return prices


def extract_market_metrics(text: str) -> dict[str, float | int]:
    """Extract only explicitly visible numeric hints; missing data stays missing."""
    visible = _VisibleText()
    visible.feed(text)
    compact = " ".join(" ".join(visible.parts).split())
    result: dict[str, float | int] = {}
    prices = _visible_prices(compact)
    if prices:
        result["price"] = prices[0]
    rating = re.search(r"(?:рейтинг|rating)\s*[:=-]?\s*([0-5](?:[.,]\d)?)", compact, re.I)
    if rating:
        result["rating"] = float(rating.group(1).replace(",", "."))
    reviews = re.search(r"(?:(?:отзыв(?:ов|а)?|reviews?)\s*[:=-]?\s*(\d[\d\s]*)|(\d[\d\s]*)\s*(?:отзыв(?:ов|а)?|reviews?))", compact, re.I)
    if reviews:
        value = reviews.group(1) or reviews.group(2)
        result["review_count"] = int(value.replace(" ", ""))
    return result


class _PageParser(HTMLParser):
    """One pass over a page: title, visible text, links and JSON-LD blocks."""

    def __init__(self, base_url: str) -> None:
        super().__init__()
        self.base_url = base_url
        self.title: list[str] = []
        self.text: list[str] = []
        self.links: list[str] = []
        self.json_ld: list[str] = []
        self._hidden = 0
        self._in_title = False
        self._in_json_ld = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_map = dict(attrs)
        if tag == "script" and "ld+json" in (attrs_map.get("type") or ""):
            self._in_json_ld = True
            self.json_ld.append("")
        if tag in {"script", "style", "noscript", "svg", "template"}:
            self._hidden += 1
        elif tag == "title" and not self.title:
            self._in_title = True
        elif tag == "a" and attrs_map.get("href"):
            self.links.append(urljoin(self.base_url, attrs_map["href"] or "").split("#")[0])

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._in_json_ld = False
        if tag in {"script", "style", "noscript", "svg", "template"} and self._hidden:
            self._hidden -= 1
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_json_ld:
            self.json_ld[-1] += data
        elif self._in_title:
            self.title.append(data)
        elif not self._hidden and data.strip():
            self.text.append(data)


def _walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def _number(value) -> float | None:
    try:
        return float(str(value).replace(" ", "").replace(" ", "").replace(",", "."))
    except ValueError:
        return None


def _json_ld_metrics(blocks: list[str]) -> dict[str, float | int]:
    prices: list[float] = []
    result: dict[str, float | int] = {}
    for block in blocks:
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for node in _walk(data):
            if str(node.get("priceCurrency") or "RUB").upper() not in {"RUB", "RUR"}:
                continue
            for key in ("price", "lowPrice"):
                price = _number(node[key]) if node.get(key) not in (None, "") else None
                if price and price > 0:
                    prices.append(price)
                    break
            rating = _number(node.get("ratingValue")) if node.get("ratingValue") is not None else None
            if rating is not None and 0 <= rating <= 5 and "rating" not in result:
                result["rating"] = rating
                count = _number(node.get("reviewCount") or node.get("ratingCount") or "")
                if count is not None:
                    result["review_count"] = int(count)
    if prices:
        result["price"] = float(median(prices))
        result["price_samples"] = len(prices)
    return result


class ParsedPage(NamedTuple):
    title: str
    text: str
    links: list[str]
    metrics: dict[str, float | int]
    price_source: str | None  # "json_ld" (structured) | "visible_text" (median of prices in the text, weak)


def parse_page(html: str, url: str) -> ParsedPage:
    parser = _PageParser(url)
    parser.feed(html)
    parser.close()
    text = " ".join(" ".join(parser.text).split())
    metrics = _json_ld_metrics(parser.json_ld)
    price_source = "json_ld" if "price" in metrics else None
    for key, value in extract_market_metrics(text).items():
        if key not in metrics:
            metrics[key] = value
            if key == "price":
                # The first number is often a delivery threshold; the median describes the page.
                prices = _visible_prices(text)
                metrics.update(price=float(median(prices)), price_samples=len(prices))
                price_source = "visible_text"
    host = (urlparse(url).hostname or "").removeprefix("www.")
    links: list[str] = []
    for link in parser.links:
        link_host = (urlparse(link).hostname or "").removeprefix("www.")
        if link_host == host and _safe_url(link) and link not in links and link != url:
            links.append(link)
    return ParsedPage(" ".join("".join(parser.title).split()), text, links, metrics, price_source)
