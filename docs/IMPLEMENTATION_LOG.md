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

## Providers and MCP audit (2026-12-13, branch `night/barych-core`)

Added: `marketforge-agent model` (`show`, `list`, `set`, `check`), one provider registry in `agent/providers.py`, tests of the MCP server as a separate process.

Problems found, each fixed with a regression test:

- A key entered with `/key` in the app was ignored for Anthropic and Google: the agent looked only at `ANTHROPIC_API_KEY` and `GOOGLE_API_KEY`.
- Settings saved by the app were invisible to `marketforge-agent`, and so to the scheduled job.
- After a provider change the old key could be sent to the new provider. Keys with a known prefix are now stopped before sending, and `model set` keeps a separate key for each provider.
- On macOS and Linux the UI tests wrote to the real `~/.config/MarketForge`, and three of them failed. `tests/conftest.py` isolates every test.
- MCP: see section 12 of [`MCP_INTEGRATION.md`](MCP_INTEGRATION.md).

- A full monitoring run on a local model showed three flaws in the answer: a competitor's price labelled "current price", a broken phrase in the next steps, and a margin comparison with a competitor whose costs are unknown. The first two are now checked or built by code. The third is only a rule in the agent skill: code cannot catch such a claim when it has no numbers.
- A run that ended as `invalid_output` did not say why the answer was refused. Every refused answer is now a journal step `check_answer` with the reason, without the whole answer.
- That journal showed a local model sending an empty `facts` list four times in a row. The field is now required in the schema, and the refusal shows what to add. The next run completed after one correction.
- A second reading of this branch found more ways for a key to reach the wrong owner, all reproduced with fake keys first: the OpenAI key went to a server of your own given as `openai:` with an address; a key saved for one such server was offered to another; listing OpenAI models used an unrelated address from the environment. A key pasted instead of a model name was printed. Keys now belong to a provider and an address together.
- Price scenarios returned a meaningless sales change when the current price was already below cost. Each scenario now also carries its meaning in words, written by code.
- A local model invented a competitor, "Ullrich". Its invented price was refused, but the sentence "Ullrich did not change its price" reached the saved analysis with a real source attached. Names in Latin letters inside Russian titles, facts and calculations must now come from tool results. Replayed over the three saved answers of that model, the rule finds "Ullrich" and nothing else. English reports and names in Cyrillic are not checked.
- The answer check named one mistake per attempt, and a run has only a few attempts. It now lists the wrong names and numbers of an answer together.

Notes for the terminal UI from this branch are resolved in the integration below.

Verified by running: 165 tests on macOS, Python 3.12; the real Anthropic, OpenAI, Google, OpenRouter, Groq and DeepSeek services refuse a wrong key and the reason is shown; `model check --call` with a local Ollama model (18 s); six full monitoring runs on the fictional market with the same model on a 24 GB Mac. Three completed (578, 274 and 531 s), two ended as `invalid_output` before `facts` became required, and one was stopped on purpose when swap grew by 781 MB: the run kept its snapshot and reported `agent_unavailable`. The code changed between runs, so this is not a measured success rate, and no run was made after the name check was added.

Verified in clean environments: the suite on Python 3.11 and 3.13, before the name check was added (163 tests).

Known weakness: the checks prove that a number or a name came from a tool, not that it is explained correctly. One answer called a 15.9% change in required sales volume "revenue"; price scenarios now carry their meaning in words to make this less likely.

Not verified: any cloud model with a valid key, the credential storage with a real key, Windows.

## Integration (2026-12-13, branch `integration/final`)

`nightwork-andrew` (`70cbeca`) and `night/barych-core` (`cb72f61`) are merged; the only conflict was in this file. Fixed after the merge, each with a test:

- Ctrl+C during a run or a form closed the app with a traceback, and the run stayed `running` in the journal. Now the command stops, the app stays, the run is closed as `failed` with the reason, and no lock is left.
- `/model` accepted four providers of eight. An address set with `/base-url` could not be removed, which blocked Claude and Gemini, and the key of the previous provider could go to that address. Model, address and key now change together, and the connection is checked at once.
- A command was printed up to three times with empty frames.
- The interface was only in Russian. English is now the default for screens, journal, errors, the offline demo and the fictional market; see `marketforge/language.py`.
- The fictional market answered only Russian queries, so an English profile found nothing. Keywords now cover both languages; addresses, numbers and events are the same.
- The number check read "6,990" as 6.99, so a correct English report would have been refused as invented.

Verified by running: 190 tests on macOS with Python 3.11, 3.12 and 3.13; the offline demo in English, all three steps; research, confirmation, two snapshots and Ctrl+C in a pseudo-terminal with a scripted model.

Not verified: an English report by a real model, any cloud model with a valid key, Windows after the merge.

Still in Russian: the Textual app, the old `marketforge-cli`, and the agent rules in `SKILL.md`.

### Runs with a real model (2026-12-13, afternoon)

The provider was `custom`: an OpenAI-compatible gateway with a valid key, which was stored in the macOS keychain. The whole English cycle on the fictional market (research, confirmation, two snapshots, analysis) finished with the models the gateway calls `claude-haiku-5-5` and `gemini-3.8-flash`. We cannot check from the outside which model really answers behind a gateway.

| Step | `gemini-3.8-flash` | `claude-haiku-5-5` |
|---|---|---|
| Research | 126 s | 247 s |
| First snapshot | 101 s | 234 s |
| Second snapshot | 198 s | 83 s |

One run per model; a tiny request alone took from 7 to 33 seconds, so most of this is the gateway. Both reports found the 15.02% price cut, the margin of 47.81% when matching it, the clearance date and the two sizes left, and advised against matching. `gpt-6-luna` was refused by the gateway at the first request; the cause was not investigated.

Still not verified: the six named providers with a valid key, live public pages with this model, Windows after the merge.
