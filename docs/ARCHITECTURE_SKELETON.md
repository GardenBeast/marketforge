# Architecture skeleton (proposal)

> Stack-neutral proposal for AI coding agents. The final module layout and language depend on the approved MVP. This document is not a claim that these components exist yet.

## Data flow

```text
Data sources / import / demo fixtures
                 |
                 v
        Source connectors
                 |
                 v
   Normalization + provenance
                 |
                 v
      Local history / storage
                 |
          +------+------+
          |             |
          v             v
 Deterministic       Query/use cases
 change detection         |
          |               |
          +-------+-------+
                  v
       AI interpretation layer
       (provider is replaceable)
                  |
          +-------+-------+
          |               |
          v               v
   Product shell       MCP adapter
                           |
                           v
                   External AI agents
```

## Proposed module boundaries

```text
src/marketforge/
  domain/          # Stable business entities/value types; no network or LLM calls
  sources/         # Source adapters and import/fixture interfaces
  normalization/   # Source-specific records -> internal domain model + provenance
  storage/         # Local persistence, snapshots, event history
  detection/       # Deterministic diffs, rules, calculations
  intelligence/    # Evidence-grounded interpretations and action comparisons
  providers/       # Optional LLM provider adapters; secrets only from local config/env
  workflows/       # User-facing use cases composing domain services
  interfaces/      # CLI/TUI or desktop/web shell; decided for MVP
  mcp/             # Optional MCP transport calling the same use cases

tests/
  unit/             # Normalization, detection, calculations, output validation
  integration/      # Storage + workflow + provider/tool contracts
  fixtures/         # Synthetic, reproducible datasets/pages; no private production data

docs/
  PRODUCT_BRIEF.md
  WORK_PLAN.md
  ARCHITECTURE_SKELETON.md
  decisions/        # Small ADRs for choices that are expensive to reverse
```

## Core record contract (conceptual)

Any collected record should retain:

- `source_id`: adapter/source identity;
- `source_url` or import reference, when applicable;
- `observed_at`: when the system fetched/received it;
- `effective_at`: when the source says the fact took effect, if known;
- `entity_type` and `entity_id`: normalized subject;
- `payload`: normalized fields;
- `raw_ref`: pointer to retained raw snapshot, when allowed;
- `quality`: completeness/parse status and limitations.

Any generated finding should retain:

- `finding_type`;
- `evidence_refs`;
- `calculation` or method, if applicable;
- `interpretation` and affected business goal;
- `assumptions` and `unknowns`;
- `confidence` with a documented meaning;
- `created_at` and model/provider metadata, if an LLM was used.

## Architecture rules

1. Source adapters must not contain business recommendations.
2. Detection of measurable changes should be deterministic where possible; the LLM interprets, it does not invent the underlying diff.
3. UI and MCP call the same application use cases so outputs do not drift.
4. Keep source provenance and timestamps through every transformation.
5. Store provider keys outside the repository; never include them in fixtures, logs, or reports.
6. Local-first does not mean every computation is offline: declare network and provider requirements explicitly.
7. Add a new abstraction only when the MVP needs it (one source, one provider, one shell first).
8. Do not infer collusion, intent, sales volume, default risk, or investment outcomes from weak proxies; label signals and limitations.

## First vertical slice (to agree, not yet selected)

```text
one source or synthetic fixture
  -> timestamped observation
  -> local snapshot
  -> deterministic material change
  -> evidence-linked finding
  -> optional provider-backed interpretation
  -> visible result in the chosen shell
  -> optional same result queried over MCP
```

## Open architecture decisions

- Application language/runtime and packaging.
- CLI/TUI versus lightweight desktop/web shell.
- Exact first data source and permitted access method.
- Local storage format and retention policy.
- Provider API and model for the first demo.
- Whether MCP is inside the 48-hour acceptance criteria or a stretch goal.
