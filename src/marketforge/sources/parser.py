from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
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


def extract_market_metrics(text: str) -> dict[str, float | int]:
    """Extract only explicitly visible numeric hints; missing data stays missing."""
    visible = _VisibleText()
    visible.feed(text)
    compact = " ".join(" ".join(visible.parts).split())
    result: dict[str, float | int] = {}
    price = re.search(r"(?<!\d)(\d{1,3}(?:[\s\u00a0]\d{3})+|\d{3,6})\s*(?:₽|руб(?:\.|лей)?)", compact, re.I)
    if price:
        result["price"] = float(price.group(1).replace(" ", "").replace("\u00a0", ""))
    rating = re.search(r"(?:рейтинг|rating)\s*[:=-]?\s*([0-5](?:[.,]\d)?)", compact, re.I)
    if rating:
        result["rating"] = float(rating.group(1).replace(",", "."))
    reviews = re.search(r"(?:(?:отзыв(?:ов|а)?|reviews?)\s*[:=-]?\s*(\d[\d\s]*)|(\d[\d\s]*)\s*(?:отзыв(?:ов|а)?|reviews?))", compact, re.I)
    if reviews:
        value = reviews.group(1) or reviews.group(2)
        result["review_count"] = int(value.replace(" ", ""))
    return result

