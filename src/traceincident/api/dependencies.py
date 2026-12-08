from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from traceincident.providers.ollama import OllamaReportGenerator
from traceincident.services.incidents import IncidentService
from traceincident.services.reports import ReportGenerator, ReportService
from traceincident.storage.incidents import SqlAlchemyIncidentStore
from traceincident.storage.reports import SqlAlchemyReportStore


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


def get_incident_service(
    session: Annotated[Session, Depends(get_session)],
) -> IncidentService:
    return IncidentService(SqlAlchemyIncidentStore(session))


def get_report_generator(request: Request) -> ReportGenerator:
    settings = request.app.state.settings
    return OllamaReportGenerator(
        settings.ollama_model,
        base_url=settings.ollama_base_url,
        timeout_seconds=settings.report_timeout_seconds,
        request_timeout_seconds=settings.ollama_request_timeout_seconds,
    )


def get_report_service(
    request: Request,
    generator: Annotated[ReportGenerator, Depends(get_report_generator)],
) -> ReportService:
    return ReportService(SqlAlchemyReportStore(request.app.state.session_factory), generator)
