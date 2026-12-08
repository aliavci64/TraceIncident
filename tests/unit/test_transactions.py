import sqlite3
from unittest.mock import Mock

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from traceincident.storage.transactions import commit_write


def test_only_sqlite_lock_errors_are_retried() -> None:
    session = Mock(spec=Session)
    error = OperationalError("SELECT missing", {}, sqlite3.OperationalError("no such table"))
    session.commit.side_effect = error
    operation = Mock()

    with pytest.raises(OperationalError):
        commit_write(session, operation)

    assert operation.call_count == 1
    session.rollback.assert_called_once()


def test_extended_busy_code_is_retried_with_fresh_operation() -> None:
    session = Mock(spec=Session)
    cause = sqlite3.OperationalError("database is locked")
    cause.sqlite_errorcode = sqlite3.SQLITE_BUSY_SNAPSHOT
    session.commit.side_effect = [OperationalError("INSERT", {}, cause), None]
    operation = Mock()

    commit_write(session, operation)

    assert operation.call_count == 2
    assert session.commit.call_count == 2
    session.rollback.assert_called_once()
