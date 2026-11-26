from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from traceincident.domain.incidents import EvidenceConflictError, IncidentNotFoundError


def register_exception_handlers(app: FastAPI) -> None:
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
