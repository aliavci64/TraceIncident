from fastapi import APIRouter

from traceincident.api.schemas import (
    HealthResponse,
    LogSummaryRequest,
    LogSummaryResponse,
)
from traceincident.services.log_summary import summarize_events

health_router = APIRouter(tags=["health"])
api_router = APIRouter(prefix="/api/v1", tags=["logs"])


@health_router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse()


@api_router.post("/logs/summary", response_model=LogSummaryResponse)
def summarize_logs(payload: LogSummaryRequest) -> LogSummaryResponse:
    summary = summarize_events(event.to_domain() for event in payload.events)
    return LogSummaryResponse.model_validate(summary)
