import sqlite3
from collections.abc import Callable
from time import sleep

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from traceincident.domain.storage import StorageBusyError

MAX_WRITE_ATTEMPTS = 3


def commit_write(session: Session, operation: Callable[[], None]) -> None:
    for attempt in range(MAX_WRITE_ATTEMPTS):
        try:
            operation()
            session.commit()
            return
        except OperationalError as error:
            session.rollback()
            code = getattr(error.orig, "sqlite_errorcode", 0)
            if code & 0xFF not in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}:
                raise
            if attempt == MAX_WRITE_ATTEMPTS - 1:
                raise StorageBusyError("Database is busy; retry the request") from error
            sleep(0.025 * 2**attempt)
        except Exception:
            session.rollback()
            raise
