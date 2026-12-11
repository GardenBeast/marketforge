# Instructions for AI coding agents

Read this file and `README.md` before making changes. Check the repository state and existing files before editing; do not assume a stack or invent capabilities.

## Project intent

MarketForge is an early-stage, local-first market and commerce intelligence product. The long-term concept combines cross-source market data and local history with evidence-linked analysis tailored to a user's business goals. Users should be able to choose an AI provider. The product may expose its own workflows to external agents through MCP; A2A is not a committed MVP requirement.

This repository currently contains a product brief, not an approved implementation specification. Do not treat every idea in README as an MVP requirement. Before implementation, help the user narrow the target user, first data source/market, core decision, and acceptance criteria. Keep the hackathon scope achievable and make the demo reproducible.

## Product and evidence principles

- Separate observed facts, deterministic calculations, assumptions, and model-generated hypotheses.
- Attach source URLs, timestamps, and evidence to material findings wherever possible.
- Never present suspected dumping, collusion, default, investment outcomes, or other high-impact claims as established facts without strong evidence. Use cautious language and confidence/limitations.
- Never claim marketplace-wide coverage, sales estimates, or integrations that are not implemented and verified.
- Prefer a deterministic, inspectable workflow over an opaque agent loop. Require human confirmation before consequential external actions.
- Do not store API keys or credentials in source control. Keep local data and provider secrets out of commits.

## Engineering workflow

- Inspect the current structure and dependency manifests before choosing libraries or editing.
- Keep the MVP narrow; implement one end-to-end vertical slice before adding adjacent features.
- Add tests for core parsing, normalization, change detection, calculations, and provider/tool contracts.
- Run relevant tests and report actual results; do not claim success without execution evidence.
- Keep docs synchronized with implemented behavior. Mark future ideas as planned, not shipped.
- Avoid unnecessary frameworks, infrastructure, and abstractions. The provider adapter and source adapter boundaries should exist only to support the actual MVP.
