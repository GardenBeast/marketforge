# Hackathon implementation log

> Update, 2026-12-12, branch `feature/agent-orchestrator`: the LLM agent, MCP server and scheduler now exist; see [Agent, MCP and schedule](#agent-mcp-and-schedule-2026-12-12) at the end. The sections before it describe the earlier rule-based slice.

> The notes below are historical implementation records. Current work continues on `feature/agent-orchestrator`; no commits have been created.

## Completed vertical slice

- Python/uv project with Pydantic domain models, SQLite repository, workflow facade, CLI, and unit/integration tests.
- DuckDuckGo Lite HTML search for public candidate discovery; result parsing, deduplication, safe URL validation, bounded HTTP, safe redirect validation, and structured errors.
- Optional direct-page observation with current search-result snippet fallback. Fallback observations are labeled and analysis limitations disclose that snippets may be incomplete.
- Candidate relevance ranking via lexical baseline or optional OpenAI-compatible JSON ranker. Watchlist changes require explicit candidate IDs; confirmation is transactionally all-or-nothing.
- Evidence-linked observations/snapshots, change detection, deterministic business-impact calculations, rule-based analysis, and optional OpenAI-compatible synthesis. First-run analysis explicitly says that there is no prior snapshot and cannot claim no changes.
- A deterministic offline demo runner provides three fictional competitors and a scripted 13.36% price decrease between scans. It prints a prominent synthetic-data warning and makes no network calls.
- Candidate confirmations now record an optional timezone-aware UTC timestamp in addition to the confirmed status; rediscovery preserves both status and original confirmation time.
- Data mode flows from source connector to snapshots and analyses; synthetic/fallback data is not silently labeled live.
- Documentation updated to separate implemented behavior from planned UI/MCP/investor/multi-source features.

## Verification history (current session)

- Live request to DuckDuckGo Lite returned 5 public Sportmaster results for a Russian winter-jacket query. The search observation is bounded to public search results, not full market coverage.
- A Sportmaster direct-page request returned HTTP 401. A follow-up domain+product search produced a current matching result snippet; CLI stored one observation and labeled it `search_snippet_fallback`, with a limitation that numeric fields may be missing/incomplete.
- A subsequent scan attempt did not produce observations because both direct page and fallback search were blocked/empty; CLI correctly printed the limitation and refused to generate market analysis from an empty snapshot.
- Baseline suite was 18 passing before hardening. New regressions exposed: missing Candidate import in ranking tests, first-scan false claim of no change, raw CLI traceback on source failures, insecure result URLs accepted by parser, partially committed watchlist confirmation, remote HTTP provider URL accepted, and fixture data mode mislabeled live. Each was fixed with a regression test.
- Most recent full suite after last functional changes: `39 passed in 0.39s`. Compile check, CLI help, diff whitespace check, and final git status must still be rerun.
- Real credentialed LLM invocation was not possible/verified (no API key provided); provider adapter was tested with fake HTTP responses only. UI and MCP server remain unimplemented and are not represented as shipped.

## Remaining demo-critical limitations

1. Public HTML search is experimental and intermittently blocked; no persistent search-provider SLA.
2. Full-page access for the tested direct marketplace URL returned HTTP 401. Snippet-only observations have incomplete metrics and are weak evidence.
3. The deterministic offline demo runner is for demonstrating workflow behavior only; all companies/prices are fictional and its scripted changes are not market evidence.
4. No actual provider credentials were used to verify model ranking or synthesis end to end.
5. UI and MCP work owned by the teammate is not present in this local implementation snapshot; contract parity/integration needs the teammate's code and a joint test.

Do not claim the demo can always produce current observations or a live LLM answer. Before presenting, run the CLI against the exact query and machine/network to be used in the demo; if blocked, use an explicitly labeled fixture scenario rather than describing it as live.

## Agent, MCP and schedule (2026-12-12)

Added: `AgentOrchestrator` with one tool registry, agent journal and state, the agent skill, evidence and number checks, MCP server over stdio and HTTP, scheduled job for Windows Task Scheduler and cron, a fictional market with distractors, `marketforge-agent` CLI.

Problems found by running it, each fixed with a regression test:

- A snapshot taken while the LLM was down hid its price change from every later run. Comparison now starts from the last analysed snapshot.
- A killed process left its run as `running` forever. Such runs are closed as `failed`.
- Retries failed with HTTP 500 on local models whose chat template allows a system message only at the start (Qwen). Retry feedback is now sent in a form they accept.
- The agent could put an invented number in an analysis title or a research summary. Both are checked now.

- The agent gave one competitor the price of another. Numbers in a fact must now come from the sources that fact cites.
- On live shops the first number on a page was a delivery threshold, and "25.000" was read as a price of 0. The median of visible prices is used now.
- The Windows task command was longer than the 262 characters `schtasks` accepts. The task now starts a short script.

Verified by running: 94 tests; clean installs on Python 3.11 and 3.13; a full research and monitoring cycle with a real local LLM on the fictional market; research on real public websites with the same LLM; an external agent (Claude Code) working through the MCP server over HTTP.

Not verified: a cloud LLM provider inside the agent, `schtasks` on a real Windows machine, a public deployment.

## Terminal workspace (2026-12-12; launcher update 2026-12-13)

- The `marketforge` project entry point now starts the scrolling terminal workspace (`marketforge.terminal:main`) rather than the fullscreen Textual app. Textual remains in source as a separate inline interface.
- Startup shows the ASCII M and saved business/model/source status; output is appended to the normal terminal scrollback. API keys are entered hidden and stored in the OS credential manager.
- The launcher was exercised through an interactive Windows ConPTY session: startup, `/help`, `/profile` prompts/save and `/quit` completed. This is a PTY smoke test, not a visual review in the user's own terminal. A real provider request and production key handling in the user's account were not tested.
- Final verification after demo safety hardening: `uv run pytest -q` — 122 passed; `uv lock --check`, `uv run python -m compileall -q src/marketforge demo` and `git diff --check` passed. Full handoff: `docs/NIGHTWORK_ANDREW_HANDOFF.md`.
- The demo was run end to end with an isolated SQLite DB: discovery, human-gated confirmation, baseline analysis, then a second scan showing the scripted 13.36% change. The scheduler dry-run passed with a configured model identifier; it did not validate a real provider request or install a Windows task.
