# Local Web MVP Deployment

For owner-run hosted staging, use the separate [Railway guide](deployment-railway.md).

This is the first deployable Plotize web setup. It uses three containers and
one named Docker volume. It deliberately does not include Kubernetes, Redis,
Celery, or a separate database service.

## Services

| Service | Responsibility | Port |
| --- | --- | --- |
| `web` | Next.js UI and same-origin API proxy | `3000` |
| `api` | FastAPI imports, project edits, API contract, and export-job creation | `8000` |
| `worker` | Claims queued jobs and produces PNG, HTML, and MP4 artifacts | none |

The API runs with `PLOTIZE_API_EXPORT_EXECUTION=external` in Compose. It
persists an export job and returns immediately; the single worker atomically
claims the job from SQLite and invokes the existing Python/Remotion export
path. Do not scale the worker or API beyond one replica while the deployment
uses SQLite on a shared volume.

## Start

1. Copy `deploy/.env.example` to `.env` in the repository root.
2. Set `PLOTIZE_TEXT_API_KEY` for Gemini Story generation and/or
   `PLOTIZE_PERPLEXITY_API_KEY` for cited Perplexity Agent Research.
3. Run `docker compose up --build -d`.
4. Open `http://localhost:3000`.

Check service state with `docker compose ps`. The API health endpoint is
`http://localhost:8000/v1/health`; the web health endpoint is
`http://localhost:3000/api/health`. All service logs are one JSON object per
line and are available through `docker compose logs -f api worker web`.

## Persistent data

The named volume `${PLOTIZE_STORAGE_VOLUME:-datareel-storage}` is mounted at
`/data` in both `api` and `worker`. It contains:

- `datareel.sqlite3`: project, revision, export-job, and artifact metadata.
- `projects/`: immutable `ProjectSpec` revision JSON.
- `artifacts/`: generated PNG, HTML, and MP4 bytes.

Do not run `docker compose down -v` unless intentionally deleting all local
projects and artifacts. The browser-facing web container is stateless.

## Required configuration and keys

No API key is needed for CSV, pasted table, or public Polymarket imports.
`PLOTIZE_TEXT_API_KEY` is optional and enables the configured
OpenAI-compatible Story provider. `PLOTIZE_PERPLEXITY_API_KEY` enables the
Perplexity Agent Premium research-discovery provider, which retrieves cited
external events with the `low` preset. Without it, the Premium
tab remains visibly locked while movement selection and wording still work. The older
`PLOTIZE_RESEARCH_ENDPOINT` and `PLOTIZE_RESEARCH_API_KEY` remain available
only for a custom compatible source-search connector. Keep keys in the ignored
root `.env` file or a deployment secret manager. They are not exposed to Next.js
and are removed from the Remotion subprocess environment.

The checked-in example config selects `gemini-3.5-flash-lite` at Google's
OpenAI-compatible Chat Completions endpoint for Story and
the Perplexity Agent API at `https://api.perplexity.ai/v1/agent` for research.
Set `PLOTIZE_PERPLEXITY_PRESET=low` for lower-cost research. `medium` remains
an explicit opt-in for deeper research. Remove `PLOTIZE_PERPLEXITY_MODEL` and
`PLOTIZE_PERPLEXITY_REASONING_EFFORT`: neither applies to this adapter.
Do not put keys in source files. After changing `.env`, recreate the API container so Docker Compose reads
the new environment:

```powershell
docker compose up --build -d api web
```

The important non-secret settings are documented in `deploy/.env.example`:
ports, API environment, docs availability, upload limits, worker poll interval,
and volume name. Production defaults disable FastAPI docs.

## AI provider checks

Research defaults to `low` as of 2026-10-22, using the existing Agent request and
event-validation pipeline. The prompt, optional single recovery, and no-auth-retry
policy are unchanged. Identical requests still reuse the saved research cache;
switching presets changes the cache key so a medium result is not mislabeled low.
Previously stored highlights remain readable and selected titles/events are kept.

Structured `research_provider_usage` logs contain only provider-reported token
counts and allowlisted cost components, including `total_cost` and USD currency
when supplied. Costs are not estimated or recomputed; missing usage is omitted,
not reported as zero. Each paid response (including recovery) has its own usage
entry; a cache hit performs no provider call and adds no usage entry. See the
[official pricing reference](https://docs.perplexity.ai/docs/getting-started/pricing):
actual cost depends on the selected model, tokens and tool use, not a fixed fee.

Compose reads the repository-root `.env` for interpolation and passes the two
keys only to the API service. `deploy/.env.example` is documentation, not runtime
configuration. A container restart does not reload changed environment values;
use `docker compose up --build -d --no-deps api` after code/env changes. Existing
project storage remains mounted. No keys are baked into images or sent to web
or renderer containers.

```powershell
docker compose exec -T api python deploy/check_ai_providers.py --provider titles --shape both
docker compose exec -T api python deploy/check_ai_providers.py --provider research --auth-only
docker compose exec -T api python deploy/check_ai_providers.py --provider research --shape single
```

These are **opt-in paid requests** using synthetic public example data. They
exercise the real project-to-provider-to-validation path, save no projects, and
print only provider/model-or-preset, success, counts, and sanitized errors.
Start Research troubleshooting with `--auth-only`: it makes one small request
with search disabled and evaluates authentication, not external-event quality.
Do not repeatedly run it after a 401 without correcting the reported issue.
`--shape both` checks single- and multi-series inputs; `--provider all` checks
both features. A failed feature is not repeated with the same configuration.
The API image includes the diagnostic script. Outside Docker, explicitly supply
the same environment variables before running it with the project Python.

- Missing credentials: set `PLOTIZE_TEXT_API_KEY` or
  `PLOTIZE_PERPLEXITY_API_KEY`, then recreate the API service.
- HTTP 401/403: first read the sanitized failure category. A response mentioning
  API credits, billing, balance or quota requires fixing those in the API account;
  changing endpoint/preset or blindly replacing the key does not add credits.
  Explicit permission failures require checking API/project access. If the body
  instead reports invalid credentials, verify or replace the key in the API console,
  check account/project permissions and API access, then recreate the service.
  A consumer chat subscription is not proof of API access. Migration does not
  repair a revoked, invalid, or unauthorized key. Never paste keys into logs.
- HTTP 400/404/422: check the endpoint and supported model/preset; old
  `/v1/sonar` URLs are rejected with a configuration error before sending keys.
- HTTP 429: check API usage/quota and wait before retrying.
- Timeout: retry explicitly; transport failures do not launch recovery research.
- Invalid schema/source references/facts: safe internal logs contain the failure
  category, never raw responses/headers; saved titles/events and revisions remain
  unchanged. Valid empty research is distinct from a failed request.

The migration follows the official [Agent migration guide](https://docs.perplexity.ai/docs/agent-api/migrate-from-sonar/how-to),
[structured output contract](https://docs.perplexity.ai/docs/agent-api/output-control),
and [preset reference](https://docs.perplexity.ai/docs/agent-api/presets).
Requests use `input`, `instructions`, named JSON schema, web-search/fetch tools,
and `max_output_tokens`; responses use typed `output` items, not Sonar choices.
Only source URLs present in search/fetch results or citation annotations can
support returned events. Publication metadata never replaces event dates.

Verification on 2026-10-18: Gemini returned four accepted titles containing
`2028` for the actual saved presidential-election project after numeric validation
was corrected. A separate real Gemini request produced
`Jon Ossoff 2028 Odds Hit 8.85%`, accepted against the project's verified level;
changing that generated title to `99%` is rejected.
Both provider credentials inside Docker match the root `.env`. The small Agent
authentication request returns HTTP 401 with a billing/credit/quota indication
in its body, so authenticated research remains unverified until the API account
issue is corrected. No event-quality call follows that failure. Mocked Agent
schema/citation/source/date/error regressions pass without credentials.

For local title diagnostics only, set `PLOTIZE_AI_DEBUG_TITLES=true` in root
`.env` and recreate the API service. Rejected title text and unsupported numeric
tokens appear in safe structured logs; configured keys are redacted. Titles may
contain private project wording, so leave this flag off in shared/production
environments. Numeric-token diagnostics remain available without full-text logs.

## Backup and restore

For a consistent local backup, stop writers first:

```powershell
docker compose stop api worker
docker run --rm -v datareel-storage:/data -v ${PWD}/backups:/backup alpine `
  tar czf /backup/plotize-storage-$(Get-Date -Format yyyyMMdd-HHmmss).tgz -C /data .
docker compose start api worker
```

To restore, stop the stack, clear the target volume only when it is safe to
replace its contents, then extract a chosen archive:

```powershell
docker compose down
docker run --rm -v datareel-storage:/data -v ${PWD}/backups:/backup alpine `
  sh -c "rm -rf /data/* /data/.[!.]* /data/..?*; tar xzf /backup/<backup-file>.tgz -C /data"
docker compose up -d
```

Use the same `PLOTIZE_STORAGE_VOLUME` name when restoring. Backups include
both the SQLite index and its referenced immutable project/artifact files; do
not restore only one of those parts.

## Known local MVP limits

The named Docker volume is for one host. Rate limits are process-local, the
worker polls SQLite once per second, and no authentication or malware scanning
is included. A later hosted deployment should move to shared object storage,
PostgreSQL, external job execution, and edge/shared rate limiting.
