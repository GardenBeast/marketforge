# MarketForge Terminal-First UI — checkpoint and split

**Status: this is an unimplemented proposal.** `marketforge` currently uses `marketforge.tui:main` and the existing fullscreen Textual app. Do not describe the prototype as the current installed UI.

## Checkpoint
- Independent rolling-terminal prototype: `src/marketforge/terminal.py` with Rich and prompt-toolkit, reusing current settings, profile, key storage and agent paths.
- Added prototype integration tests and prompt-toolkit dependency/lock entries.
- Automated suite at checkpoint: 116 passing; `uv lock --check`, compileall and `git diff --check` passed.
- Real Windows terminal visual/input acceptance has not happened; UI redesign remains open.

## Split remaining work

### Barych — design direction (parallel, no code edits)
Review the constraints: Andrey rejects both fullscreen Textual and a bare text REPL. Produce one compact annotated mockup (startup/status, working state, research result) and acceptance criteria for prompt editing, scrollback, visible business/model/source, evidence-separated facts/calculations/hypotheses, no clear-screen/alternate-screen, and restrained styling. Assess whether Rich + prompt-toolkit is right or a small local web UI is better. Return recommendation and visual changes. Do not edit files or commit.

### Us — implementation + Windows verification
Continue on a dedicated feature branch. Inspect existing Textual and prototype; implement the agreed scrolling UI with Rich/prompt-toolkit, preserving agent/profile/secret behavior. Run tests, then verify in a real Windows terminal: input/editing, scrollback, wrapping, simulated mode and hidden-key flow. Fix regressions. Do not switch `marketforge` entry point until Andrey approves the visual result; don't terminate launcher processes without identifying and confirming them. Update docs and test before a separate follow-up commit.


Keep Barych's design task independent from the code branch. Reconcile his proposal before final UI implementation. The checkpoint commit contains only current known-good state; remaining work goes in later commits.
