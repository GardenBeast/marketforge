# Reproducible offline demo

This demo uses the deterministic `DemoConnector`: fictional companies/prices only, no network, no LLM. Its reports are rule-based, evidence-linked fixture output—not live market intelligence or an LLM analysis.

Use a fresh ignored database for a clean run (for example `data/marketforge-demo.sqlite`; `*.sqlite` and `/data/` are gitignored):

```bash
uv run python demo/run_demo.py --db data/marketforge-demo.sqlite
uv run python demo/run_demo.py --db data/marketforge-demo.sqlite --confirm-demo-watchlist
uv run python demo/run_demo.py --db data/marketforge-demo.sqlite
```

1. The first command creates the synthetic profile, discovers three fictional candidates and stops before changing the watchlist.
2. Review the candidates, then pass `--confirm-demo-watchlist` to explicitly add only these demo candidates and save the first baseline scan plus rule-based analysis.
3. Run the last command again to create another snapshot and show the scripted 13.36% Nordline price decrease, calculations, hypotheses, evidence references, history count and limitations.

Both scans use a deterministic rule-based report; the output says `rule-based` and does not claim an LLM request was made. Findings include the synthetic-data warning, explicit unknowns and evidence refs.

The runner refuses databases containing a profile that differs from the fixed demo profile, non-synthetic snapshots, non-demo candidates or candidate records that do not exactly match the known fixture. It does not overwrite those records. Use an isolated, empty DB for this scenario. To restart, remove only the demo DB you chose, then run the sequence again. Do not point it at a real or shared MarketForge database.

The same workflow can be exercised with `uv run python -m marketforge.cli --db data/marketforge-rule-demo.sqlite --no-network`: discovery shows the candidates; repeat with `--select candidate:demo-nordline,candidate:demo-velora,candidate:demo-boreal` to confirm the explicit selection and scan; repeat again to show the change. This separate legacy CLI uses synthetic fixture data and rule-based analysis too.
