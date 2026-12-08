from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from traceincident.domain.incidents import EvidenceConflictError, IncidentNotFoundError
from traceincident.domain.reports import (
    GenerationFailure,
    ReportGenerationError,
    ReportInputError,
    ReportNotFoundError,
)
from traceincident.domain.storage import StorageBusyError


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(StorageBusyError)
    def storage_busy(request: Request, error: StorageBusyError) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            headers={"Retry-After": "1"},
            content={"detail": {"code": "database_busy", "message": str(error)}},
        )

    @app.exception_handler(IncidentNotFoundError)
    def incident_not_found(request: Request, error: IncidentNotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={"detail": {"code": "incident_not_found", "message": "Incident not found"}},
        )

    @app.exception_handler(EvidenceConflictError)
    def evidence_conflict(request: Request, error: EvidenceConflictError) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content={
                "detail": {
                    "code": "duplicate_event_ids",
                    "message": "Evidence IDs already exist in this incident",
                    "event_ids": list(error.event_ids),
                }
            },
        )

    @app.exception_handler(ReportNotFoundError)
    def report_not_found(request: Request, error: ReportNotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={"detail": {"code": "report_not_found", "message": "Report not found"}},
        )

    @app.exception_handler(ReportInputError)
    def invalid_report_input(request: Request, error: ReportInputError) -> JSONResponse:
        status_code = 413 if error.code.endswith("limit_exceeded") else 422
        return JSONResponse(
            status_code=status_code,
            content={"detail": {"code": error.code, "message": str(error)}},
        )

    @app.exception_handler(ReportGenerationError)
    def report_generation_failed(request: Request, error: ReportGenerationError) -> JSONResponse:
        status_code = 502
        if error.code == GenerationFailure.TIMEOUT:
            status_code = 504
        elif error.code in {GenerationFailure.UNAVAILABLE, GenerationFailure.MODEL_NOT_INSTALLED}:
            status_code = 503
        return JSONResponse(
            status_code=status_code,
            content={
                "detail": {
                    "code": error.code.value,
                    "message": "Report generation failed; inspect the saved attempt for its status",
                    "report_id": str(error.run_id),
                }
            },
        )
