from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import achtung.plugins  # noqa: F401
from achtung.api.routes import health, incidents, pipeline, reports, resources, routing
from achtung.config import Settings
from achtung.db.base import Base, make_engine, make_session_factory


def create_app(settings: Settings | None = None) -> FastAPI:
    # explicit settings let tests inject :memory: db without touching process env.
    cfg = settings or Settings()
    engine = make_engine(cfg.database_url)
    session_factory = make_session_factory(engine)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        Base.metadata.create_all(engine)
        cfg.upload_dir.mkdir(parents=True, exist_ok=True)
        try:
            yield
        finally:
            engine.dispose()

    application = FastAPI(
        title="Achtung API",
        version="0.1.0",
        description="disaster info, cv incident tagging, relief matching, and road routing",
        lifespan=lifespan,
    )
    application.state.settings = cfg
    application.state.engine = engine
    application.state.session_factory = session_factory

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials="*" not in cfg.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(health.router)
    application.include_router(incidents.router)
    application.include_router(reports.router)
    application.include_router(resources.router)
    application.include_router(routing.router)
    application.include_router(pipeline.router)

    return application


app = create_app()
