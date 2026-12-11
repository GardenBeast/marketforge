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

## Current status

This repository currently contains the product brief and agent-facing project instructions. No product implementation or technology stack has been selected yet.

See [`AGENTS.md`](AGENTS.md), the [product brief](docs/PRODUCT_BRIEF.md), [work plan](docs/WORK_PLAN.md), and [architecture skeleton](docs/ARCHITECTURE_SKELETON.md). The source, tests, and demo folders currently contain implementation guidance only; no stack or MVP has been approved yet.

Proposed integration between the core and the MCP adapter (stack, contract, plan; awaiting team approval): [`docs/MCP_INTEGRATION.md`](docs/MCP_INTEGRATION.md) and [`docs/contract/contract_v0_1.py`](docs/contract/contract_v0_1.py).
