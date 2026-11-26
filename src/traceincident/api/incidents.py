from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from traceincident.api.dependencies import get_incident_service
from traceincident.api.incident_schemas import (
    IncidentCreateRequest,
    IncidentResponse,
    LogEventResponse,
    LogsAddedResponse,
    PageResponse,
)
from traceincident.api.schemas import LogSummaryRequest, LogSummaryResponse
from traceincident.services.incidents import IncidentService

router = APIRouter(prefix="/api/v1/incidents", tags=["incidents"])
Service = Annotated[IncidentService, Depends(get_incident_service)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


@router.post("", response_model=IncidentResponse, status_code=status.HTTP_201_CREATED)
def create_incident(
    payload: IncidentCreateRequest, response: Response, service: Service
) -> IncidentResponse:
    incident = service.create(payload.title, payload.description)
    response.headers["Location"] = f"/api/v1/incidents/{incident.id}"
    return IncidentResponse.model_validate(incident)


@router.get("", response_model=PageResponse[IncidentResponse])
def list_incidents(
    service: Service, limit: Limit = 20, offset: Offset = 0
) -> PageResponse[IncidentResponse]:
    return PageResponse[IncidentResponse].model_validate(service.list_incidents(limit, offset))


@router.get("/{incident_id}", response_model=IncidentResponse)
def get_incident(incident_id: UUID, service: Service) -> IncidentResponse:
    return IncidentResponse.model_validate(service.get(incident_id))


@router.post(
    "/{incident_id}/logs",
    response_model=LogsAddedResponse,
    status_code=status.HTTP_201_CREATED,
)
def append_logs(
    incident_id: UUID, payload: LogSummaryRequest, service: Service
) -> LogsAddedResponse:
    events = [event.to_domain() for event in payload.events]
    return LogsAddedResponse(added_count=service.append_logs(incident_id, events))


@router.get("/{incident_id}/logs", response_model=PageResponse[LogEventResponse])
def list_logs(
    incident_id: UUID, service: Service, limit: Limit = 20, offset: Offset = 0
) -> PageResponse[LogEventResponse]:
    return PageResponse[LogEventResponse].model_validate(
        service.list_logs(incident_id, limit, offset)
    )


@router.get("/{incident_id}/summary", response_model=LogSummaryResponse)
def summarize_incident(incident_id: UUID, service: Service) -> LogSummaryResponse:
    return LogSummaryResponse.model_validate(service.summarize(incident_id))
