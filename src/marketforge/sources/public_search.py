from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from urllib.parse import quote_plus
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from marketforge.domain import Candidate, Observation, SourceError
from marketforge.domain.models import DataMode
from marketforge.sources.parser import extract_market_metrics, parse_search_results
from marketforge.sources.security import validate_public_http_url


class _SafeRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_public_http_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _safe_urlopen(request, timeout=10.0):
    validate_public_http_url(request.full_url)
    return build_opener(_SafeRedirectHandler()).open(request, timeout=timeout)


class PublicSearchConnector:
    source_id = "duckduckgo"
    data_mode: DataMode = "live"

    def __init__(self, timeout: float = 10.0, opener=_safe_urlopen) -> None:
        self.timeout = timeout
        self.opener = opener

    def search(self, query: str, limit: int = 10) -> list[Candidate]:
        if not query.strip():
            raise SourceError("Пустой поисковый запрос")
        url = f"https://lite.duckduckgo.com/lite/?q={quote_plus(query)}"
        request = Request(url, headers={"User-Agent": "MarketForge/0.1 (+public market research)"})
        try:
            with self.opener(request, timeout=self.timeout) as response:
                status = getattr(response, "status", 200)
                body = response.read().decode("utf-8", errors="replace")
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            raise SourceError(f"Публичный поиск недоступен: {type(exc).__name__}: {exc}") from None
        if status >= 400:
            raise SourceError(f"Публичный поиск вернул HTTP {status}")
        results = parse_search_results(body, datetime.now(timezone.utc))
        if not results:
            raise SourceError("Поиск вернул 0 распознанных результатов; возможно, изменилась разметка или включена защита от автоматических запросов")
        return results[:max(1, limit)]

    def fetch_candidate(self, candidate: Candidate) -> Observation:
        request = Request(candidate.url, headers={"User-Agent": "MarketForge/0.1 (+public market research)"})
        try:
            with self.opener(request, timeout=self.timeout) as response:
                body = response.read().decode("utf-8", errors="replace")
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            return self._search_snippet_fallback(candidate, exc)
        text = body[:10000]
        metrics = extract_market_metrics(text)
        evidence_id = f"ev:{sha256((candidate.id + text).encode()).hexdigest()[:16]}"
        return Observation(
            entity_id=candidate.id,
            entity_name=candidate.name,
            source_id=self.source_id,
            source_url=candidate.url,
            observed_at=datetime.now(timezone.utc),
            price=metrics.get("price"),
            rating=metrics.get("rating"),
            review_count=metrics.get("review_count"),
            snippet=text[:500],
            evidence_id=evidence_id,
            raw_payload={"title": candidate.name, "url": candidate.url, "metrics": metrics, "html_excerpt": text[:500], "collection_method": "direct_page"},
        )

    def _search_snippet_fallback(self, candidate: Candidate, direct_error: Exception) -> Observation:
        from urllib.parse import urlparse

        host = urlparse(candidate.url).hostname
        if not host:
            raise SourceError(f"Некорректный URL кандидата: {candidate.url}") from direct_error
        try:
            query_terms = " ".join(candidate.name.split()[:5])
            results = self.search(f"{host} {query_terms}", limit=8)
        except SourceError as search_error:
            raise SourceError(f"Страница заблокировала сбор ({direct_error}); поиск по её сниппету тоже недоступен ({search_error})") from search_error
        matching = [item for item in results if (urlparse(item.url).hostname or "") == host or (urlparse(item.url).hostname or "").endswith("." + host)]
        if not matching:
            raise SourceError(f"Страница заблокировала сбор ({direct_error}); свежий сниппет для домена {host} не найден") from direct_error
        item = matching[0]
        metrics = extract_market_metrics(item.snippet)
        evidence_id = f"ev:{sha256((candidate.id + item.snippet + item.observed_at.isoformat()).encode()).hexdigest()[:16]}"
        return Observation(
            entity_id=candidate.id, entity_name=candidate.name, source_id=self.source_id,
            source_url=item.url, observed_at=item.observed_at,
            price=metrics.get("price"), rating=metrics.get("rating"),
            review_count=metrics.get("review_count"), snippet=item.snippet,
            evidence_id=evidence_id,
            raw_payload={"title": item.name, "url": item.url, "metrics": metrics, "snippet": item.snippet, "collection_method": "search_snippet_fallback", "direct_error": str(direct_error)},
        )
