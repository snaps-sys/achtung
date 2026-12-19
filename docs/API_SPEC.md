# achtung backend api spec

rest interface over the five core plugins (`collector`, `retrieval`, `verifier`, `matcher`, `router`) and sqlalchemy persistence for incidents, reports, and aid resources.

## invariants

- rumors stay in `reports` with `verified: false`. no endpoint deletes unverified posts.
- `core/` and `plugins/` stay framework-free. routes hydrate an `InMemoryStore` snapshot per request.
- incident vision tags are the binary `hazard | normal` result from the fixed `MobileNetV3-Large` classifier; `vision_confidence` is an integer in `1..=100`.
- `PATCH /vision` is the coordinator callback only; mobile reads incidents and never calls it.

## endpoints

### `GET /health`

probes sqlite (`SELECT 1`) and calls `health()` on every registered plugin. returns `status: "ok" | "degraded"`, `database: bool`, and `plugins: dict[str, bool]`.

### `POST /api/v1/incidents`

creates a field incident (`201`).

request body:

```json
{
  "type": "flood",
  "severity": "low | medium | high | critical",
  "location": "KFS University gate",
  "description": "",
  "lat": 31.0968,
  "lon": 30.9516
}
```

`type`, `severity`, and `location` are required. invalid fields return `422`.

### `GET /api/v1/incidents`

lists incidents newest first. optional query params: `incident_type`, `severity`, `vision_status`.

### `GET /api/v1/incidents/{incident_id}`

returns one incident (`200`) or `404`.

### `POST /api/v1/incidents/{incident_id}/photo`

accepts multipart `file` (`image/jpeg`, `image/png`, max 10 MiB) and optional `lat` (`-90..90`) + `lon` (`-180..180`) form fields (must be sent together; updates incident coordinates). validates non-empty payload and magic bytes, writes an immutable file under the absolute `ACHTUNG_UPLOAD_DIR` via temp-file replace, sets `photo_path`, sets `vision_status: "pending"` with a deterministic `job_id` from the incident id, photo sha256, and attempt, and submits `coordinator.v1` `SubmitJob` to `ACHTUNG_COORDINATOR_ADDR`. returns `400` on unsupported media types, magic-byte mismatch, empty file, or partial coords, `413` over 10 MiB, `404` for unknown incident ids, and `503` when the coordinator rejects or is unreachable (photo and `pending` state stay saved; re-upload resubmits the same job id). re-uploading an already tagged identical photo returns the existing result without resubmitting; after a terminal failed callback it resubmits with the next attempt suffix.

### `PATCH /api/v1/incidents/{incident_id}/vision`

idempotent coordinator callback. body carries `job_id`, `status: "tagged" | "failed"`, and either binary `label: bool` with integer `confidence` (`1..=100`) for `tagged`, or `failure_reason` for `failed`. maps `label true -> vision_label "normal"`, `false -> "hazard"`, sets `vision_status`, stores `vision_failure_reason`, and clears fields for the other outcome. a stale `job_id` returns `200` without changing state; repeating the same job id and result returns `200` without writes; same job id with a conflicting result or result after the opposite terminal state returns `409`; missing required fields return `422`.

### `GET /api/v1/reports`

query params: `need` (`food | water | shelter | medical | all`, default `all`), `verified` (`bool | null`). runs `retrieval.search` and `verifier.verify`, returning `{confirmed, unverified, total}`.

### `POST /api/v1/reports/sync`

query param: `offline` (`bool | null`, defaults to `ACHTUNG_OFFLINE`). runs `collector.collect` and `verifier.verify`, then merges reports into sqlite without deleting existing rumors. returns `{collected, confirmed, unverified, offline}`.

### `GET /api/v1/resources` and `POST /api/v1/resources`

`GET` lists aid points (optional `kind`). `POST` creates one (`201`) with `kind` (`food | water | shelter | medical`), `name`, `lat`, `lon`, `capacity`, `source`, `trust`, `verified`.

### `GET /api/v1/match`

query params: `lat`, `lon` (required), `need`, `mode` (`weighted | baseline`, default `weighted`). ranks aid points via `matcher.rank` or `matcher.baseline`.

### `GET /api/v1/route`

query params: `start_lat`, `start_lon`, `end_lat`, `end_lon`, `algo` (`astar | dijkstra`, default `astar`). snaps coordinates to the kfs road graph and returns `{nodes, distance_km, algo, expanded}`. returns `400` if no path exists.

### `GET /api/v1/pipeline`

query params: `lat`, `lon` (required), `need`, `algo`. runs `retrieval -> verifier -> matcher -> router` in one call and routes to the top-ranked aid point.
