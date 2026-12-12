# MarketForge implementation

Two entry points: `marketforge-agent` (the LLM agent, the product path) and `marketforge` (the earlier rule-based CLI).

| Package | Responsibility |
|---|---|
| `agent/` | `AgentOrchestrator` owns the decision loop, `tools.py` is the single tool registry, `state.py` keeps runs, steps, proposals and locks, `grounding.py` checks numbers, `skill/SKILL.md` holds the rules the agent follows |
| `mcp/` | MCP server over the same registry; contains no market logic |
| `scheduler/` | the scheduled job and the commands for Windows Task Scheduler and cron |
| `sources/` | public web connector, fictional market for demos and tests, parsing, URL safety |
| `storage/` | market history in SQLite: profile, watchlist, snapshots, evidence, analyses |
| `workflows/`, `detection/`, `analysis/` | scan, comparison and calculations; deterministic, no LLM |
| `intelligence/` | rule-based analysis and the simple provider adapter of the earlier CLI |

Agent state and market facts share one SQLite file but not tables: deleting every `agent_*` table loses no market history.

Installation, commands and limits are in the root `README.md`.
