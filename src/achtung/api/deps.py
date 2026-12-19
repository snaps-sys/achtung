from __future__ import annotations

import hmac
from collections.abc import Generator
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Query, Request, status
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


def _check_token(expected: str | None, provided: str | None) -> None:
    # shortcut: unset token keeps local dev open; set ACHTUNG_*_TOKEN in prod.
    if not expected:
        return
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid token")


def require_callback_token(
    settings: AppSettings,
    x_achtung_token: Annotated[str | None, Header()] = None,
) -> None:
    _check_token(settings.callback_token, x_achtung_token)


def require_admin_token(
    settings: AppSettings,
    x_achtung_token: Annotated[str | None, Header()] = None,
) -> None:
    _check_token(settings.admin_token, x_achtung_token)
