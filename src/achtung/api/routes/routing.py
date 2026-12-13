from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from achtung.api.deps import PluginCtx
from achtung.api.schemas import RouteAlgo, RouteOut
from achtung.core.models import RoutePath
from achtung.core.registry import get

router = APIRouter(prefix="/api/v1", tags=["routing"])


@router.get("/route", response_model=RouteOut)
def compute_route(
    start_lat: Annotated[float, Query(ge=-90.0, le=90.0)],
    start_lon: Annotated[float, Query(ge=-180.0, le=180.0)],
    end_lat: Annotated[float, Query(ge=-90.0, le=90.0)],
    end_lon: Annotated[float, Query(ge=-180.0, le=180.0)],
    ctx: PluginCtx,
    algo: Annotated[RouteAlgo, Query()] = "astar",
) -> RoutePath:
    # TODO(real-data, #33): swap kfs_graph.json for osm graph in sqlite and apply
    # active hazard edge penalties (increasing weights keeps a* heuristic admissible).
    try:
        return get("router").route(ctx, (start_lat, start_lon), (end_lat, end_lon), algo=algo)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
