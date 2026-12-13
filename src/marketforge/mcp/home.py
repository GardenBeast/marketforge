"""Web page of the public demo server.

It shows the stored fictional market through the same tools an agent calls. No LLM and no JavaScript:
the page is a window onto the tools, and the visitor's own agent does the thinking.
"""

from __future__ import annotations

from html import escape
from urllib.parse import urlparse

from marketforge.agent.tools import MarketToolbox
from marketforge.domain import Change, MarketForgeError
from marketforge.domain.agent_models import PriceHistory, PriceScenarioInput

REPOSITORY = "https://github.com/GardenBeast/marketforge"
METRICS = {"price": "Price", "rating": "Rating", "review_count": "Reviews"}
HEADERS = {
    "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
    "referrer-policy": "no-referrer",
    "x-content-type-options": "nosniff",
}

CSS = """
*{box-sizing:border-box;min-width:0}
html{scroll-padding-top:16px;-webkit-text-size-adjust:100%}
body{margin:0;background:#fff;color:#12201c;font:17px/1.55 "Inter","Segoe UI",system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif;overflow-x:clip}
a{color:inherit;text-underline-offset:3px}
h1,h2,h3,p,ul,ol,dl,dd,figure{margin:0;padding:0}
h1{font-size:clamp(34px,5vw,54px);line-height:1.05;letter-spacing:-.025em;font-weight:750;text-wrap:balance}
h2{font-size:clamp(26px,3.2vw,36px);line-height:1.12;letter-spacing:-.02em;font-weight:720;text-wrap:balance}
h3{font-size:19px;line-height:1.3;font-weight:680}
code,pre,kbd{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.9em}
.band{padding:clamp(36px,5vw,72px) max(5vw,18px)}
.in{max-width:1160px;margin:0 auto}
.hero{background:#00463c;color:#fff;padding-top:22px}
.top{display:flex;flex-wrap:wrap;gap:10px 22px;align-items:center;margin-bottom:clamp(26px,4vw,52px)}
.top b{display:flex;align-items:center;gap:10px;font-size:19px;margin-right:auto}
.top a{font-size:16px;padding:10px 0}
.split{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:clamp(24px,4vw,64px);align-items:center}
.lead{font-size:clamp(18px,1.7vw,21px);margin-top:18px;max-width:34em;color:#e6f5c8}
.note{display:inline-block;margin-top:24px;padding:9px 14px;border-radius:8px;background:#e6f5c8;color:#00332b;font-size:15.5px;font-weight:600}
.hero p.what{margin-top:18px;max-width:34em}
svg{display:block;width:100%;max-width:540px;margin:0 auto;height:auto}
svg text{font:600 16px "Inter","Segoe UI",system-ui,sans-serif;fill:#fff}
.intro{max-width:42em;margin-top:12px;color:#43534d}
.rows{margin-top:28px;border-top:2px solid #12201c}
.row{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1.6fr) 6.5em;gap:6px 24px;align-items:baseline;padding:20px 0 6px}
.row h3 span{display:block;font-weight:400;font-size:16px;color:#43534d}
.big{font-size:clamp(22px,2.4vw,28px);font-weight:650;letter-spacing:-.01em;font-variant-numeric:tabular-nums}
.big i{font-style:normal;color:#6a7872;font-weight:400;padding:0 .25em}
.delta{font-size:clamp(20px,2vw,24px);font-weight:700;text-align:right;font-variant-numeric:tabular-nums}
.bad{color:#c8321a}
details{border-bottom:1px solid #cfd8d3;padding-bottom:16px}
summary{cursor:pointer;min-height:44px;display:inline-flex;align-items:center;color:#00594c;font-weight:600;text-decoration:underline;text-underline-offset:3px}
:focus-visible{outline:3px solid #ff6f59;outline-offset:3px}
.src{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px 32px;padding:8px 0 10px}
blockquote{margin:6px 0 8px;font-size:16.5px}
.src small,.small{font-size:14.5px;color:#43534d;overflow-wrap:anywhere}
.pale{background:#e6f5c8}
form{display:flex;flex-wrap:wrap;gap:12px;align-items:end;margin-top:24px}
label{font-weight:600}
input{display:block;width:10em;margin-top:6px;font:inherit;font-size:20px;padding:10px 12px;border:2px solid #12201c;border-radius:8px;background:#fff;color:#12201c}
button{font:inherit;font-weight:650;min-height:50px;padding:0 22px;border:0;border-radius:8px;background:#00463c;color:#fff;cursor:pointer}
button:hover{background:#00332b}
.figs{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px 32px;margin-top:30px}
.figs dt{font-size:16px;color:#33443d}
.figs dd{font-size:clamp(28px,3.6vw,44px);font-weight:730;letter-spacing:-.025em;line-height:1.1;font-variant-numeric:tabular-nums}
.say{margin-top:24px;font-size:19px;max-width:38em;font-weight:560}
.steps{list-style:none;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:24px 32px;margin-top:28px}
.steps li{border-top:2px solid #12201c;padding-top:14px}
.steps p{margin-top:6px;color:#33443d;font-size:16.5px}
.dark{background:#00463c;color:#fff}
.dark .intro{color:#e6f5c8}
.dark h3{margin:26px 0 8px}
pre{margin:0;overflow-x:auto;background:#00332b;color:#e6f5c8;padding:16px 18px;border-radius:10px;line-height:1.5;user-select:all}
.tools{columns:2;column-gap:48px;margin-top:24px}
.tools div{break-inside:avoid;padding:11px 0;border-top:1px solid #cfd8d3}
.tools dt{font-weight:600}
.tools dd{font-size:16px;color:#43534d}
footer{display:flex;flex-wrap:wrap;gap:8px 28px;font-size:16px}
footer span{margin-right:auto}
@media(max-width:900px){.steps{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:760px){.split,.src{grid-template-columns:minmax(0,1fr)}.row{grid-template-columns:minmax(0,1fr) auto}.row h3{grid-column:1/-1}.tools{columns:1}}
@media(max-width:480px){.steps{grid-template-columns:minmax(0,1fr)}.figs{grid-template-columns:minmax(0,1fr);gap:14px}}
"""

MARK = '<svg viewBox="0 0 32 32" style="width:32px;margin:0" aria-hidden="true"><circle cx="16" cy="16" r="14.5" fill="none" stroke="#e6f5c8" stroke-width="2"/><path d="M9 22V10l7 8 7-8v12" fill="none" stroke="#fff" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/></svg>'
ICON = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='7' fill='%2300463c'/%3E%3Cpath d='M8 23V9l8 9 8-9v14' fill='none' stroke='%23fff' stroke-width='3.4' stroke-linejoin='round' stroke-linecap='round'/%3E%3C/svg%3E"


def public_address(host: str) -> str:
    """Address to show. A hosting proxy ends HTTPS before this process, so the scheme of the request says nothing."""
    try:
        name = (urlparse(f"//{host}").hostname or "").lower()
    except ValueError:                             # the header comes from the visitor and may be anything
        return "https://marketforge.invalid"
    return f"{'http' if name in {'localhost', '127.0.0.1', '::1'} else 'https'}://{host}"


def _short(name: str) -> str:
    return name.split(" — ")[0]


def _rub(value: float) -> str:
    return f"{value:,.0f} ₽"


def _value(change: Change, value: float | None) -> str:
    if value is None:
        return "unknown"
    return _rub(value) if change.metric == "price" else f"{value:,.0f}" if change.metric == "review_count" else f"{value:g}"


def _chart(histories: list[PriceHistory], own: float | None) -> str:
    """First and latest price of every competitor as a slope, with the user's own price as a dashed line."""
    lines = [(_short(item.entity_name), item.points[0].price, item.points[-1].price) for item in histories if item.points[0].price and item.points[-1].price]
    values = [value for _, first, last in lines for value in (first, last)] + ([own] if own else [])
    if not values:
        return ""
    low, high = min(values), max(values)
    y = lambda value: 296 - (value - low) / ((high - low) or 1) * 236  # noqa: E731
    parts = ['<text x="8" y="20" style="font-weight:500;fill:#b9d3c4">First snapshot</text><text x="232" y="20" text-anchor="end" style="font-weight:500;fill:#b9d3c4">Latest</text>',
             '<path d="M8 34V316M232 34V316" stroke="#2f6f63" stroke-width="2"/>']
    labels = []
    for name, first, last in lines:
        fell = last < first
        colour = "#ff8d7a" if fell else "#b9d3c4"
        parts.append(f'<path d="M8 {y(first):.1f}L232 {y(last):.1f}" stroke="{colour}" stroke-width="{7 if fell else 4}" stroke-linecap="round"/><circle cx="232" cy="{y(last):.1f}" r="{8 if fell else 6}" fill="{colour}"/>')
        if fell:
            parts.append(f'<circle cx="8" cy="{y(first):.1f}" r="8" fill="{colour}"/><text x="24" y="{y(first) - 14:.1f}">{_rub(first)}</text>')
        labels.append([y(last), f"{name} {_rub(last)}", colour if fell else "#fff"])
    if own:
        parts.append(f'<path d="M8 {y(own):.1f}H232" stroke="#e6f5c8" stroke-width="3" stroke-dasharray="2 8" stroke-linecap="round"/>')
        labels.append([y(own), f"You {_rub(own)}", "#e6f5c8"])
    floor = 0.0
    for spot in sorted(labels, key=lambda item: item[0]):      # keep labels of close prices apart
        floor = spot[0] = max(spot[0], floor + 21)
    parts += [f'<text x="250" y="{at + 5.5:.1f}" style="fill:{colour}">{escape(text)}</text>' for at, text, colour in labels]
    described = "; ".join(f"{name}: {_rub(first)} to {_rub(last)}" for name, first, last in lines)
    return f'<svg viewBox="0 0 420 330" role="img" aria-label="{escape(f"Prices in the first and the latest snapshot. {described}")}">{"".join(parts)}</svg>'


def _headline(changes: list[Change], own: float | None) -> tuple[str, str]:
    cut = next((item for item in changes if item.metric == "price" and item.before and item.after and item.after < item.before), None)
    if cut is None:
        return "A market memory for your AI agent", f"{len(changes)} changes since the first snapshot."
    title = f"{_short(cut.entity_name)} cut its price by {abs(cut.delta_pct or 0):.0f}%"
    if own and cut.before > own > cut.after:
        return title, f"It was {_rub(cut.before - own)} more expensive than you. Now it is {_rub(own - cut.after)} cheaper."
    return title, f"From {_rub(cut.before)} to {_rub(cut.after)}."


def _change(box: MarketToolbox, change: Change, *, opened: bool) -> str:
    sources = []
    for when, item in zip(("Before", "After"), box.get_evidence(change.evidence_refs).evidence, strict=False):
        sources.append(
            f"<div><b>{when}</b><blockquote>“{escape(str(item.payload.get('text_excerpt', ''))[:420])}”</blockquote>"
            f"<small>{escape(item.source_url or item.source_id)}<br>Read {item.observed_at:%d %b %Y, %H:%M} UTC · <code>{escape(item.id)}</code></small></div>"
        )
    falls = (change.delta_pct or 0) < 0
    name, _, kind = change.entity_name.partition(" — ")
    return (
        f'<div class="row"><h3>{escape(name)}<span>{escape(kind)}</span></h3>'
        f'<p class="big"><span class="small">{METRICS.get(change.metric, escape(change.metric))}</span> {_value(change, change.before)}<i>→</i>{_value(change, change.after)}</p>'
        f'<p class="delta{" bad" if falls else ""}">{change.delta_pct or 0:+.2f}%</p></div>'
        f'<details{" open" if opened else ""}><summary>Sources</summary><div class="src">{"".join(sources)}</div></details>'
    )


def _scenario(box: MarketToolbox, price: float) -> str:
    report = box.calculate_price_scenarios([PriceScenarioInput(label="tested price", price=price)])
    row = report.scenarios[0]
    volume = "no answer" if row.required_volume_change_pct is None else f"{row.required_volume_change_pct:+.1f}%"
    return (
        f'<dl class="figs"><div><dt>Margin at {_rub(price)}</dt><dd>{row.margin_pct:.1f}%</dd></div>'
        f"<div><dt>Profit per unit</dt><dd>{_rub(row.unit_margin)}</dd></div>"
        f"<div><dt>Units to sell for the same profit</dt><dd>{volume}</dd></div></dl>"
        f'<p class="say">{escape(row.meaning)}</p><p class="small" style="margin-top:12px">{escape(" ".join(report.assumptions))}</p>'
    )


def read_price(raw: str | None) -> float | None:
    """A price typed into the form; anything unusual is ignored."""
    try:
        value = float((raw or "").replace(" ", "").replace(",", ""))
    except ValueError:
        return None
    return value if 1 <= value <= 1_000_000 else None


def render_home(box: MarketToolbox, *, address: str, tools: list[tuple[str, str]], price: float | None = None) -> str:
    """The whole page. Raises MarketForgeError when the database has nothing to show."""
    profile, changes = box.get_business_profile(), box.get_changes().changes
    histories = [box.get_price_history(item.entity_id) for item in box.get_watchlist().items]
    own = profile.current_price
    title, lead = _headline(changes, own)
    cheapest = min((item.points[-1].price for item in histories if item.points[-1].price), default=own or 1.0)
    tested = price or cheapest
    try:
        scenario = _scenario(box, tested)
    except MarketForgeError as exc:
        scenario = f'<p class="say">{escape(str(exc))}</p>'
    mcp = escape(f"{address}/mcp")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>MarketForge live demo</title>
<meta name="description" content="Market memory for AI agents: competitors you confirm, price history, sources for every number. Fictional demo market.">
<link rel="icon" href="{ICON}"><style>{CSS}</style></head><body>
<header class="hero band"><div class="in">
<nav class="top"><b>{MARK}MarketForge</b><a href="#connect">Connect your agent</a><a href="{REPOSITORY}">Source code</a></nav>
<div class="split"><div><h1>{escape(title)}</h1><p class="lead">{escape(lead)}</p>
<p class="what">MarketForge is an AI agent that watches the competitors you confirm. It keeps every price with its source and explains what a change means for your margin. Numbers that no source returned are refused.</p>
<p class="note">Demo market: every company and number here is fictional</p></div>
<figure>{_chart(histories, own)}</figure></div></div></header>
<main>
<section class="band"><div class="in"><h2>What changed, and how we know</h2>
<p class="intro">The example business is {escape(profile.name)}: {escape(profile.product)} at {_rub(own) if own else "an unknown price"}. Open any row to read the page text behind it.</p>
<div class="rows">{"".join(_change(box, item, opened=index == 0) for index, item in enumerate(changes)) or "<p>No changes above the threshold.</p>"}</div></div></section>
<section class="band pale" id="price"><div class="in"><h2>Should you cut your price too?</h2>
<p class="intro">Test a price. The answer comes from the same calculation tool the agent uses, not from a language model.</p>
<form action="/#price" method="get"><label for="p">Your new price, ₽<input id="p" name="price" inputmode="numeric" value="{tested:g}" autocomplete="off"></label><button>Calculate</button></form>
{scenario}</div></section>
<section class="band"><div class="in"><h2>The agent works, you decide</h2>
<ol class="steps"><li><h3>It searches</h3><p>The agent writes its own queries, reads pages and tells real competitors from articles, price lists and ads.</p></li>
<li><h3>You confirm</h3><p>It can only propose a list. No agent, yours or ours, can confirm it for you.</p></li>
<li><h3>It remembers</h3><p>Each check saves a snapshot with the source and time, by hand or on a schedule.</p></li>
<li><h3>It explains</h3><p>Facts, calculations and guesses stay apart. An answer with an unknown number goes back for correction.</p></li></ol></div></section>
<section class="band dark" id="connect"><div class="in"><h2>Ask your own agent about this market</h2>
<p class="intro">This server speaks MCP and needs no key. Add it, then ask: “What changed at my competitors, and should I cut my price?”</p>
<h3>Claude Code</h3><pre>claude mcp add --transport http marketforge {mcp}</pre>
<h3>Cursor and other clients</h3><pre>{{"mcpServers": {{"marketforge": {{"url": "{mcp}"}}}}}}</pre>
<h3>The full agent in your terminal, with your own model</h3><pre>git clone {REPOSITORY}.git
cd marketforge
uv sync
uv run marketforge --source simulated</pre></div></section>
<section class="band"><div class="in"><h2>{len(tools)} read-only tools on this server</h2>
<p class="intro">A visitor cannot change the data or start a search here. The local version adds tools for search, reading pages, proposals and saved analyses.</p>
<dl class="tools">{"".join(f"<div><dt><code>{escape(name)}</code></dt><dd>{escape(text)}</dd></div>" for name, text in tools)}</dl></div></section>
</main><footer class="band" style="padding-top:0"><span>Built for the Agent Stack 48 hackathon</span><a href="{REPOSITORY}">GitHub</a></footer>
</body></html>"""
