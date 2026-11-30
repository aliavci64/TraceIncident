from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Response, status

from traceincident.api.dependencies import get_report_service
from traceincident.api.pagination import Limit, Offset, PageResponse
from traceincident.api.report_schemas import (
    ReportCreateRequest,
    ReportResponse,
    ReportSummaryResponse,
)
from traceincident.services.reports import ReportService

router = APIRouter(prefix="/api/v1/incidents/{incident_id}/reports", tags=["reports"])
Service = Annotated[ReportService, Depends(get_report_service)]


@router.post("", response_model=ReportResponse, status_code=status.HTTP_201_CREATED)
def create_report(
    incident_id: UUID,
    response: Response,
    service: Service,
    payload: Annotated[ReportCreateRequest | None, Body()] = None,
) -> ReportResponse:
    run = service.create(incident_id, payload.event_ids if payload else None)
    response.headers["Location"] = f"/api/v1/incidents/{incident_id}/reports/{run.id}"
    return ReportResponse.model_validate(run)


@router.get("", response_model=PageResponse[ReportSummaryResponse])
def list_reports(
    incident_id: UUID, service: Service, limit: Limit = 20, offset: Offset = 0
) -> PageResponse[ReportSummaryResponse]:
    return PageResponse[ReportSummaryResponse].model_validate(
        service.list_reports(incident_id, limit, offset)
    )


@router.get("/{report_id}", response_model=ReportResponse)
def get_report(incident_id: UUID, report_id: UUID, service: Service) -> ReportResponse:
    return ReportResponse.model_validate(service.get(incident_id, report_id))
