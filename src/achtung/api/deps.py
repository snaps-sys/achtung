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


def _check_bearer(expected: str | None, authorization: str | None) -> None:
    if expected is None:
        return
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(token, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid or missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )


def require_callback_auth(
    settings: AppSettings,
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    _check_bearer(settings.callback_token, authorization)


def require_admin_auth(
    settings: AppSettings,
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    _check_bearer(settings.admin_token, authorization)
