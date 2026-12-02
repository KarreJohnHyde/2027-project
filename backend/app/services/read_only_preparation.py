"""Owned read-only metadata sessions, released before slow source I/O.

Never commit or roll back a caller's Session. Database-level read-only mode
also rejects Core/driver writes and flushed changes, not just ORM dirty flags.
"""
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session


class PreparationNotReadOnly(RuntimeError):
    pass


class ReadOnlyPreparation(Session):
    def __init__(self, bind):
        if not isinstance(bind, Engine) or bind.dialect.name not in {"sqlite", "postgresql"}:
            raise PreparationNotReadOnly("READ_ONLY_PREPARATION_ENGINE_REQUIRED")
        self._owned_connection = bind.connect()
        self._released = False
        try:
            if bind.dialect.name == "sqlite":
                self._owned_connection.exec_driver_sql("PRAGMA query_only=ON")
            else:
                self._owned_connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            super().__init__(bind=self._owned_connection, autoflush=False, expire_on_commit=False)
        except BaseException:
            # Initialization can fail after SQLite's connection-local pragma
            # changed. Discard that physical connection rather than pooling it.
            self._owned_connection.invalidate()
            self._owned_connection.close()
            raise

    def finish(self):
        if self._released:
            return
        if self.new or self.dirty or self.deleted:
            raise PreparationNotReadOnly("READ_ONLY_PREPARATION_HAS_PENDING_WRITES")
        self.close()

    def close(self):
        if self._released:
            return
        connection = self._owned_connection
        try:
            super().close()
            connection.rollback()
            if connection.dialect.name == "sqlite":
                connection.exec_driver_sql("PRAGMA query_only=OFF")
                connection.rollback()
        except BaseException:
            # A pooled SQLite connection with query_only still enabled must
            # never be returned for ordinary request writes.
            connection.invalidate()
            raise
        finally:
            self._released = True
            connection.close()


@event.listens_for(ReadOnlyPreparation, "before_flush")
def refuse_flush(session, *_):
    if session.new or session.dirty or session.deleted:
        raise PreparationNotReadOnly("READ_ONLY_PREPARATION_HAS_PENDING_WRITES")
