from collections.abc import Iterator
from typing import Annotated

import httpx2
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


def get_report_generator(request: Request) -> Iterator[ReportGenerator]:
    settings = request.app.state.settings
    with httpx2.Client(
        base_url=settings.ollama_base_url,
        timeout=httpx2.Timeout(settings.report_timeout_seconds, connect=3),
        trust_env=False,
        follow_redirects=False,
    ) as client:
        yield OllamaReportGenerator(client, settings.ollama_model)


def get_report_service(
    request: Request,
    generator: Annotated[ReportGenerator, Depends(get_report_generator)],
) -> ReportService:
    return ReportService(SqlAlchemyReportStore(request.app.state.session_factory), generator)
