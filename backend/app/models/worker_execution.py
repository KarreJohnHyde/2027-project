"""Immutable attempt bindings and native-only exit observations.

Neither table releases a reservation. Restore/administrator tampering and
external runtimes require separate clearance; no clinical data is stored here.
"""
from uuid import uuid4
from sqlalchemy import Column,String,Integer,BigInteger,DateTime,JSON,ForeignKey,UniqueConstraint,CheckConstraint,event
from app.database import Base


class WorkerExecutionBinding(Base):
    __tablename__="worker_execution_bindings"
    id=Column(String(36),primary_key=True,default=lambda:str(uuid4()))
    reservation_id=Column(String(36),ForeignKey("worker_capacity_reservations.id"),nullable=False,unique=True)
    worker_instance_id=Column(String(36),ForeignKey("worker_instances.id"),nullable=False)
    generation_token_sha256=Column(String(64),nullable=False)
    generation_kinds_sha256=Column(String(64),nullable=False)
    job_id=Column(Integer,nullable=False)  # audit only, deliberately not a mutable job FK
    job_identity=Column(String(36),nullable=False)
    attempt_number=Column(Integer,nullable=False)
    execution_token=Column(String(36),nullable=False)
    execution_owner=Column(String(96),nullable=False)
    input_sha256=Column(String(64),nullable=False)
    supervisor_pid=Column(Integer,nullable=False)
    supervisor_created_filetime=Column(BigInteger,nullable=False)
    root_pid=Column(Integer,nullable=False)
    root_created_filetime=Column(BigInteger,nullable=False)
    child_token_sha256=Column(String(64),nullable=False)
    supervisor_public_key=Column(String(64),nullable=False)
    limits=Column(JSON,nullable=False)
    digest=Column(String(64),nullable=False)
    created_at=Column(DateTime,nullable=False)
    __table_args__=(UniqueConstraint("job_identity","attempt_number","execution_token",name="uq_worker_execution_claim"),)


class WorkerNativeExitObservation(Base):
    __tablename__="worker_native_exit_observations"
    id=Column(String(36),primary_key=True,default=lambda:str(uuid4()))
    binding_id=Column(String(36),ForeignKey("worker_execution_bindings.id"),nullable=False,unique=True)
    binding_digest=Column(String(64),nullable=False)
    root_exit_code=Column(BigInteger,nullable=False)
    total_processes=Column(Integer,nullable=False)
    active_processes=Column(Integer,nullable=False)
    signature=Column(String(128),nullable=False)
    observed_at=Column(DateTime,nullable=False)
    __table_args__=(CheckConstraint("active_processes = 0 AND total_processes >= 1",name="ck_worker_native_quiescent"),)


def _protect_table(name,connection):
    from sqlalchemy import text
    if connection.dialect.name=="sqlite":
        for action in ("UPDATE","DELETE"):
            connection.execute(text(f"CREATE TRIGGER IF NOT EXISTS {name}_no_{action.lower()} BEFORE {action} ON {name} "
                "BEGIN SELECT RAISE(ABORT,'WORKER_EXECUTION_RECORD_IMMUTABLE'); END"))
        # REPLACE deletes conflicts without DELETE triggers unless recursive
        # triggers are enabled. A BEFORE INSERT guard works independently.
        conflict=("id=NEW.id OR reservation_id=NEW.reservation_id OR "
            "(job_identity=NEW.job_identity AND attempt_number=NEW.attempt_number AND execution_token=NEW.execution_token)"
            if name=="worker_execution_bindings" else "id=NEW.id OR binding_id=NEW.binding_id")
        connection.execute(text(f"CREATE TRIGGER IF NOT EXISTS {name}_no_replace BEFORE INSERT ON {name} "
            f"WHEN EXISTS(SELECT 1 FROM {name} WHERE {conflict}) "
            "BEGIN SELECT RAISE(ABORT,'WORKER_EXECUTION_RECORD_IMMUTABLE'); END"))
    elif connection.dialect.name=="postgresql":
        connection.execute(text("CREATE OR REPLACE FUNCTION medtwin_execution_record_immutable() RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN RAISE EXCEPTION 'WORKER_EXECUTION_RECORD_IMMUTABLE'; END $$"))
        for suffix,action,level in (("immutable","UPDATE OR DELETE","ROW"),("no_truncate","TRUNCATE","STATEMENT")):
            trigger=name+"_"+suffix
            connection.execute(text(f"DROP TRIGGER IF EXISTS {trigger} ON {name}"))
            connection.execute(text(f"CREATE TRIGGER {trigger} BEFORE {action} ON {name} FOR EACH {level} EXECUTE FUNCTION medtwin_execution_record_immutable()"))
    else:raise RuntimeError("WORKER_EXECUTION_DATABASE_UNSUPPORTED")


def protect_execution_tables(connection):
    """Also used by additive migration when tables already exist after restore.

    These triggers protect ordinary SQL writers, not a privileged DB admin.
    Dropping/replacing them or restoring a DB is a separate quarantine boundary.
    """
    for table in (WorkerExecutionBinding.__tablename__,WorkerNativeExitObservation.__tablename__):
        _protect_table(table,connection)


def _protect_created(target,connection,**kwargs):
    # The second create hook can see both tables; create each table's trigger
    # directly to avoid referencing its not-yet-created sibling.
    _protect_table(target.name,connection)


for _model in (WorkerExecutionBinding,WorkerNativeExitObservation):
    event.listen(_model.__table__,"after_create",_protect_created)
