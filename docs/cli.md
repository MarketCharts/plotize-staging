# Local project CLI

`plotize project` is the canonical local workflow. Commands mutate the supplied
`project.json` atomically; `plotize export` reads that snapshot without repeating
import or analysis.

## Command hierarchy

```text
plotize project create
plotize project inspect PROJECT
plotize project recommend PROJECT
plotize project chart set PROJECT --chart-type line|bar|pie|donut
plotize project highlights list PROJECT
plotize project highlights select PROJECT (--rank N | --movement-id ID)
plotize project highlights add PROJECT --series ID --start ISO --end ISO
plotize project highlights update PROJECT ID [options]
plotize project highlights delete PROJECT ID
plotize project highlights reorder PROJECT --ids ID1,ID2
plotize project text generate PROJECT --mode fact|story [--ai-context "What the data is about"]
plotize project research add PROJECT [citation options]
plotize project design set PROJECT --profile clean|dark|editorial|social|minimal
plotize export PROJECT --format png|html|mp4 --output PATH
```

Use `plotize COMMAND --help` for all options. Source shapes and columns are
explicit; Plotize does not silently choose between plausible interpretations.

## Polymarket to MP4

```powershell
plotize project create --source polymarket `
  --url "https://polymarket.com/event/<slug>" --markets all --outcome yes `
  --start "2026-07-01T00:00:00Z" --end "2026-07-15T00:00:00Z" `
  --max-candidates 5 --output output/polymarket/project.json
plotize project inspect output/polymarket/project.json
plotize project recommend output/polymarket/project.json
plotize project chart set output/polymarket/project.json --chart-type line
plotize project highlights select output/polymarket/project.json --rank 1
plotize project text generate output/polymarket/project.json --mode story \
  --ai-context "Prediction-market probabilities for the selected event"
plotize project design set output/polymarket/project.json --profile social
plotize export output/polymarket/project.json --format mp4 `
  --output output/polymarket/video.mp4
```

Empty Polymarket outcome histories are skipped. At least one selected outcome
must contain usable history. `--markets` accepts `all`, one exact title, or
comma-separated exact titles; `--outcome` accepts `yes`, `no`, or `both`.

## CSV to edited highlight and HTML

Wide CSV uses one timestamp column and one series per selected value column:

```powershell
plotize project create --source csv --file data/input.csv --format wide `
  --time-column timestamp --value-columns OpenAI,Anthropic,Google `
  --labels OpenAI,Anthropic,Google --unit percent `
  --output output/csv/project.json
plotize project recommend output/csv/project.json
plotize project chart set output/csv/project.json --chart-type line
plotize project highlights select output/csv/project.json --rank 1 --highlight-id primary
plotize project highlights update output/csv/project.json primary `
  --start "2026-01-01T00:00:00Z" --end "2026-03-01T00:00:00Z" `
  --annotation "Verified selected change"
plotize project text generate output/csv/project.json --mode fact
plotize export output/csv/project.json --format html --output output/csv/chart.html
```

For long data use `--format long --time-column timestamp
--category-column category --value-column value`. For a static category table use
`--format static --category-column category --value-column value`; bar, pie, and
donut remain available, but line and temporal movements do not.

## Multiple CSV files to bar or pie PNG

Each file has the selected time and value columns. Labels default to filenames;
`--labels` overrides them in file order.

```powershell
plotize project create --source csv-files `
  --files data/openai.csv,data/anthropic.csv,data/google.csv `
  --time-column timestamp --value-column value `
  --labels OpenAI,Anthropic,Google --unit percent `
  --output output/files/project.json
plotize project recommend output/files/project.json
plotize project chart set output/files/project.json --chart-type bar
plotize project highlights select output/files/project.json --rank 1
plotize export output/files/project.json --format png --output output/files/bar.png

plotize project chart set output/files/project.json --chart-type pie
plotize export output/files/project.json --format png --output output/files/pie.png
```

Temporal bar/pie/donut charts align the union of observed timestamps and carry
each series' last known value forward. They never smooth or interpolate source
data analytically. Remotion linearly animates only between verified timeline
states.

## Pasted tables and research

Use `--source table` with exactly one of `--text` or `--table-file`; tab, comma,
and semicolon delimiters are supported. `project research add` remains available
to add a reviewed source. Research generation uses configured Perplexity Agent by
default, or a legacy custom source-search connector when configured; otherwise it
returns a grounded fallback. Research records use cautious coincidence wording
and never claim causation. The web API additionally supports explicit per-
highlight text-generation targets.

## Compatibility commands

The older `demo`, `analyze`, `analyze-csv`, `analyze-table`, `review-csv`,
`review-table`, `chart`, `chart-polymarket`, `chart-csv-multi`,
`chart-csv-files`, and `render` commands remain available. They are compatibility
paths; new saved/reproducible work should use the project commands above.
