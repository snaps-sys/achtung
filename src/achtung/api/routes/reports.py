from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from achtung.api.deps import AppSettings, DbSession, PluginCtx, require_admin_token
from achtung.api.schemas import ReportListOut, SyncReportsOut
from achtung.core.context import PluginContext
from achtung.core.models import Need, UserQuery
from achtung.core.registry import get
from achtung.core.store import InMemoryStore
from achtung.db.store import upsert_reports

router = APIRouter(prefix="/api/v1/reports", tags=["reports"])


@router.get("", response_model=ReportListOut)
def list_reports(
    ctx: PluginCtx,
    need: Annotated[Need, Query()] = "all",
    verified: Annotated[bool | None, Query()] = None,
) -> dict[str, object]:
    # retrieval ignores coords, UserQuery still requires two floats.
    query = UserQuery(need=need, lat=0.0, lon=0.0)
    hits = get("retrieval").search(ctx, query)
    confirmed, unverified = get("verifier").verify(ctx, hits)

    if verified is True:
        unverified = []
    elif verified is False:
        confirmed = []

    return {
        "confirmed": confirmed,
        "unverified": unverified,
        "total": len(confirmed) + len(unverified),
    }


@router.post(
    "/sync",
    response_model=SyncReportsOut,
    dependencies=[Depends(require_admin_token)],
)
def sync_reports(
    db: DbSession,
    settings: AppSettings,
    offline: Annotated[bool | None, Query()] = None,
) -> SyncReportsOut:
    effective_offline = settings.offline if offline is None else offline
    # Collector.collect calls ctx.store.clear() + load_mock(), needs scratch store until #13.
    ctx = PluginContext(store=InMemoryStore(), config={"offline": effective_offline})

    collected = get("collector").collect(ctx)
    confirmed, unverified = get("verifier").verify(ctx, collected)
    upsert_reports(db, [*confirmed, *unverified])

    return SyncReportsOut(
        collected=len(collected),
        confirmed=len(confirmed),
        unverified=len(unverified),
        offline=effective_offline,
    )
