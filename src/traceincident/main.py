from fastapi import FastAPI

from traceincident.api.routes import api_router, health_router


def create_app() -> FastAPI:
    app = FastAPI(
        title="TraceIncident",
        version="0.1.0",
        description="Evidence preparation for software incident investigation.",
    )
    app.include_router(health_router)
    app.include_router(api_router)
    return app
