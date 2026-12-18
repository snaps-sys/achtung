# Achtung

real-time disaster info, incident tagging, relief matching, and road routing backend (kfs prototype).

## Run

```bash
uv sync --group dev
uv run achtung                                          # starts fastapi on 127.0.0.1:8000
uv run uvicorn achtung.api.app:app --reload             # dev server with reload
uv run achtung --cli --need food                        # plain five-plugin cli demo
uv run pytest -q
uv run ruff check src tests tools
```

## Configuration

environment variables use the `ACHTUNG_` prefix:

- `ACHTUNG_DATABASE_URL` (default `sqlite:///./achtung.db`)
- `ACHTUNG_UPLOAD_DIR` (default `./uploads`; photo paths are resolved to absolute paths, and the coordinator and worker processes must see the same directory)
- `ACHTUNG_COORDINATOR_ADDR` (default `127.0.0.1:50051`; rust `coordinator.v1` gRPC endpoint)
- `ACHTUNG_OFFLINE` (default `false`)

## Layout

- `src/achtung/core/`: frozen contracts, models, base, store, registry, geo
- `src/achtung/plugins/{collector,retrieval,verifier,matcher,router}/`: domain plugins
- `src/achtung/db/`: sqlalchemy 2.0 models, engine/session setup, and repository helpers
- `src/achtung/api/`: fastapi app, pydantic v2 schemas, dependencies, and `/api/v1/*` routes
- `src/achtung/data/`: `kfs_mock.json`, `kfs_graph.json` (osm-derived)
- `docs/API_SPEC.md`: rest endpoint contracts and invariants
- `tests/`: contract, plugin, persistence, and fastapi endpoint tests
