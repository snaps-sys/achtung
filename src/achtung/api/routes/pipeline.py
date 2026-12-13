from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from achtung.api.deps import PluginCtx, UserQueryDep
from achtung.api.schemas import PipelineOut, RouteAlgo
from achtung.core.registry import get

router = APIRouter(prefix="/api/v1", tags=["pipeline"])


@router.get("/pipeline", response_model=PipelineOut)
def run_full_pipeline(
    ctx: PluginCtx,
    query: UserQueryDep,
    algo: Annotated[RouteAlgo, Query()] = "astar",
) -> dict[str, object]:
    hits = get("retrieval").search(ctx, query)
    confirmed, unverified = get("verifier").verify(ctx, hits)
    ranked = get("matcher").rank(ctx, query, ctx.store.resources)

    route = None
    if ranked:
        best = ranked[0].resource
        route = get("router").route(ctx, (query.lat, query.lon), (best.lat, best.lon), algo=algo)

    return {
        "need": query.need,
        "collected": len(ctx.store.reports),
        "confirmed": confirmed,
        "unverified": unverified,
        "ranked": ranked,
        "route": route,
    }
