# Product brief — MarketForge (working title)

## Problem

Business operators often stitch together marketplace dashboards, competitor-monitoring services, spreadsheets, and generic AI chats. Data is fragmented, history is hard to reuse, and generic AI answers may not account for the user's economics or cite reliable evidence.

## Vision

A local-first business and commerce intelligence workspace that stores market history, connects to multiple data sources, and helps users interpret market changes in the context of their own business. The user selects the AI reasoning provider. A dedicated interface serves people directly; MCP exposes the same capabilities to external agents.

## Intended users

- Marketplace and ecommerce operators
- Businesses researching markets, competitors, customer sentiment, and niche opportunities
- Potential future investor-facing users (not necessarily part of the first release)

The first MVP must choose one primary user and workflow.

## Core workflow hypothesis

1. User describes their business, product, goals, and constraints.
2. User connects or imports a narrowly scoped set of market sources.
3. The application stores timestamped source snapshots locally.
4. Deterministic code detects changes and calculates measurable deltas.
5. An optional user-selected LLM interprets those changes against business context.
6. Findings distinguish evidence, calculations, assumptions, and hypotheses.
7. The user receives a useful report/alert and can query the same history from an external agent over MCP.

## Differentiation hypotheses

1. A unified, time-aware local history across heterogeneous sources.
2. Analysis grounded in the user's own business economics and goals.
3. Evidence-linked findings with transparent confidence and limitations.
4. Decision support that compares potential actions and their calculated tradeoffs.
5. Provider choice: user-controlled hosted or local model, rather than a mandatory proprietary model.
6. Agent interoperability through MCP, without making MCP the end-user product.

These are hypotheses. The competitive landscape must be researched before claiming novelty.

## Possible capabilities (not an MVP commitment)

- Market and niche trend analysis
- Product and competitor monitoring across marketplaces
- Company economics and competitive benchmarking
- Review and customer-feedback analysis
- Alerts for material price, product, and trend changes
- Niche-entry analysis
- Evidence-based investigation signals for potentially suspicious market behavior
- Investor-oriented analysis
- Dedicated local UI/CLI and MCP access
- A2A integration if a concrete use case emerges

## Risks and constraints

- Broad multi-market coverage is too large for a 48-hour hackathon.
- Data access, legality, quality, and marketplace anti-bot restrictions may constrain integrations.
- Scraped/public data may not support reliable sales estimates or claims about intent.
- LLM output must not turn correlations into accusations or unsupported business/financial advice.
- Local scheduling cannot run when the host is offline or asleep.
- “Free” and “local” must be defined honestly, especially if hosted model APIs are used.

## MVP decision still required

Before coding, agree on:

- Primary user and marketplace/source
- Single user decision the product improves
- Exact inputs and data-access method
- First end-to-end workflow and demo
- Which AI provider(s) to support first
- Whether CLI/TUI or a small desktop/web interface best serves the demo
- Explicitly excluded features

## MVP acceptance criteria (draft)

- A clean install can run a documented demo without private production credentials.
- At least one source produces timestamped snapshots that can be compared.
- A material change is detected deterministically and linked to evidence.
- The AI layer can explain the change using a provider adapter and user business context, while clearly labeling uncertainty.
- A user can query an implemented workflow through the product interface; MCP is included only if it fits the agreed scope.
- Tests exercise the core detection and output contracts.
- Documentation clearly separates implemented behavior from future vision.
