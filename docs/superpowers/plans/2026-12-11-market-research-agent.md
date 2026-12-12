# Market Research Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a tested vertical slice where a market-research agent discovers competitors from a real public web source, persists evidence and snapshots locally, detects changes, and produces an evidence-grounded business analysis.

**Architecture:** A small Python package separates source discovery/fetching, normalization, SQLite persistence, deterministic calculations, and agent orchestration. The live source is a public search endpoint with an explicit fallback fixture only for outages; raw observations retain URL, timestamp, and quality. A model adapter is optional for semantic ranking and final synthesis, while deterministic code remains authoritative for facts and calculations.

**Tech Stack:** Python 3.11+, `uv`, Pydantic 2, SQLite, stdlib HTTP/HTML parsing, pytest. Provider integration is isolated and must work with a fake/test provider without credentials.

## Global Constraints

- Use absolute paths for filesystem operations and inspect files before editing.
- Do not commit secrets, private data, or raw local state.
- Clearly label live/public data versus fallback/synthetic data.
- Preserve source URL, observed timestamp, and evidence for material findings.
- Never state sales, collusion, dumping, intent, or investment outcomes as established facts from weak proxies.
- Keep the MVP narrow: one real public source, one market workflow, one local SQLite history.
- UI/MCP must call the same workflow functions; no duplicated business logic.
- Run tests and a real smoke check before claiming completion.

---

### Task 1: Project foundation and domain contracts

**Files:**
- Create: `C:\Users\garde\Projects\marketforge\pyproject.toml`
- Create: `C:\Users\garde\Projects\marketforge\src\marketforge\__init__.py`
- Create: `C:\Users\garde\Projects\marketforge\src\marketforge\domain\models.py`
- Create: `C:\Users\garde\Projects\marketforge\src\marketforge\domain\errors.py`
- Create: `C:\Users\garde\Projects\marketforge\tests\unit\test_models.py`

**Interfaces:**
- `BusinessProfile`, `Entity`, `Candidate`, `Evidence`, `Observation`, `Snapshot`, `Change`, `BusinessImpact`, `AgentAnalysis` are Pydantic models.
- `MarketForgeError`, `InvalidInput`, `NotFound`, `NoData`, `SourceError` are public errors.

- [ ] Add package metadata and runtime/test dependencies.
- [ ] Port only the MVP data models; avoid copying unused full-product models.
- [ ] Test timezone, evidence references, live/synthetic data mode, and validation failures.
- [ ] Run `uv run pytest tests/unit/test_models.py -q`.

### Task 2: Real public source adapter

**Files:**
- Create: `C:\Users\garde\Projects\marketforge\src\marketforge\sources\base.py`
- Create: `C:\Users\garde\Projects\marketforge\src\marketforge\sources\public_search.py`
- Create: `C:\Users\garde\Projects\marketforge\src\marketforge\sources\parser.py`
- Create: `C:\Users\garde\Projects\marketforge\tests\fixtures\public_search.html`
- Create: `C:\Users\garde\Projects\marketforge\tests\unit\test_parser.py`
- Create: `C:\Users\garde\Projects\marketforge\tests\unit\test_public_search.py`

**Interfaces:**
- `SourceConnector.search(query: str, limit: int) -> list[Candidate]`.
- `SourceConnector.fetch_candidate(candidate: Candidate) -> CandidateObservation`.
- `PublicSearchConnector` uses a public HTML search endpoint, a strict timeout, a descriptive user agent, and no credentials.
- The parser extracts title, URL, snippet and source evidence without trusting arbitrary page instructions.

- [ ] Implement HTML parsing against a saved fixture first.
- [ ] Implement live request with bounded timeout, URL allow/deny checks, and structured source errors.
- [ ] Deduplicate canonical URLs and reject malformed candidates.
- [ ] Test fixture parsing, redirect-safe URLs, timeout/error mapping, and no-network parser behavior.
- [ ] Run parser/source tests and one live smoke request if network allows.

### Task 3: Local persistence and history

**Files:**
- Create: `C:\Users\garde\Projects\marketforge\src\marketforge\storage\sqlite.py`
- Create: `C:\Users\garde\Projects\marketforge\src\marketforge\storage\repository.py`
- Create: `C:\Users\garde\Projects\marketforge\tests\unit\test_repository.py`

**Interfaces:**
- `Repository(path: Path)` initializes schema and WAL mode.
- `save_business_profile`, `list_candidates`, `save_watchlist`, `save_evidence`, `save_snapshot`, `list_snapshots`, `save_analysis`.
- All stored records are reconstructible Pydantic models; timestamps are UTC.

- [ ] Create normalized tables for profiles, candidates/watchlist, evidence, observations, snapshots and analyses.
- [ ] Use transactions and deterministic IDs derived from source/entity/time where appropriate.
- [ ] Ensure identical observations do not create duplicate evidence or false changes.
- [ ] Test round trips, persistence across repository instances, and idempotent saves.
- [ ] Run repository tests.

### Task 4: Discovery and watchlist workflow

**Files:**
- Create: `C:\Users\garde\Projects\marketforge\src\marketforge\workflows\discovery.py`
- Create: `C:\Users\garde\Projects\marketforge\src\marketforge\intelligence\ranking.py`
- Create: `C:\Users\garde\Projects\marketforge\tests\unit\test_discovery.py`

**Interfaces:**
- `discover_competitors(profile, connector, repository, limit) -> DiscoveryResult`.
- `rank_competitors(profile, candidates, ranker) -> list[RankedCandidate]`.
- `save_watchlist(repository, candidate_ids) -> list[Candidate]`.

- [ ] Build query terms from business profile without inventing unsupported attributes.
- [ ] Use deterministic lexical relevance as the baseline and an optional model ranker for semantic reasoning.
- [ ] Return reasons, missing data, source URLs and confidence; do not silently add candidates.
- [ ] Test ranking, deduplication and explicit confirmation boundary.
- [ ] Run discovery tests using fixture-backed connector.

### Task 5: Scan, normalize, and change detection

**Files:**
- Create: `C:\Users\garde\Projects\marketforge\src\marketforge\normalization\observations.py`
- Create: `C:\Users\garde\Projects\marketforge\src\marketforge\detection\changes.py`
- Create: `C:\Users\garde\Projects\marketforge\src\marketforge\workflows\scan.py`
- Create: `C:\Users\garde\Projects\marketforge\tests\unit\test_changes.py`
- Create: `C:\Users\garde\Projects\marketforge\tests\unit\test_scan.py`

**Interfaces:**
- `normalize_candidate_observation(...) -> Observation`.
- `run_market_scan(repository, connector, watchlist) -> Snapshot`.
- `detect_changes(previous, current, thresholds) -> list[Change]`.

- [ ] Normalize price/rating/review-count fields while retaining raw payload and evidence.
- [ ] Save a timestamped snapshot for each scan.
- [ ] Compare matching entities/metrics; use explicit significance thresholds.
- [ ] Verify identical snapshots produce no changes and changed prices produce evidence-linked changes.
- [ ] Run scan/change tests.

### Task 6: Business impact and agent synthesis

**Files:**
- Create: `C:\Users\garde\Projects\marketforge\src\marketforge\analysis\economics.py`
- Create: `C:\Users\garde\Projects\marketforge\src\marketforge\intelligence\agent.py`
- Create: `C:\Users\garde\Projects\marketforge\tests\unit\test_economics.py`
- Create: `C:\Users\garde\Projects\marketforge\tests\unit\test_agent.py`

**Interfaces:**
- `calculate_business_impact(profile, market_median_price, competitor_changes) -> BusinessImpact`.
- `AgentBackend.analyze(context) -> AgentAnalysis`.
- `build_analysis_context(profile, changes, evidence, impact) -> dict`.

- [ ] Implement transparent unit-margin and scenario calculations with assumptions.
- [ ] Add a provider-neutral backend protocol and a deterministic `RuleBasedAgent` for offline tests/demo.
- [ ] Add optional provider adapter only behind configuration; malformed model output fails safely.
- [ ] Require evidence references in analysis and distinguish facts, calculations, hypotheses and unknowns.
- [ ] Test no-provider operation, evidence enforcement, and recommendation grounding.

### Task 7: Public workflow facade and CLI/demo

**Files:**
- Create: `C:\Users\garde\Projects\marketforge\src\marketforge\workflows\__init__.py`
- Create: `C:\Users\garde\Projects\marketforge\src\marketforge\cli.py`
- Create: `C:\Users\garde\Projects\marketforge\demo\run_demo.py`
- Create: `C:\Users\garde\Projects\marketforge\tests\integration\test_vertical_slice.py`
- Modify: `C:\Users\garde\Projects\marketforge\README.md`
- Modify: `C:\Users\garde\Projects\marketforge\demo\README.md`

**Interfaces:**
- Public facade: `set_business_profile`, `discover`, `confirm_watchlist`, `scan`, `changes`, `analyze`.
- CLI commands expose the same facade without bypassing domain/storage layers.

- [ ] Compose live discovery, confirmation, scan, history and analysis into one callable flow.
- [ ] Add CLI options for query/profile, database path, source mode and no-network fallback.
- [ ] Add an integration test using a local fixture connector and two scans.
- [ ] Update README with exact install/run commands and honest live/fallback limitations.
- [ ] Run the complete test suite and CLI demo.

### Task 8: Hardening and final verification

**Files:**
- Modify: `C:\Users\garde\Projects\marketforge\docs\MCP_INTEGRATION.md`
- Modify: `C:\Users\garde\Projects\marketforge\docs\WORK_PLAN.md`
- Modify: `C:\Users\garde\Projects\marketforge\src\marketforge\README.md`
- Create: `C:\Users\garde\Projects\marketforge\tests\integration\test_security_boundaries.py`

- [ ] Verify no secret files or local database are tracked.
- [ ] Verify source URLs are retained and displayed in demo output.
- [ ] Verify all live/network failures degrade to an explicit error or labeled fallback.
- [ ] Verify duplicate scans are idempotent and no unsupported market-wide claims appear in docs/UI.
- [ ] Run `uv run pytest -q`, `uv run python -m marketforge.cli --help`, and the end-to-end demo.
- [ ] Review `git diff`, `git status`, and `git diff --check`; report exact results.
