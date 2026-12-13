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

MarketForge is an LLM agent that researches a market. The agent decides what to search, which pages to read, who is a real competitor and what a change means. Python gives it tools that fetch, store, calculate and check. A human approves the list of competitors.

```text
business profile -> agent searches, reads, judges -> human confirms the watchlist
   -> scheduled snapshot -> changes since the last analysed snapshot -> agent explains, with evidence
```

What works now:

- **Research:** several different queries, page reading, a recorded judgement with a reason for every candidate, duplicates of one business merged.
- **Monitoring:** timestamped snapshots, price, rating and review changes, margin scenarios, an analysis that separates facts, calculations, hypotheses and unknowns.
- **Checks on the agent:** every claim needs evidence returned by a tool. A number in the title, facts or calculations that no tool returned is rejected.
- **Journal:** every step with its reason and result, the model used, the budget spent, the final status.
- **Schedule:** Windows Task Scheduler or cron, with a lock, a timeout, retries, notifications and a dry run.
- **MCP server:** the same 18 tools for any external agent, over stdio or HTTP.

What does not: there is no marketplace API integration, sales estimate, market-wide coverage or sentiment analysis. Some large shops refuse automated requests; MarketForge reports that and does not work around it. `marketforge` uses a scrolling terminal workspace with persistent console output; the earlier fullscreen Textual interface remains available in the code but is not the installed entry point.


## Install and launch

Python 3.11+ and [`uv`](https://docs.astral.sh/uv/) are required. In a fresh checkout use:

```bash
uv sync --extra test
uv run pytest -q
uv tool install --editable .
```

Run `uv run marketforge --source simulated` for a separate fictional-market database, or `uv run marketforge` for live public-page research from a source checkout. Type `/help` in the app for workflows. `--db <path>` selects a custom database and disables source switching. `uv run python demo/run_demo.py --db data/marketforge-demo.sqlite` starts the deterministic offline demo; follow the explicit-confirmation steps in [`demo/README.md`](demo/README.md).

The `marketforge` command uses a compact scrolling terminal workspace with a persistent project summary, command history, clear run status and a normal prompt. Profile, provider/model, endpoint and hidden-key setup reuse the saved local settings and OS credential manager. The earlier fullscreen Textual app remains available in the source but is not the installed launcher.

Inside the app, `/model` shows all providers, `/model google:<model>` switches and checks the connection at once, and each provider keeps its own key. `/base-url off` removes an address of your own. Ctrl+C stops the current run, not the app.

Screens and reports are in English by default. `MARKETFORGE_LANGUAGE=русский` switches both to Russian; any other language changes only the reports. Put it into `--env-file` for scheduled runs: a scheduler does not see the variables of your terminal. The Textual app, `marketforge-cli` and the rules the agent reads are still in Russian.

`marketforge-agent` remains the headless agent CLI; `marketforge-cli` or `python -m marketforge.cli` remains the earlier rule-based CLI.

### Three modes, never mixed

| Mode | How to start | What it is |
|---|---|---|
| Live agent | `marketforge` | LLM and public web pages; choose the provider inside the app |
| Synthetic market | `marketforge --source simulated` | the same agent and LLM on a fictional market; every result is marked `synthetic` |
| No LLM | happens when the provider fails | the snapshot is kept, the run says `agent_unavailable`, no analysis is written |

Live and synthetic data live in separate databases by default.

### Choose a model

```bash
uv run marketforge-agent model set                      # asks for provider, key and model
uv run marketforge-agent model set groq:<model>         # the same without the first question
uv run marketforge-agent model list openrouter          # models your key can use
uv run marketforge-agent model check                    # is the service reachable, the key accepted, the model there; free
uv run marketforge-agent model check --call             # plus one tiny request that proves the model can call tools
```

| Provider | Key variable | Checked so far |
|---|---|---|
| `anthropic`, `openai`, `google`, `openrouter`, `groq`, `deepseek` | `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GOOGLE_API_KEY` or `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `DEEPSEEK_API_KEY` | the real service was reached and refused a wrong key; no run with a valid key yet |
| `ollama` | none | full agent runs on a local model |
| `custom` with `--base-url` | `MARKETFORGE_API_KEY` | full agent runs through an OpenAI-compatible gateway with Claude and Gemini model names; HTTPS is required except on localhost |

The key is typed hidden, kept in the OS credential storage under the name of its provider, and sent only to that provider. The choice is shared with the `marketforge` app and the scheduled job. `MARKETFORGE_MODEL` in the environment or in `--env-file` replaces the saved choice completely. The agent needs a model that supports tool calling.

### Try the agent

With a model chosen above, `--env-file .env` is optional in these commands.

```bash
uv run marketforge-agent --source simulated profile --name "Sever" --product "winter jacket for women" --niche "outerwear for women" --region Russia --unit-cost 3100 --current-price 6790 --goal "margin of at least 50%"
uv run marketforge-agent --source simulated --env-file .env research
uv run marketforge-agent --source simulated confirm <proposal id printed by research>
uv run marketforge-agent --source simulated --env-file .env monitor   # first snapshot, the baseline
uv run marketforge-agent --source simulated --env-file .env monitor   # now there are changes to explain
uv run marketforge-agent --source simulated runs                      # journal
```

Remove `--source simulated` to work with real public pages.

### Run it on a schedule

```bash
uv run marketforge-agent --env-file .env job run --dry-run              # checks settings, no network, no LLM call
uv run marketforge-agent --env-file .env schedule install --every 12    # prints the command, changes nothing
uv run marketforge-agent --env-file .env schedule install --every 12 --apply
```

The scheduled and manual `job run` commands use the same `AgentOrchestrator.monitor` path, so lock, timeout, retry and journal behavior are shared. Windows uses Task Scheduler (`schtasks`) and a generated short `.cmd` launcher; macOS/Linux use cron. The generated task only runs while the machine is awake. Inspect the printed command first: `--apply` modifies the system scheduler. A dry run verifies configuration is present, **not** that the provider endpoint or credentials can complete a real request.

### Connect your own AI agent (MCP)

Your Claude, Cursor or any MCP client can use MarketForge as its market memory. Fill an empty database with the fictional market first, so there is something to ask about:

```bash
uv run marketforge-agent --source simulated seed-demo
```

Claude Desktop (`claude_desktop_config.json`) and other clients that start a local server:

```json
{
  "mcpServers": {
    "marketforge": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/to/marketforge", "run", "marketforge-agent", "--source", "simulated", "mcp"]
    }
  }
}
```

Over HTTP:

```bash
uv run marketforge-agent --source simulated mcp --http --port 8000
claude mcp add --transport http marketforge http://127.0.0.1:8000/mcp   # Claude Code
```

Then ask: "What changed at my competitors and what should I do?"

For a public address always add `--read-only`: it leaves 12 tools that cannot write or reach the network. Without it anyone who opens the address could write to your database, so the server refuses to start on any other address than this computer. [`render.yaml`](render.yaml) describes such a server for Render. Ours is live at [marketforge-mcp.onrender.com](https://marketforge-mcp.onrender.com): open it in a browser, or add `https://marketforge-mcp.onrender.com/mcp` to your agent. It shows the fictional market and may need a minute to wake up. An external agent can propose a watchlist but cannot confirm it.

### Earlier rule-based CLI

`uv run python -m marketforge.cli` and `demo/run_demo.py` still work without an LLM. Their reports are templates marked `rule_based`, not agent analysis.

The terminal app stores SQLite data under the per-user application-data directory; the headless CLI defaults to `data/` (gitignored). Do not put API keys or real customer data in the repository.

See [`AGENTS.md`](AGENTS.md), the [product brief](docs/PRODUCT_BRIEF.md), [work plan](docs/WORK_PLAN.md), [architecture skeleton](docs/ARCHITECTURE_SKELETON.md), [MCP integration](docs/MCP_INTEGRATION.md) and, in Russian, [agent, MCP and UI integration answers](docs/ANSWERS_FROM_BARYCH_RU.md).
