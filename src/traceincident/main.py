from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.orm import sessionmaker

from traceincident.api.errors import register_exception_handlers
from traceincident.api.incidents import router as incident_router
from traceincident.api.reports import router as report_router
from traceincident.api.routes import api_router, health_router
from traceincident.config import Settings
from traceincident.storage.database import create_database_engine


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine = create_database_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(
        title="TraceIncident",
        version="0.1.0",
        description="Evidence preparation for software incident investigation.",
        lifespan=lifespan,
    )
    app.state.session_factory = sessionmaker(engine, expire_on_commit=False)
    app.state.settings = settings
    app.include_router(health_router)
    app.include_router(api_router)
    app.include_router(incident_router)
    app.include_router(report_router)
    register_exception_handlers(app)
    return app
