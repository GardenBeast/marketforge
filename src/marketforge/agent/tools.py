"""The single tool registry. The internal agent and the MCP server expose these same functions.

Python here fetches, stores, calculates and validates. It never decides what is relevant.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Any, Callable, Iterable, Literal
from urllib.parse import urlparse

from marketforge.analysis import calculate_business_impact as _impact
from marketforge.domain import (
    AgentAnalysis, BusinessImpact, BusinessProfile, Evidence, InvalidInput, NoData, NotFound, ScanResult, SourceError,
)
from marketforge.domain.agent_models import (
    AnalysisDraft, AnalysisList, AnalysisSummary, CandidateList, CandidateView, ChangeReport, EntityType, EvidenceReport,
    EvidenceView, Level, PageReading, PriceHistory, PricePoint, PriceScenario, PriceScenarioInput, PriceScenarioReport,
    Relevance, RelevanceAssessment, RunList, RunReport, SearchHit, SearchOutcome, Watchlist, WatchlistItem, WatchlistProposal,
)
from marketforge.sources.base import SourceConnector
from marketforge.language import say
from marketforge.storage import Repository
from marketforge.workflows.compare import compare_with_baseline
from marketforge.workflows.scan import run_market_scan as _scan

from .grounding import numbers_in_data, ungrounded_numbers, unknown_names, words_in_data
from .state import AgentState, new_id, now_utc

ConnectorFactory = Callable[[Repository], SourceConnector]
NOT_COMPETITORS = {"article", "news", "aggregator", "ad", "reviews", "price_list"}
PAGE_TEXT_LIMIT = 4000


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").removeprefix("www.")


def _scenario_meaning(margin: float, volume: float | None) -> str:
    """The conclusion in words: a bare percentage was read by a model as a change of revenue."""
    if margin <= 0:
        return say("A sale at a loss: the price is not above the unit cost, more sales only make the loss bigger.", "Продажа в убыток: цена не выше себестоимости, рост продаж убыток только увеличит.")
    if volume is None:
        return say("The needed change of sales is not calculated: the current price is unknown or makes no profit now.", "Нужное изменение продаж не посчитано: текущая цена неизвестна или сейчас не приносит прибыли.")
    if abs(volume) < 0.05:
        return say("Profit per unit does not change.", "Прибыль с единицы не меняется.")
    if volume > 0:
        return say(f"To earn the same, you need to sell {volume:.1f}% more units. This is a condition, not a forecast.", f"Чтобы заработать столько же, нужно продавать на {volume:.1f}% больше штук. Это условие, а не прогноз.")
    return say(
        f"Profit does not fall if unit sales drop by no more than {-volume:.1f}%. This is a margin of safety, not a forecast and not revenue growth.",
        f"Прибыль не уменьшится, если продажи в штуках упадут не больше чем на {-volume:.1f}%. Это запас, а не прогноз и не рост выручки.",
    )


@dataclass
class RunSession:
    """What one run has spent and what it has actually seen."""

    run_id: str
    max_searches: int | None = None
    max_pages: int | None = None
    searches: int = 0
    pages: int = 0
    proposal_id: str | None = None
    compared_snapshot: str | None = None
    seen_evidence: set[str] = field(default_factory=set)
    read_evidence: set[str] = field(default_factory=set)
    numbers: set[float] = field(default_factory=set)
    numbers_by_ref: dict[str, set[float]] = field(default_factory=dict)  # what each single source says
    profile_numbers: set[float] = field(default_factory=set)
    words: set[str] = field(default_factory=set)
    queries: set[str] = field(default_factory=set)

    def absorb(self, data: Any) -> None:
        self.numbers |= numbers_in_data(data)
        self.words |= words_in_data(data)
        self._collect_refs(data)
        self._link_numbers(data)
        if isinstance(data, dict) and "unit_cost" in data and "goals" in data:
            self.profile_numbers = numbers_in_data(data)

    def _link_numbers(self, data: Any) -> None:
        """Tie numbers to their own source. A median over many sources belongs to none of them."""
        if isinstance(data, dict):
            refs = [data["evidence_id"]] if isinstance(data.get("evidence_id"), str) else data.get("evidence_refs") if "entity_id" in data else None
            for ref in refs or []:
                self.numbers_by_ref.setdefault(ref, set()).update(numbers_in_data(data))
            for value in data.values():
                self._link_numbers(value)
        elif isinstance(data, list):
            for item in data:
                self._link_numbers(item)

    def _collect_refs(self, data: Any) -> None:
        if isinstance(data, dict):
            for key, value in data.items():
                if key in {"evidence_id", "evidence_ref"} and isinstance(value, str):
                    self.seen_evidence.add(value)
                elif key == "evidence_refs" and isinstance(value, list):
                    self.seen_evidence.update(str(item) for item in value)
                else:
                    self._collect_refs(value)
        elif isinstance(data, list):
            for item in data:
                self._collect_refs(item)


class MarketToolbox:
    def __init__(self, db_path: str | Path, connector_factory: ConnectorFactory, session: RunSession, *, state: AgentState | None = None) -> None:
        self.db_path = Path(db_path)
        self.connector_factory = connector_factory
        self.session = session
        self.state = state or AgentState(db_path)

    def _repo(self) -> "_OpenRepository":
        return _OpenRepository(self.db_path)

    @staticmethod
    def _profile(repo: Repository) -> BusinessProfile:
        profile = repo.get_business_profile()
        if profile is None:
            raise NoData(say("Set up the business profile first", "Сначала задайте профиль бизнеса"))
        return profile

    # ---- reading the market ----

    def get_business_profile(self) -> BusinessProfile:
        """Business profile of the user: product, region, channels, goals, unit cost, current price."""
        with self._repo() as repo:
            return self._profile(repo)

    def search_web(self, query: str, reason: str, limit: int = 8) -> SearchOutcome:
        """Search the public web. Use several different queries; `site:domain product` searches one site.

        Args:
            query: Search query. Never include unit cost or other private business data.
            reason: Why this query is the next useful step (shown to the user).
            limit: Maximum number of results, 1-10.
        """
        query = " ".join(query.split())
        if not query:
            raise InvalidInput(say("The search query is empty", "Пустой поисковый запрос"))
        session = self.session
        if query.lower() in session.queries:
            raise InvalidInput(say("This query was already used in this run: write a different one", "Этот запрос уже был в этом запуске: сформулируй другой"))
        if session.max_searches is not None and session.searches >= session.max_searches:
            raise InvalidInput(say("The search limit is reached: finish with what you have and say what was missing", "Лимит поисков исчерпан: заверши работу с тем, что есть, и назови, чего не хватило"))
        with self._repo() as repo:
            profile = self._profile(repo)
            if profile.unit_cost and any(abs(value - profile.unit_cost) < 1e-9 for value in numbers_in_data(query)):
                raise InvalidInput(say("The query contains the unit cost of the business: private data is not sent to a search engine", "В запросе себестоимость бизнеса: закрытые данные в поиск не отправляем"))
            session.searches += 1
            session.queries.add(query.lower())
            connector = self.connector_factory(repo)
            found = connector.search(query, limit=min(max(1, limit), 10))
            repo.save_candidates(found)
            confirmed = {item.id for item in repo.list_watchlist()}
            hits = []
            for item in found:
                evidence = Evidence(
                    id=f"ev:search:{sha256((item.id + item.name + item.snippet).encode()).hexdigest()[:12]}", source_id=item.source_id,
                    source_url=item.url, observed_at=item.observed_at, entity_id=item.id, quality="low",
                    payload={"title": item.name, "snippet": item.snippet, "query": query, "collection_method": "search_result"},
                )
                repo.save_evidence(evidence)
                hits.append(SearchHit(candidate_id=item.id, title=item.name, url=item.url, host=_host(item.url), snippet=item.snippet, evidence_id=evidence.id, on_watchlist=item.id in confirmed))
        self.state.add_known_urls([item.url for item in found])
        return SearchOutcome(
            query=query, data_mode=connector.data_mode, hits=hits,
            searches_left=None if session.max_searches is None else session.max_searches - session.searches,
            limitations=[say("Search results are candidates, not the whole market.", "Выдача поисковика — это кандидаты, а не весь рынок.")],
        )

    def read_page(self, url: str, reason: str) -> PageReading:
        """Read one public page. Only URLs returned by search_web or linked from a page already read are allowed.

        Args:
            url: Exact URL from a search hit or from `links` of a page you read.
            reason: What you expect to learn from this page (shown to the user).
        """
        session = self.session
        if not self.state.is_known_url(url):
            raise InvalidInput(say("This URL is neither from a search nor from a page already read: it cannot be opened", "Этот URL не из поиска и не со страниц, которые уже прочитаны: открыть его нельзя"))
        if session.max_pages is not None and session.pages >= session.max_pages:
            raise InvalidInput(say("The page limit is reached: finish with what you have and say what was missing", "Лимит чтения страниц исчерпан: заверши работу с тем, что есть, и назови, чего не хватило"))
        session.pages += 1
        left = None if session.max_pages is None else session.max_pages - session.pages
        with self._repo() as repo:
            connector = self.connector_factory(repo)
            try:
                page = connector.fetch_page(url)
            except SourceError as exc:
                return PageReading(url=url, status="blocked", data_mode=connector.data_mode, pages_left=left, limitations=[str(exc), say("The content of the page is unknown. Do not draw conclusions about it.", "Содержимое страницы неизвестно. Не делай выводов о нём.")])
            owner = next((item.id for item in repo.list_candidates() if item.url == url), None) or f"host:{_host(url)}"
            limitations = []
            if page.price_source == "visible_text":
                limitations.append(say("The price is the median of prices in the page text, not the price of one product; this is a weak observation.", "Цена — медиана цен в тексте страницы, а не цена конкретного товара; это слабое наблюдение."))
            if "price" not in page.metrics:
                limitations.append(say("No price was recognised on the page.", "Цена на странице не распознана."))
            text = page.text[:PAGE_TEXT_LIMIT]
            evidence = Evidence(
                id=f"ev:page:{sha256((url + text + page.observed_at.isoformat()).encode()).hexdigest()[:12]}", source_id=connector.source_id,
                source_url=url, observed_at=page.observed_at, entity_id=owner,
                quality="low" if page.price_source == "visible_text" else "ok",
                payload={"title": page.title, "url": url, "text_excerpt": text, "metrics": page.metrics, "price_source": page.price_source, "collection_method": "agent_page_read"},
            )
            repo.save_evidence(evidence)
        links = page.links[:15]
        self.state.add_known_urls(links)
        session.read_evidence.add(evidence.id)
        return PageReading(url=url, status="ok", title=page.title, untrusted_text=text, metrics=page.metrics, links=links, evidence_id=evidence.id, data_mode=connector.data_mode, pages_left=left, limitations=limitations)

    # ---- judging candidates ----

    def validate_candidate_relevance(
        self, candidate_id: str, relevant: Relevance, entity_type: EntityType, business_name: str, reason: str,
        confidence: Level, evidence_refs: list[str], same_business_as: str | None = None, limitations: list[str] | None = None,
    ) -> RelevanceAssessment:
        """Record your judgement of one candidate. This is your opinion, stored separately from market facts.

        Args:
            candidate_id: Candidate id from search_web.
            relevant: yes = sells a similar product to the same audience; no; uncertain = may be a competitor.
            entity_type: What this page is.
            business_name: Name of the business behind the page.
            reason: Why, in one or two sentences.
            confidence: high is allowed only after you read a page of this candidate.
            evidence_refs: Evidence ids you relied on.
            same_business_as: candidate_id of another candidate if both belong to one business.
            limitations: What you could not check.
        """
        with self._repo() as repo:
            known = {item.id: item for item in repo.list_candidates()}
            if candidate_id not in known:
                raise NotFound(say(f"Candidate {candidate_id} was not found: use a candidate_id from search_web", f"Кандидат {candidate_id} не найден: используй candidate_id из search_web"))
            if same_business_as == candidate_id:
                same_business_as = None
            if same_business_as is not None and same_business_as not in known:
                raise NotFound(say(f"same_business_as={same_business_as}: there is no such candidate", f"same_business_as={same_business_as}: такого кандидата нет"))
            self._require_evidence(repo, evidence_refs)
            if relevant == "yes" and entity_type in NOT_COMPETITORS:
                raise InvalidInput(say(f"entity_type={entity_type} does not sell the product itself: relevant=yes is impossible", f"entity_type={entity_type} сам не продаёт товар: relevant=yes невозможно"))
            if confidence == "high" and relevant != "no":
                host = _host(known[candidate_id].url)
                read = [item for item in repo.get_evidence(evidence_refs) if item.payload.get("collection_method") == "agent_page_read" and _host(item.source_url or "") == host]
                if not read:
                    raise InvalidInput(say("confidence=high needs a reference to a page of this candidate that you have read (read_page)", "confidence=high можно ставить только со ссылкой на прочитанную страницу этого кандидата (read_page)"))
        item = RelevanceAssessment(
            candidate_id=candidate_id, relevant=relevant, entity_type=entity_type, business_name=business_name, same_business_as=same_business_as,
            reason=reason, confidence=confidence, evidence_refs=evidence_refs, limitations=limitations or [],
        )
        self.state.save_assessment(self.session.run_id, item)
        return item

    def list_candidates(self) -> CandidateList:
        """All known candidates with their status and the stored relevance judgement."""
        judged = self.state.assessments()
        with self._repo() as repo:
            return CandidateList(candidates=[CandidateView(candidate_id=item.id, title=item.name, url=item.url, status=item.status, assessment=judged.get(item.id)) for item in repo.list_candidates()])

    def propose_watchlist(self, candidate_ids: list[str], reason: str) -> WatchlistProposal:
        """Propose competitors to monitor. This does NOT change the watchlist: a human confirms the proposal.

        Args:
            candidate_ids: Candidates judged as yes or uncertain, one per business.
            reason: Why this set is useful for the user's goals.
        """
        ids = list(dict.fromkeys(candidate_ids))
        if not ids:
            raise InvalidInput(say("The list is empty: there is nothing to propose", "Список пуст: предлагать нечего"))
        judged = self.state.assessments()
        with self._repo() as repo:
            known = {item.id: item for item in repo.list_candidates()}
        hosts: dict[str, str] = {}
        for item_id in ids:
            if item_id not in known:
                raise NotFound(say(f"Candidate {item_id} was not found", f"Кандидат {item_id} не найден"))
            verdict = judged.get(item_id)
            if verdict is None:
                raise InvalidInput(say(f"{item_id}: judge the candidate with validate_candidate_relevance first", f"{item_id}: сначала оцени кандидата через validate_candidate_relevance"))
            if verdict.relevant == "no":
                raise InvalidInput(say(f"{item_id} is judged as not relevant: remove it from the proposal", f"{item_id} оценён как нерелевантный: убери его из предложения"))
            if verdict.same_business_as in ids:
                raise InvalidInput(say(f"{item_id} and {verdict.same_business_as} are one business: keep one", f"{item_id} и {verdict.same_business_as} — один бизнес: оставь одного"))
            host = _host(known[item_id].url)
            if verdict.entity_type != "marketplace_listing" and host in hosts:
                raise InvalidInput(say(f"{item_id} and {hosts[host]} are from one site {host}: keep one", f"{item_id} и {hosts[host]} с одного сайта {host}: оставь одного"))
            hosts[host] = item_id
        for old in self.state.list_proposals("pending"):
            if old.run_id == self.session.run_id:
                self.state.save_proposal(old.model_copy(update={"status": "rejected", "decided_at": now_utc()}))
        proposal_id = new_id("proposal")
        proposal = self.state.save_proposal(WatchlistProposal(
            id=proposal_id, run_id=self.session.run_id, candidate_ids=ids, reason=reason, created_at=now_utc(),
            how_to_confirm=say(f"A human decides: marketforge-agent confirm {proposal_id}", f"Решает человек: marketforge-agent confirm {proposal_id}"),
        ))
        self.session.proposal_id = proposal.id
        return proposal

    # ---- monitoring ----

    def get_watchlist(self) -> Watchlist:
        """Competitors confirmed by the human."""
        with self._repo() as repo:
            return Watchlist(items=[WatchlistItem(entity_id=item.id, name=item.name, url=item.url, confirmed_at=item.confirmed_at) for item in repo.list_watchlist()])

    def run_market_scan(self, reason: str) -> ScanResult:
        """Observe every confirmed competitor now and store a timestamped snapshot.

        Args:
            reason: Why a new snapshot is needed now.
        """
        with self._repo() as repo:
            return _scan(repo, self.connector_factory(repo))

    def get_changes(self, threshold_pct: float = 5.0) -> ChangeReport:
        """Changes since the last snapshot that was already analysed (or since the previous snapshot).

        Args:
            threshold_pct: Ignore changes smaller than this percentage.
        """
        if not 0 < threshold_pct <= 100:
            raise InvalidInput(say("threshold_pct must be between 0 and 100", "threshold_pct должен быть от 0 до 100"))
        with self._repo() as repo:
            report = compare_with_baseline(repo, threshold_pct, self.state.reviewed_snapshots())
            self.session.compared_snapshot = repo.list_snapshots()[-1].id
        return report

    def get_price_history(self, entity_id: str) -> PriceHistory:
        """Stored price, rating and review count of one competitor over time.

        Args:
            entity_id: entity_id from get_watchlist or get_changes.
        """
        with self._repo() as repo:
            snapshots = repo.list_snapshots()
        mode = snapshots[-1].data_mode if snapshots else "live"
        rows = [item for snapshot in snapshots if snapshot.data_mode == mode for item in snapshot.observations if item.entity_id == entity_id]
        if not rows:
            raise NoData(say(f"There are no observations for {entity_id}", f"Нет наблюдений для {entity_id}"))
        return PriceHistory(entity_id=entity_id, entity_name=rows[-1].entity_name, data_mode=mode, points=[PricePoint(observed_at=item.observed_at, price=item.price, rating=item.rating, review_count=item.review_count, evidence_id=item.evidence_id) for item in rows])

    def calculate_business_impact(self) -> BusinessImpact:
        """Median observed competitor price and the user's unit margin at the current and median price."""
        with self._repo() as repo:
            profile = self._profile(repo)
            snapshots = repo.list_snapshots()
        if not snapshots:
            raise NoData(say("There are no observations: a market snapshot is needed first (run_market_scan)", "Нет наблюдений: сначала нужен срез рынка (run_market_scan)"))
        priced = [item for item in snapshots[-1].observations if item.price is not None]
        return _impact(profile, [item.price for item in priced], [item.evidence_id for item in priced])

    def calculate_price_scenarios(self, scenarios: list[PriceScenarioInput]) -> PriceScenarioReport:
        """Margin at given prices and the unit sales growth needed to keep the same gross profit.

        Args:
            scenarios: Prices to test, for example a competitor's new price.
        """
        if not 1 <= len(scenarios) <= 6:
            raise InvalidInput(say("From 1 to 6 scenarios are needed", "Нужно от 1 до 6 сценариев"))
        with self._repo() as repo:
            profile = self._profile(repo)
        if profile.unit_cost is None:
            raise NoData(say("The profile has no unit cost: margin cannot be calculated", "В профиле нет себестоимости: маржу посчитать нельзя"))
        cost, current = profile.unit_cost, profile.current_price
        for item in scenarios:
            # A wrong label turns a correct calculation into a false statement about the user's business.
            if current and item.price != current and re.fullmatch(r"((текущая|наша|ваша|моя)\s+)+цена|((current|our|your|my)\s+)+price|current", item.label.strip(), re.I):
                raise InvalidInput(say(
                    f'Scenario "{item.label}": the price of the user is {current:g}, not {item.price:g}. Name the scenario after the owner of the price',
                    f"Сценарий «{item.label}»: цена пользователя {current:g}, а не {item.price:g}. Назови сценарий по тому, чья это цена",
                ))
        base_margin = current - cost if current else None
        rows = []
        for item in scenarios:
            margin = item.price - cost
            pct = margin / item.price * 100
            volume = (base_margin / margin - 1) * 100 if base_margin is not None and base_margin > 0 and margin > 0 else None
            rows.append(PriceScenario(
                label=item.label, price=item.price, meaning=_scenario_meaning(margin, volume), unit_margin=round(margin, 2), margin_pct=round(pct, 2),
                margin_change_pp=round(pct - base_margin / current * 100, 2) if base_margin is not None and current else None,
                required_volume_change_pct=round(volume, 1) if volume is not None else None,
            ))
        return PriceScenarioReport(
            unit_cost=cost, current_price=current, scenarios=rows,
            method=say("margin = price − unit cost; needed growth of sales = current margin / new margin − 1", "маржа = цена − себестоимость; нужный рост продаж = текущая маржа / новая маржа − 1"),
            assumptions=[
                say("Only the unit cost is counted: no advertising, commissions, returns or fixed costs.", "Учтена только себестоимость единицы: без рекламы, комиссий, возвратов и постоянных расходов."),
                say("The reaction of demand is unknown: this is the needed growth of sales, not a forecast.", "Реакция спроса неизвестна: показан нужный рост продаж, а не прогноз."),
            ],
        )

    def get_evidence(self, evidence_ids: list[str]) -> EvidenceReport:
        """Source, time and observed content behind evidence ids.

        Args:
            evidence_ids: Ids returned by other tools, up to 10.
        """
        if not 1 <= len(evidence_ids) <= 10:
            raise InvalidInput(say("From 1 to 10 evidence ids can be requested", "Можно запросить от 1 до 10 evidence"))
        with self._repo() as repo:
            self._require_evidence(repo, evidence_ids)
            found = repo.get_evidence(evidence_ids)
        self.session.seen_evidence.update(item.id for item in found)
        return EvidenceReport(evidence=[EvidenceView(**item.model_dump()) for item in found])

    # ---- past work ----

    def list_analyses(self, limit: int = 10) -> AnalysisList:
        """Earlier analyses, newest first.

        Args:
            limit: How many to return.
        """
        with self._repo() as repo:
            rows = repo.list_analyses(limit)
        return AnalysisList(analyses=[AnalysisSummary(id=item.id, title=item.title, created_at=item.created_at, provider=item.provider, run_mode=item.run_mode, data_mode=item.data_mode) for item in rows])

    def get_analysis(self, analysis_id: str) -> AgentAnalysis:
        """One earlier analysis in full.

        Args:
            analysis_id: Id from list_analyses.
        """
        with self._repo() as repo:
            for item in repo.list_analyses(10_000):
                if item.id == analysis_id:
                    return item
        raise NotFound(say(f"Analysis {analysis_id} was not found", f"Анализ {analysis_id} не найден"))

    def save_analysis(self, question: str, draft: AnalysisDraft) -> AgentAnalysis:
        """Store your own analysis in the shared market memory. Rejected if evidence or numbers are not from tools.

        Args:
            question: The question this analysis answers.
            draft: Facts, calculations, hypotheses and next actions with evidence_refs.
        """
        return self.store_analysis(draft, question=question, provider="external-agent")

    def list_agent_runs(self, limit: int = 10) -> RunList:
        """Journal of agent runs: trigger, status, provider, budget used, errors.

        Args:
            limit: How many to return.
        """
        return RunList(runs=self.state.list_runs(limit))

    def get_agent_run(self, run_id: str) -> RunReport:
        """One agent run with every step: tool, reason, result.

        Args:
            run_id: Id from list_agent_runs.
        """
        return RunReport(run=self.state.get_run(run_id), steps=self.state.list_steps(run_id))

    # ---- validation shared by the internal agent and save_analysis ----

    @staticmethod
    def _require_evidence(repo: Repository, refs: Iterable[str]) -> None:
        refs = list(refs)
        missing = set(refs) - {item.id for item in repo.get_evidence(refs)}
        if not refs or missing:
            shown = ", ".join(sorted(missing)) or say("the list is empty", "список пуст")
            raise InvalidInput(say(f"There is no such evidence: {shown}. Take ids only from tool results", f"Нет такого evidence: {shown}. Бери id только из ответов инструментов"))

    def check_draft(self, draft: AnalysisDraft) -> None:
        """Raise InvalidInput when a claim has unknown evidence or a number no tool returned."""
        if draft.enough_evidence and not draft.facts:
            raise InvalidInput(say(
                "enough_evidence=true, but the list of facts is empty. Send the whole answer again and put observations from get_changes into facts: "
                '{"text": "what changed, before and after", "evidence_refs": ["id of the source from a tool result"]}. If there are no observations, set enough_evidence=false',
                "enough_evidence=true, но список facts пуст. Пришли весь ответ заново и впиши в facts наблюдения из get_changes: "
                '{"text": "что изменилось, было и стало", "evidence_refs": ["id источника из ответа инструмента"]}. Если наблюдений нет, поставь enough_evidence=false',
            ))
        refs = [ref for group in (draft.facts, draft.calculations, draft.hypotheses) for claim in group for ref in claim.evidence_refs]
        if refs:
            with self._repo() as repo:
                self._require_evidence(repo, refs)
        unseen = set(refs) - self.session.seen_evidence
        if unseen:
            raise InvalidInput(say("This evidence was not opened in this run: ", "Эти evidence не открывались в этом запуске: ") + ", ".join(sorted(unseen)))
        # All problems at once: an agent that hears about one mistake per attempt runs out of attempts.
        problems = []
        names = unknown_names([draft.title, *(claim.text for claim in (*draft.facts, *draft.calculations))], self.session.words)
        if names:
            problems.append(say(f"No source has these names: {', '.join(names)}. Call the company what the tool calls it", f"Этих имён нет ни в одном источнике: {', '.join(names)}. Назови компанию так, как её называет инструмент"))
        bad = ungrounded_numbers([draft.title, *(claim.text for claim in draft.calculations)], self.session.numbers)
        if bad:
            problems.append(say(f"No tool returned these numbers: {', '.join(bad)}. Remove them or get them from a calculation tool", f"Этих чисел не возвращал ни один инструмент: {', '.join(bad)}. Убери их или получи через инструмент расчёта"))
        for claim in draft.facts:
            with self._repo() as repo:
                known = set().union(self.session.profile_numbers, *(numbers_in_data(item.payload) for item in repo.get_evidence(claim.evidence_refs)))
            known |= set().union(*(self.session.numbers_by_ref.get(ref, set()) for ref in claim.evidence_refs))
            bad = ungrounded_numbers([claim.text], known)
            if bad:
                problems.append(say(
                    f"Fact \"{claim.text[:120]}\": the numbers {', '.join(bad)} are not in its evidence_refs. Check that the competitor is the right one; move calculations to calculations",
                    f"Факт «{claim.text[:120]}»: чисел {', '.join(bad)} нет в его evidence_refs. Проверь, не перепутан ли конкурент; расчёты перенеси в calculations",
                ))
        if problems:
            raise InvalidInput("\n".join(problems))

    def store_analysis(self, draft: AnalysisDraft, *, question: str, provider: str) -> AgentAnalysis:
        self.check_draft(draft)
        refs = list(dict.fromkeys(ref for group in (draft.facts, draft.calculations, draft.hypotheses) for claim in group for ref in claim.evidence_refs))
        if not refs:
            raise NoData(say("An analysis without evidence is not saved", "Анализ без evidence не сохраняется"))

        russian = re.search("[а-яё]", draft.title + draft.recommendation, re.I) is not None
        sure, check, when = ("уверенность", "проверить", "если") if russian else ("confidence", "to check", "if")

        def condition(text: str) -> str:
            # A condition may come as a whole clause ("чтобы понять…", "when the sale ends"): a second "если" would break it.
            text = text.strip()
            if re.match(r"(если|чтобы|когда|после|перед|до|при|для|if|when|after|before|once|until|unless|to)\s", text, re.I):
                return text[0].lower() + text[1:]
            return f"{when} {text}"

        def cite(text: str, items: list[str]) -> str:
            return f"{text} [{', '.join(items)}]"

        with self._repo() as repo:
            # The least trustworthy source decides the label of the whole analysis.
            synthetic = any(item.payload.get("collection_method") in {"synthetic_market", "synthetic_demo"} or item.source_id in {"simulated-market", "marketforge-demo"} for item in repo.get_evidence(refs))
            analysis = AgentAnalysis(
                id=new_id("analysis"), title=draft.title, question=question, data_mode="synthetic" if synthetic else "live",
                facts=[cite(item.text, item.evidence_refs) for item in draft.facts],
                calculations=[cite(item.text, item.evidence_refs) for item in draft.calculations],
                hypotheses=[cite(f"{item.text} ({sure}: {item.confidence}; {check}: {item.how_to_check})", item.evidence_refs) for item in draft.hypotheses],
                recommendation=draft.recommendation, next_actions=[f"{item.action} — {condition(item.condition)}" for item in draft.next_actions],
                assumptions=draft.assumptions, unknowns=draft.unknowns, evidence_refs=refs, provider=provider, run_mode="agent",
                run_id=self.session.run_id, significant_change=draft.significant_change, created_at=now_utc(),
            )
            repo.save_analysis(analysis)
        if self.session.compared_snapshot:
            self.state.mark_reviewed(self.session.compared_snapshot)
        return analysis


class _OpenRepository:
    """One Repository per tool call: SQLite connections must not cross worker threads."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def __enter__(self) -> Repository:
        self._repo = Repository(self._path)
        return self._repo

    def __exit__(self, *_: object) -> None:
        self._repo.close()


@dataclass(frozen=True)
class ToolSpec:
    name: str
    handler: Callable[..., Any]
    cost: Literal["local", "network"]
    risk: Literal["read", "writes_agent_state", "writes_market_history"]
    used_by: frozenset[str]  # "research", "monitor", "mcp"

    @property
    def description(self) -> str:
        return (self.handler.__doc__ or self.name).strip()

    @property
    def argument_help(self) -> dict[str, str]:
        """Descriptions from the "Args:" part of the docstring."""
        return dict(re.findall(r"^\s+(\w+): (.+)$", self.description.partition("Args:")[2], re.MULTILINE))


def tool_registry(box: MarketToolbox) -> list[ToolSpec]:
    def spec(handler, cost, risk, used_by) -> ToolSpec:
        return ToolSpec(handler.__name__, handler, cost, risk, frozenset(used_by.split()))

    return [
        spec(box.get_business_profile, "local", "read", "research monitor mcp"),
        spec(box.search_web, "network", "writes_agent_state", "research monitor mcp"),
        spec(box.read_page, "network", "writes_agent_state", "research monitor mcp"),
        spec(box.validate_candidate_relevance, "local", "writes_agent_state", "research mcp"),
        spec(box.list_candidates, "local", "read", "research mcp"),
        spec(box.propose_watchlist, "local", "writes_agent_state", "research mcp"),
        spec(box.get_watchlist, "local", "read", "research monitor mcp"),
        spec(box.run_market_scan, "network", "writes_market_history", "mcp"),
        spec(box.get_changes, "local", "read", "monitor mcp"),
        spec(box.get_price_history, "local", "read", "monitor mcp"),
        spec(box.calculate_business_impact, "local", "read", "monitor mcp"),
        spec(box.calculate_price_scenarios, "local", "read", "monitor mcp"),
        spec(box.get_evidence, "local", "read", "monitor mcp"),
        spec(box.list_analyses, "local", "read", "monitor mcp"),
        spec(box.get_analysis, "local", "read", "mcp"),
        spec(box.save_analysis, "local", "writes_agent_state", "mcp"),
        spec(box.list_agent_runs, "local", "read", "mcp"),
        spec(box.get_agent_run, "local", "read", "mcp"),
    ]
