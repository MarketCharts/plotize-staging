# Polymarket connector

## Hierarchy

```text
Event
└── Market
    └── Outcome
        └── CLOB token ID
            └── historical prices
```

Market titles such as `France` or `JD Vance` are not outcomes. `Yes` and `No` are outcomes.

## Current endpoints

Event metadata:

```text
GET https://gamma-api.polymarket.com/events/slug/<slug>
```

Market metadata:

```text
GET https://gamma-api.polymarket.com/markets/slug/<slug>
```

Historical prices:

```text
GET https://clob.polymarket.com/prices-history
```

Parameters currently used:

```text
market=<outcome token id>
interval=max
```

The CLOB currently returns unreliable errors for absolute `startTs` / `endTs`
requests. Plotize therefore fetches the verified maximum available history and
deterministically applies the requested UTC range locally. Legacy V1 outcome
tokens may no longer have CLOB history after the V2 migration; they are shown
as unavailable rather than as a generic connector failure.

## Response parsing

Fields like `outcomes` and `clobTokenIds` may arrive as JSON strings or lists.

Parallel mapping:

```text
outcomes[0] ↔ clobTokenIds[0]
outcomes[1] ↔ clobTokenIds[1]
```

Malformed or mismatched fields raise `InvalidPolymarketResponseError`.

## Exceptions

- `PolymarketApiError`: request or HTTP failure
- `PolymarketNotFoundError`: missing slug
- `InvalidPolymarketResponseError`: unsupported response shape/value

## URL support

Accepted:

```text
https://polymarket.com/event/<slug>
https://polymarket.com/market/<slug>
```

with optional `www`.

Rejected: other domains, empty slugs, unsupported path types, and extra path segments.

## CLI selection

Market filter:

```text
all
<one exact title>
<title 1>,<title 2>,...
```

Outcome filter:

```text
yes
no
both
```

## Known gap

The parser and client understand both event and market concepts, but `analyze` currently calls `resolve_event()` for every live run. Event URLs are therefore the reliable current workflow.

A future task should either make the CLI event-only or implement a unified event/market resolver.

## Planned improvements

1. complete direct market URL support
2. add guarded live integration checks
3. improve diagnostics for empty periods
4. evaluate fidelity/sampling controls
5. record request metadata for reproducibility
6. add bounded retries if needed
7. reuse HTTP client lifecycle when moving to a server
