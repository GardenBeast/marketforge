# Test skeleton (not yet implemented)

Tests should prove behavior at the system boundaries, not just mock everything.

Initial test targets after the MVP is selected:

1. Source fixture/import normalizes into the agreed internal record and preserves provenance.
2. Two snapshots produce the expected deterministic change; identical snapshots produce no duplicate finding.
3. A finding includes evidence references, timestamps, assumptions, and known limitations.
4. Provider output is parsed/validated against a defined schema; malformed output fails safely.
5. The product shell and MCP adapter (if included) call the same workflow and return equivalent data.
6. Secrets and local market data are excluded from source control.

The concrete framework and commands depend on the selected stack. Do not add speculative dependencies just to populate this directory.
