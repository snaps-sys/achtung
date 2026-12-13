# achtung backend api spec

rest interface over the five core plugins (`collector`, `retrieval`, `verifier`, `matcher`, `router`) and sqlalchemy persistence for incidents, reports, and aid resources.

## invariants

- rumors stay in `reports` with `verified: false`. no endpoint deletes unverified posts.
- `core/` and `plugins/` stay framework-free. routes hydrate an `InMemoryStore` snapshot per request.
- incident vision tags accept the five disaster classes from `cv-disaster-vision`: `flood`, `fire`, `collapsed_structure`, `blocked_road`, `normal`.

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

accepts multipart `file` (`image/jpeg`, `image/png`, `image/webp`, max 10 MiB) and optional `lat` (`-90..90`) + `lon` (`-180..180`) form fields (must be sent together; updates incident coordinates). writes the file under `ACHTUNG_UPLOAD_DIR` and sets `photo_path`. returns `400` on unsupported media types or partial coords, `413` over 10 MiB, `404` for unknown incident ids.

### `PATCH /api/v1/incidents/{incident_id}/vision`

sets `vision_label` (one of the five cv classes), `vision_confidence` (`0.0..1.0`), and `vision_status: "tagged"`.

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
