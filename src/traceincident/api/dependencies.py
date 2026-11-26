from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from traceincident.services.incidents import IncidentService
from traceincident.storage.incidents import SqlAlchemyIncidentStore


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


def get_incident_service(
    session: Annotated[Session, Depends(get_session)],
) -> IncidentService:
    return IncidentService(SqlAlchemyIncidentStore(session))
