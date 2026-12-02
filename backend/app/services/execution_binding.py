"""Persist a suspended root's immutable authority with bounded metadata waits.

Native observations are signed by a key the child never receives. They are
native-only evidence, not a reservation release or restore/external clearance.
"""
from __future__ import annotations
from dataclasses import asdict,dataclass
from datetime import datetime,timezone
import hashlib,json,secrets,uuid

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey,Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from sqlalchemy import create_engine,event,select
from sqlalchemy.engine import URL
from sqlalchemy.pool import NullPool
from sqlalchemy.orm import Session

from app.models.entities import QueuedJob,UploadedFile,User,WorkerCapacityReservation,WorkerInstance
from app.models.worker_execution import WorkerExecutionBinding,WorkerNativeExitObservation
from app.services import job_queue,worker_registry
from app.services.windows_process import NativeProcessIdentity,current_process_identity


class ExecutionBindingError(job_queue.JobExecutionRefused):
    """Fixed metadata failure, never containing credentials or clinical input."""


def _encode(value):
    if isinstance(value,datetime):
        if value.tzinfo is not None:value=value.astimezone(timezone.utc).replace(tzinfo=None)
        return value.isoformat(timespec="microseconds")+"Z"
    raise TypeError("EXECUTION_METADATA_NOT_JSON")


def canonical(value):return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False,default=_encode).encode()
def digest(value):return hashlib.sha256(canonical(value)).hexdigest()
def token_hash(value):return hashlib.sha256(value.encode()).hexdigest()


@dataclass(frozen=True,repr=False)
class SupervisorPermit:
    binding_id:str
    child_token:str
    signer:Ed25519PrivateKey
    parent:NativeProcessIdentity

    @classmethod
    def create(cls):return cls(str(uuid.uuid4()),secrets.token_hex(32),Ed25519PrivateKey.generate(),current_process_identity())

    @property
    def public_key(self):return self.signer.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw).hex()

    def handoff(self):return canonical({"binding_id":self.binding_id,"child_token":self.child_token})+b"\n"


BINDING_FIELDS=("id","reservation_id","worker_instance_id","generation_token_sha256","generation_kinds_sha256","job_id","job_identity","attempt_number","execution_token",
    "execution_owner","input_sha256","supervisor_pid","supervisor_created_filetime","root_pid","root_created_filetime",
    "child_token_sha256","supervisor_public_key","limits","created_at")


def binding_values(row):return {name:getattr(row,name) for name in BINDING_FIELDS}


def checked_inputs(db,claim):
    job=job_queue._own_result(db,claim)
    timestamp=db.scalar(select(worker_registry._clock(db.get_bind())))
    if (job.status!="RUNNING" or job.lease_owner!=claim.lease_owner or job.cancel_requested
            or job.lease_expires_at is None or job.lease_expires_at<=timestamp):
        raise ExecutionBindingError("EXECUTION_BINDING_JOB_REVOKED")
    # This prepared profile executes one real native CPU path. Other workloads
    # retain the existing runner until their external boundaries are integrated.
    snapshot=job_queue.HandlerJobSnapshot.capture(job)
    return job,snapshot_fingerprint(db,snapshot)


def authorized_requester(db,job):
    """Apply the canonical current write policy without persisting its details.

    These are fresh database checks, not a browser-session or historical-access
    attestation. A grant revoked after this check still needs later checkpoints.
    """
    from fastapi import HTTPException
    from app.services.auth import verify_case_access
    actor=db.get(User,job.requested_by_id,populate_existing=True) if job.requested_by_id else None
    if actor is None or not actor.is_active or job.case_id is None:
        raise ExecutionBindingError("EXECUTOR_REQUESTER_NOT_AUTHORIZED")
    try:verify_case_access(job.case_id,actor,db,access="write")
    except HTTPException:
        raise ExecutionBindingError("EXECUTOR_REQUESTER_NOT_AUTHORIZED") from None


def snapshot_fingerprint(db,snapshot):
    source=db.get(UploadedFile,snapshot.file_id,populate_existing=True)
    return source_fingerprint(snapshot,source)


def source_fingerprint(snapshot,source):
    if (snapshot.kind!="UPLOAD_ANALYSIS" or snapshot.resource!="CPU" or source is None or source.case_id!=snapshot.case_id
            or source.modality.value!="REPORT" or not source.is_associated or source.withdrawn_at is not None or source.superseded_by_file_id is not None
            or not source.file_path.lower().endswith(".txt") or source.mime_type!="text/plain"):
        raise ExecutionBindingError("EXECUTION_BOUNDARY_NOT_IMPLEMENTED_FOR_INPUT")
    state={name:getattr(source,name) for name in ("id","case_id","examination_id","file_hash","file_path","mime_type","file_size_bytes",
        "is_associated","withdrawn_at","superseded_by_file_id")}
    state["modality"]=source.modality.value
    return digest({"job":asdict(snapshot),"source":state})


@dataclass(frozen=True,repr=False)
class FrozenReportSource:
    id:int
    case_id:int
    examination_id:int|None
    file_hash:str
    file_path:str
    modality:object
    is_associated:bool
    withdrawn_at:datetime|None
    superseded_by_file_id:int|None


class SupervisorStore:
    """Separate no-pool connections; never alters the API/worker's pool settings.

    Driver connect/SQL lock waits are bounded, not arbitrary kernel or hardware
    stalls. No watchdog thread is advertised as a substitute for those bounds.
    """
    def __init__(self,url:URL):
        if not isinstance(url,URL):raise ValueError("SUPERVISOR_DATABASE_URL_REQUIRED")
        self.url=url
        if url.get_backend_name()=="sqlite":
            from pathlib import Path
            if not url.database or url.database==":memory:" or not Path(url.database).is_absolute():
                raise ValueError("SUPERVISOR_FILE_DATABASE_REQUIRED")
            args={"timeout":1,"check_same_thread":False}
        elif url.get_backend_name()=="postgresql":
            args={"connect_timeout":2,"options":(url.query.get("options","")+" -c statement_timeout=1500 -c lock_timeout=750").strip()}
        else:raise ValueError("SUPERVISOR_DATABASE_UNSUPPORTED")
        self.engine=create_engine(url,connect_args=args,poolclass=NullPool,hide_parameters=True,echo=False)
        if url.get_backend_name()=="sqlite":
            @event.listens_for(self.engine,"connect")
            def configure(connection,_record):
                cursor=connection.cursor()
                try:
                    cursor.execute("PRAGMA foreign_keys=ON")
                    cursor.execute("PRAGMA busy_timeout=1000")
                finally:cursor.close()

    def close(self):self.engine.dispose()

    def bind_suspended(self,claim,identity,permit,native,limits):
        root=native.process.identity()
        if (permit.parent!=current_process_identity() or native.process.poll() is not None
                or native.snapshot()["state"]!="SPAWNING"):
            raise ExecutionBindingError("EXECUTION_ROOT_NOT_OWNED_AND_SUSPENDED")
        actual=native.snapshot()
        if actual["memory_limit_bytes"]!=limits["memory_bytes"] or actual["active_process_limit"]!=limits["max_processes"]:
            raise ExecutionBindingError("EXECUTION_NATIVE_LIMIT_MISMATCH")
        with Session(self.engine) as db:
            # Same lock order as claims: queue coordination, then generation.
            job_queue._lock_claim_transaction(db)
            generation=db.execute(select(WorkerInstance).where(worker_registry._owned(identity),
                worker_registry._fresh(self.engine),WorkerInstance.state=="BUSY").with_for_update()).scalar_one_or_none()
            if generation is None or identity.execution_policy!="SUPERVISED":raise ExecutionBindingError("EXECUTION_GENERATION_REVOKED")
            try:kinds=worker_registry._kinds(generation.supported_kinds)
            except ValueError:raise ExecutionBindingError("EXECUTION_GENERATION_REVOKED") from None
            if kinds!=identity.kinds:raise ExecutionBindingError("EXECUTION_GENERATION_REVOKED")
            job,input_sha=checked_inputs(db,claim)
            authorized_requester(db,job)
            hold=db.execute(select(WorkerCapacityReservation).where(
                WorkerCapacityReservation.job_id==claim.job_id,WorkerCapacityReservation.attempt_number==claim.attempt_number,
                WorkerCapacityReservation.worker_instance_id==identity.instance_id,
                WorkerCapacityReservation.execution_owner==claim.lease_owner,
                WorkerCapacityReservation.resource==job.resource,WorkerCapacityReservation.state=="HELD").with_for_update()).scalar_one_or_none()
            if (hold is None or hold.original_job_id!=claim.job_id or job.worker_instance_id!=identity.instance_id
                    or generation.stopped_at is not None):raise ExecutionBindingError("EXECUTION_RESERVATION_MISMATCH")
            values=dict(id=permit.binding_id,reservation_id=hold.id,worker_instance_id=identity.instance_id,
                generation_token_sha256=identity.token_sha256,generation_kinds_sha256=worker_registry._digest(identity.kinds),
                job_id=claim.job_id,job_identity=claim.reference.nonce,attempt_number=claim.attempt_number,
                execution_token=claim.execution_token,execution_owner=claim.lease_owner,input_sha256=input_sha,
                supervisor_pid=permit.parent.pid,supervisor_created_filetime=permit.parent.created_filetime,
                root_pid=root.pid,root_created_filetime=root.created_filetime,child_token_sha256=token_hash(permit.child_token),
                supervisor_public_key=permit.public_key,limits=limits,created_at=db.scalar(select(worker_registry._clock(self.engine))))
            db.add(WorkerExecutionBinding(**values,digest=digest(values)))
            db.commit()  # ResumeThread remains blocked until this real commit returns.

    def load_child(self,binding_id,child_token):
        """Validate capability and exact root before any handler/model import."""
        with Session(self.engine) as db:
            row=db.get(WorkerExecutionBinding,binding_id)
            root=current_process_identity()
            if (row is None or not secrets.compare_digest(row.child_token_sha256,token_hash(child_token))
                    or (row.root_pid,row.root_created_filetime)!=(root.pid,root.created_filetime)
                    or digest(binding_values(row))!=row.digest):
                raise ExecutionBindingError("EXECUTOR_BINDING_INVALID")
            job=self._current_execution(db,row,row.input_sha256)
            authority=job_queue.ExecutionClaim(row.job_id,row.attempt_number,row.execution_token,row.execution_owner,job.max_attempts,
                job_queue.JobReference(row.job_id,row.job_identity))
            return authority,row.input_sha256

    def _current_execution(self,db,binding,input_sha):
        """One complete live claim/hold/access check, reused at source use.

        Always compare the persisted job's inputs as well as the caller's frozen
        snapshot. Refreshing only the source row cannot detect changed authority.
        """
        claim=job_queue.ExecutionClaim(binding.job_id,binding.attempt_number,binding.execution_token,binding.execution_owner,0,
            job_queue.JobReference(binding.job_id,binding.job_identity))
        try:job,observed=checked_inputs(db,claim)
        except job_queue.JobLeaseLost:
            raise ExecutionBindingError("EXECUTION_BINDING_JOB_REVOKED") from None
        if observed!=input_sha or job.worker_instance_id!=binding.worker_instance_id:
            raise ExecutionBindingError("EXECUTOR_INPUT_BINDING_CHANGED")
        hold=db.get(WorkerCapacityReservation,binding.reservation_id,populate_existing=True)
        if (hold is None or hold.job_id!=binding.job_id or hold.original_job_id!=binding.job_id
                or hold.attempt_number!=binding.attempt_number or hold.worker_instance_id!=binding.worker_instance_id
                or hold.execution_owner!=binding.execution_owner or hold.resource!=job.resource or hold.state!="HELD"
                or not self._generation_valid(db,binding)):
            raise ExecutionBindingError("EXECUTOR_RESERVATION_OR_GENERATION_REVOKED")
        authorized_requester(db,job)
        return job

    def _generation_valid(self,db,binding):
        row=db.execute(select(WorkerInstance).where(WorkerInstance.id==binding.worker_instance_id,
            WorkerInstance.token_sha256==binding.generation_token_sha256,WorkerInstance.kinds_sha256==binding.generation_kinds_sha256,
            WorkerInstance.state=="BUSY",WorkerInstance.execution_policy=="SUPERVISED",WorkerInstance.stopped_at.is_(None),
            WorkerInstance.started_at<=binding.created_at,WorkerInstance.started_at<=WorkerInstance.heartbeat_at,
            worker_registry._fresh(self.engine)).execution_options(populate_existing=True)).scalar_one_or_none()
        if row is None:return False
        try:return worker_registry._digest(worker_registry._kinds(row.supported_kinds))==binding.generation_kinds_sha256
        except ValueError:return False

    def validate_snapshot(self,db,snapshot,binding_id,input_sha):
        binding=db.get(WorkerExecutionBinding,binding_id,populate_existing=True)
        if (binding is None or binding.input_sha256!=input_sha or digest(binding_values(binding))!=binding.digest
                or snapshot_fingerprint(db,snapshot)!=input_sha or not self._generation_valid(db,binding)):
            raise ExecutionBindingError("EXECUTOR_INPUT_OR_GENERATION_BINDING_CHANGED")
        self._current_execution(db,binding,input_sha)

    def capture_source(self,db,snapshot,record,binding_id,input_sha):
        """Bind the actual handler-loaded row and immutable plaintext bytes.

        No plaintext copy is written. The exact verified bytes are supplied to
        the parser, so neither a weak ORM reference nor a later file reopen can
        substitute another source after this point.
        """
        from pathlib import Path
        from app.services import upload_store
        from app.services.storage_crypto import StorageCryptoError,StorageLimitError
        from app.services.read_only_preparation import ReadOnlyPreparation,PreparationNotReadOnly
        if not isinstance(db,ReadOnlyPreparation):
            raise ExecutionBindingError("EXECUTOR_SOURCE_PREPARATION_NOT_READ_ONLY")
        binding=db.get(WorkerExecutionBinding,binding_id,populate_existing=True)
        if (binding is None or binding.input_sha256!=input_sha or digest(binding_values(binding))!=binding.digest
                or source_fingerprint(snapshot,record)!=input_sha or not self._generation_valid(db,binding)):
            raise ExecutionBindingError("EXECUTOR_SOURCE_BINDING_CHANGED")
        frozen=FrozenReportSource(**{name:getattr(record,name) for name in FrozenReportSource.__dataclass_fields__})
        expected_size=record.file_size_bytes
        try:db.finish()
        except PreparationNotReadOnly:
            raise ExecutionBindingError("EXECUTOR_SOURCE_PREPARATION_NOT_READ_ONLY") from None
        chunks=[];size=0
        try:
            for block in upload_store.stream(Path(frozen.file_path),max_plaintext_bytes=25*1024**2):
                size+=len(block)
                if size>25*1024**2:raise ExecutionBindingError("EXECUTOR_TEXT_SOURCE_LIMIT_EXCEEDED")
                chunks.append(block)
            content=b"".join(chunks)
            if size!=expected_size or hashlib.sha256(content).hexdigest()!=frozen.file_hash:
                raise ExecutionBindingError("EXECUTOR_SOURCE_BYTES_CHANGED")
        except ExecutionBindingError:
            raise
        except StorageLimitError:
            raise ExecutionBindingError("EXECUTOR_TEXT_SOURCE_LIMIT_EXCEEDED") from None
        except StorageCryptoError:
            raise ExecutionBindingError("EXECUTOR_SOURCE_DECRYPTION_FAILED") from None
        except MemoryError:
            raise ExecutionBindingError("EXECUTOR_SOURCE_MEMORY_EXHAUSTED") from None
        except OSError:
            raise ExecutionBindingError("EXECUTOR_SOURCE_READ_FAILED") from None
        except Exception:
            # An unexpected storage implementation/configuration exception can
            # contain source text, paths or key material. Keep it out of the
            # canonical handler's generic persisted exception message.
            raise ExecutionBindingError("EXECUTOR_SOURCE_READ_FAILED") from None
        # Start a new bounded metadata read after the stream. An older handler
        # snapshot must never conceal a committed withdrawal or authority change.
        with Session(self.engine) as current:
            self.validate_snapshot(current,snapshot,binding_id,input_sha)
        return frozen,content

    def observe_native_exit(self,permit,native):
        """Only this parent's owned job handle can supply this observation."""
        if permit.parent!=current_process_identity() or not native.wait_quiescent(0):
            raise ExecutionBindingError("NATIVE_EXIT_NOT_CONFIRMED")
        state=native.snapshot();root=native.process.identity();code=native.process.poll()
        if state["active_processes"]!=0 or state["total_processes"]<1 or code is None:
            raise ExecutionBindingError("NATIVE_EXIT_NOT_CONFIRMED")
        with Session(self.engine) as db:
            row=db.get(WorkerExecutionBinding,permit.binding_id)
            if (row is None or row.supervisor_public_key!=permit.public_key or digest(binding_values(row))!=row.digest
                    or (row.root_pid,row.root_created_filetime)!=(root.pid,root.created_filetime)
                    or (row.supervisor_pid,row.supervisor_created_filetime)!=(permit.parent.pid,permit.parent.created_filetime)):
                raise ExecutionBindingError("NATIVE_EXIT_BINDING_MISMATCH")
            values=dict(id=str(uuid.uuid4()),binding_id=row.id,binding_digest=row.digest,root_exit_code=code,
                total_processes=state["total_processes"],active_processes=state["active_processes"],
                observed_at=db.scalar(select(worker_registry._clock(self.engine))))
            signature=permit.signer.sign(b"medtwin.native-exit.v1\0"+canonical(values)).hex()
            observation=WorkerNativeExitObservation(**values,signature=signature)
            db.add(observation);db.flush();identifier=observation.id;db.commit()
            return identifier


def verify_native_observation(binding,observation):
    """Integrity check only: no external/restore proof or capacity-release effect."""
    if (digest(binding_values(binding))!=binding.digest or observation.binding_id!=binding.id
            or observation.binding_digest!=binding.digest or observation.active_processes!=0 or observation.total_processes<1):return False
    values={name:getattr(observation,name) for name in ("id","binding_id","binding_digest","root_exit_code","total_processes","active_processes","observed_at")}
    try:Ed25519PublicKey.from_public_bytes(bytes.fromhex(binding.supervisor_public_key)).verify(
        bytes.fromhex(observation.signature),b"medtwin.native-exit.v1\0"+canonical(values))
    except (ValueError,TypeError):return False
    except Exception as exc:
        from cryptography.exceptions import InvalidSignature
        if isinstance(exc,InvalidSignature):return False
        raise
    return True
