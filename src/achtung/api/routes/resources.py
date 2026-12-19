from __future__ import annotations

from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select

from achtung.api.deps import DbSession, PluginCtx, UserQueryDep, require_admin_token
from achtung.api.schemas import RankedResourceOut, ResourceCreate, ResourceKind, ResourceOut
from achtung.core.models import RankedResult
from achtung.core.registry import get
from achtung.db.models import ResourceRow

router = APIRouter(prefix="/api/v1", tags=["resources"])


@router.get("/resources", response_model=list[ResourceOut])
def get_resources(
    db: DbSession,
    kind: Annotated[ResourceKind | None, Query()] = None,
) -> list[ResourceRow]:
    stmt = select(ResourceRow).order_by(ResourceRow.id)
    if kind is not None:
        stmt = stmt.where(ResourceRow.kind == kind)
    return list(db.scalars(stmt).all())


@router.post(
    "/resources",
    response_model=ResourceOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin_token)],
)
def post_resource(payload: ResourceCreate, db: DbSession) -> ResourceRow:
    row = ResourceRow(id=f"res-{uuid4().hex[:12]}", **payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.get("/match", response_model=list[RankedResourceOut])
def match_resources(
    ctx: PluginCtx,
    query: UserQueryDep,
    mode: Annotated[Literal["weighted", "baseline"], Query()] = "weighted",
) -> list[RankedResult]:
    matcher = get("matcher")
    if mode == "baseline":
        return matcher.baseline(query, ctx.store.resources)
    return matcher.rank(ctx, query, ctx.store.resources)
