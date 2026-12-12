# MarketForge (working title)

**AI-powered market and commerce intelligence for businesses, with a selectable AI provider.**

MarketForge aims to help a business understand its market, products, competitors, customer feedback, and economic signals in one place. It should maintain local history, explain findings with evidence, and support both a dedicated product interface and access from external agents through MCP (with A2A as a possible future integration).

The AI provider is a replaceable reasoning layer—not the product itself. Users should be able to connect a provider such as Anthropic, OpenAI, Gemini, or a local model, subject to supported integrations and their own credentials.

## Product direction

The north star is broader than an Amazon/Helium 10 clone: connect marketplace and other online/offline sources, preserve an evolving history of the market, and help users make business decisions. Potential users include business operators and investors.

Potential capabilities include:

- market, niche, and trend research;
- product and competitor monitoring across markets;
- company and competitor economics;
- review and customer-sentiment analysis;
- alerts for meaningful changes such as sharp price moves or emerging trends;
- assessment of niche-entry opportunities;
- investigation signals for practices such as dumping or synchronized pricing (signals for human review, never unsupported accusations);
- sourced explanations for conclusions and recommendations;
- an investor-oriented analysis mode;
- local history of source data, changes, and past analyses;
- user-selected AI providers;
- a dedicated MarketForge interface and agent integrations via MCP; A2A is exploratory.

## Differentiation hypotheses

These are hypotheses to validate, not proven claims of uniqueness:

1. **Cross-source market memory:** normalize data from multiple marketplaces and other sources into one local, time-aware history.
2. **Business-specific reasoning:** interpret changes against the user's own product, economics, goals, and constraints—not generic market summaries.
3. **Evidence-linked analysis:** make each finding traceable to source, timestamp, observed change, calculation, assumption, and confidence.
4. **Decision support:** compare possible responses and their economic implications; distinguish facts, calculations, assumptions, and model-generated hypotheses.
5. **User-owned AI brain:** let the user select the reasoning provider instead of binding the product to a proprietary AI model.
6. **Agent interoperability:** expose useful market context and operations to external orchestrators through MCP; consider A2A only if it adds concrete value.

These differentiators must be validated against existing products before being presented as unique market facts.

## Hackathon constraint

The full vision is far too large for a 48-hour build. The first implementation must be a narrow, reproducible vertical slice with a clearly stated data source, user, decision, and measurable demo outcome. Do not claim broad marketplace coverage, accurate sales estimates, collusion detection, or investment-grade conclusions unless those capabilities are actually implemented and supported by evidence.

## Current implementation (hackathon MVP)

Implemented as a narrow vertical slice: business profile → public-web candidate discovery → explicit user selection → local watchlist → live scan/snapshot/evidence → business analysis. Search currently uses DuckDuckGo Lite HTML and extracts public result titles, URLs, snippets; individual sites may block direct access, in which case a current matching search snippet can be stored with an explicit low-quality limitation. This is a small experimental connector, not marketplace-wide coverage or a guaranteed source.

- Python 3.11+, `uv`, Pydantic, SQLite; CLI is the current interface.
- Rule-based analysis works without credentials. Optional OpenAI-compatible ranking/synthesis reads `MARKETFORGE_API_KEY`, `MARKETFORGE_BASE_URL`, and `MARKETFORGE_MODEL` from the environment. The provider adapter is implemented but a real credentialed provider call has not been verified in this repository session.
- The user explicitly chooses candidate IDs before they are added to the watchlist.
- Local data defaults to `data/marketforge.sqlite` (gitignored). Do not put API keys or real customer data in the repository.
- UI, MCP server, scheduled monitoring, investor mode, sentiment analysis, and multi-marketplace integrations are not implemented in this slice.

### Run

```bash
uv sync --extra test
uv run pytest -q
uv run python -m marketforge.cli --help
uv run python -m marketforge.cli --db data/marketforge.sqlite
```

For a deterministic offline demo, use the dedicated runner and an isolated database. The fixture is explicitly synthetic and shows a scripted price change on the second scan:

```bash
uv run python demo/run_demo.py --db data/marketforge-demo.sqlite  # discovery; no watchlist change
uv run python demo/run_demo.py --db data/marketforge-demo.sqlite  # confirm scripted demo watchlist + baseline snapshot
uv run python demo/run_demo.py --db data/marketforge-demo.sqlite  # third run shows the scripted change
```

First run prints candidate IDs and does not modify the watchlist. Inspect candidates, then rerun with explicit IDs, for example:

```bash
uv run python -m marketforge.cli --db data/marketforge.sqlite --select candidate:ID1,candidate:ID2
```

The exact IDs must come from discovery output. The next run fetches observations, stores a timestamped snapshot, and prints an evidence-linked analysis. If the search endpoint or candidate pages are inaccessible, the CLI reports the source limitation rather than presenting a successful market analysis.

See [`AGENTS.md`](AGENTS.md), the [product brief](docs/PRODUCT_BRIEF.md), [work plan](docs/WORK_PLAN.md), [architecture skeleton](docs/ARCHITECTURE_SKELETON.md), and [MCP integration proposal](docs/MCP_INTEGRATION.md). The MCP document remains a team contract/proposal; the adapter is not shipped by this implementation.
