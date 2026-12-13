from __future__ import annotations

import argparse

import uvicorn

import achtung.plugins  # noqa: F401
from achtung.core.context import PluginContext
from achtung.core.models import Need, UserQuery
from achtung.core.registry import get
from achtung.core.store import InMemoryStore

KFS_LAT, KFS_LON = 31.0968, 30.9516

NEEDS: tuple[Need, ...] = ("food", "water", "shelter", "medical", "all")


def build_ctx(need: str = "all") -> PluginContext:
    if need not in NEEDS:
        raise ValueError(f"unknown need {need!r}; expected one of {NEEDS}")
    store = InMemoryStore()
    return PluginContext(
        store=store,
        config={"offline": True, "query": UserQuery(need=need, lat=KFS_LAT, lon=KFS_LON)},
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="Achtung SafeReach backend (KFS)")
    ap.add_argument("--need", default="all", choices=NEEDS, help="aid category for --cli mode")
    ap.add_argument("--cli", action="store_true", help="run plain five-plugin demo and exit")
    ap.add_argument("--host", default="127.0.0.1", help="uvicorn bind host")
    ap.add_argument("--port", type=int, default=8000, help="uvicorn bind port")
    ap.add_argument("--reload", action="store_true", help="enable uvicorn auto-reload")
    args = ap.parse_args()

    if args.cli:
        ctx = build_ctx(args.need)
        q: UserQuery = ctx.config["query"]
        print(f"Need: {q.need}  (user: KFS University, {KFS_LAT}, {KFS_LON})\n")
        for name in ("collector", "retrieval", "verifier", "matcher", "router"):
            try:
                get(name).run(ctx)
                print(f"[{name}] ok")
            except NotImplementedError:
                print(f"[{name}] TODO(owner): not implemented")
        return

    uvicorn.run("achtung.api.app:app", host=args.host, port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
