from __future__ import annotations

from fastapi import APIRouter, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from achtung.api.deps import DbSession
from achtung.api.schemas import HealthOut
from achtung.core.registry import PLUGINS

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthOut)
def health_check(db: DbSession, response: Response) -> HealthOut:
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        db_ok = False

    plugin_status = {p.name: bool(p.health()) for p in PLUGINS}
    all_ok = db_ok and all(plugin_status.values())
    if not all_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthOut(
        status="ok" if all_ok else "degraded",
        database=db_ok,
        plugins=plugin_status,
    )
