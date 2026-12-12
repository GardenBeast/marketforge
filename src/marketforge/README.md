# MarketForge implementation

This package contains the current hackathon vertical slice. The public entry point is the `marketforge` CLI (or `python -m marketforge.cli`); reusable application workflows live in `workflows/`.

Implemented: business profile, DuckDuckGo Lite public search, candidate relevance ranking (lexical baseline with optional OpenAI-compatible LLM ranker), human-confirmed watchlist, live page/search-snippet observations, evidence and SQLite snapshots, change detection, transparent business-impact calculations, and rule-based or optional LLM analysis.

Important limits: the public HTML connector is experimental; websites can block requests and its snippets are incomplete proxies. There is no confirmed marketplace integration, sales estimate, market-wide coverage, UI, MCP server, or unattended scheduler. The LLM adapter is optional and must be configured via environment variables; no provider call is bundled with offline tests.

A dedicated offline demo runner is available at `demo/run_demo.py`; it uses an explicitly fictional source with a scripted price change and does not call the network. Use `README.md` at the repository root for installation and run instructions.
