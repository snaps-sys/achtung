from __future__ import annotations

from collections.abc import Generator
from typing import Annotated

from fastapi import Depends, Query, Request
from sqlalchemy.orm import Session

from achtung.config import Settings
from achtung.core.context import PluginContext
from achtung.core.models import Need, UserQuery
from achtung.db.store import SqlStore


def get_db(request: Request) -> Generator[Session]:
    db: Session = request.app.state.session_factory()
    try:
        yield db
    finally:
        db.close()


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]


def get_ctx(db: DbSession, settings: AppSettings) -> PluginContext:
    return PluginContext(
        store=SqlStore(db),
        config={"offline": settings.offline},
    )


def get_user_query(
    lat: Annotated[float, Query(ge=-90.0, le=90.0)],
    lon: Annotated[float, Query(ge=-180.0, le=180.0)],
    need: Annotated[Need, Query()] = "all",
) -> UserQuery:
    return UserQuery(need=need, lat=lat, lon=lon)


PluginCtx = Annotated[PluginContext, Depends(get_ctx)]
UserQueryDep = Annotated[UserQuery, Depends(get_user_query)]
