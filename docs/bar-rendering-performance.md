# Bar Rendering Measurements

Local measurements on 2026-10-14, without changing resolution, FPS, encoding,
smoothing, chronology, or the large-input concurrency guard.

## Comparable MP4 Exports

Both baseline inputs contained four series with 1,000 observations each,
1080x1920 output, 30 FPS, and three seconds (90 frames). Exports ran sequentially
using `npm run render`, including bundling, encoding, and blank-frame checking.

| Run | Wall time |
| --- | --- |
| Line, before | 11.47 s |
| Vertical bar, before | 8.97 s |
| Vertical bar, optimized, same input | 13.85 s |

The reported 200-second slowdown was not reproduced. These short measurements
are dominated by setup/browser/render/encoding overhead and do **not** establish
a full-export speedup. No encoding, quality, concurrency, or diagnostics changes
were justified. Large props above 2 MiB still use serial rendering for reliability;
long histories and that safeguard can materially increase wall time.

## Isolated Category State

Evaluating 1,800 frames against the same 1,000-observation/four-category timeline
took 50,579.91 ms before optimization and approximately 30-33 ms afterward.
The first-series checksum was exactly `72005.51026950376` in both runs.

Previously, each frame sampled roughly eight smoothing and 24 ranking windows;
each sample reparsed every timestamp, scanned the timeline, and computed/sorted
cadence even under linear interpolation. Immutable timestamps are now compiled
once, interval lookup uses binary search, and a bounded 128-entry cache reuses
sampled states and ranks. The same weights, interpolated values, canonical
timestamps, and rank formulas are retained. Seeking and eviction are tested
against fresh evaluators. Caller edits cannot alter cached target values.

Reproduce sampling with:

```powershell
cd apps/renderer
npm run benchmark:temporal -- <video-input.json> 1800
```

The command prints observation/category counts, preparation/evaluation time, and
an all-category checksum. Timing is intentionally not asserted in CI; correctness
and avoidance of repeated timestamp reads are deterministic regression tests.

## Layout Work

Vertical category wrapping and slot geometry are resolved before rendering and
shared by PNG, HTML, and Remotion. Bars remain ID-bound while fractional ranks
move. React rendering, value-axis interpolation, visual smoothing, and video
encoding remain unchanged. A longer benchmark using the user's actual slow
project is still needed to attribute its total export time reliably.

## Verification

The full Python suite completed with 543 passed, four skipped, and eight known
failures already present before this change: Polymarket/filename label
expectations, one CSV bar-orientation golden, and four outdated 15-second media
goldens (new projects default to 30 seconds). Focused layout/workflow/export/API
tests passed, as did 174 renderer tests, Ruff, TypeScript checks, and the web
production build. PNG and HTML bounds were checked in all four aspect ratios;
a real vertical-race MP4 was rendered and inspected.
