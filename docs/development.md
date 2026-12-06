# Development guide

## Before coding

Read `AGENTS.md`, `README.md`, `docs/PROJECT_CONTEXT.md`, relevant docs, current code, and tests.

Define exact behavior, exact files to change, acceptance criteria, and tests.

## Environment

Target Python 3.13.

```bash
python -m pip install -e ".[dev]"
plotize --version
pytest
ruff check .
```

Run the local renderer end-to-end golden suite when Node, npm, Remotion, and
`ffprobe` are installed:

```bash
pytest -m e2e
```

## Working style

Use one branch per feature:

```bash
git switch -c feature/remotion-foundation
```

Before commit:

```bash
git status
git diff
pytest
ruff check .
```

Use descriptive commits.

## AI-assisted coding prompt pattern

```text
Read AGENTS.md and the relevant docs.

Goal:
...

Files allowed to change:
...

Requirements:
...

Must not:
...

Tests/commands:
...

Report:
...
```

Give the agent one bounded task. Do not ask it to build the whole app.

## Testing layers

- Unit tests: parsing, validation, normalization, movement detection, selection, path sanitization
- Connector tests: mocked `httpx`, never live network
- CLI tests: pure helpers and controlled commands
- Manual integration: one bounded live event/time range
- Renderer tests later: type checks, validation tests, frame tests, smoke MP4 render

## Manual checks

Offline:

```bash
plotize demo --output-dir output/demo
```

Live:

```bash
plotize analyze \
  --url "https://polymarket.com/event/<slug>" \
  --start "<ISO datetime with timezone>" \
  --end "<ISO datetime with timezone>" \
  --market "<title or all>" \
  --outcome yes \
  --window-minutes 15 \
  --output-dir output/manual-check
```

## Definition of done

- behavior matches the contract
- boundaries remain intact
- important success/error paths are tested
- commands pass or failures are reported honestly
- docs are updated when behavior changes
- no secrets or generated output are committed
- no unrelated refactor is mixed in

## Documentation roles

- `README.md`: user-facing overview
- `AGENTS.md`: coding-agent and contributor rules
- `PROJECT_CONTEXT.md`: concise handoff
- `architecture.md`: system design
- `data-model.md`: contracts
- `polymarket-api.md`: connector assumptions
- `decisions.md`: durable choices
- `roadmap.md`: future work
