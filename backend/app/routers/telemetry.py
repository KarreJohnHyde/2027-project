"""Case-bound, client-acknowledged EDF/BDF replay. No live hardware or organ deformation."""
from __future__ import annotations
import asyncio
import hashlib
import json
import logging
from pathlib import Path
import threading
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import CORS_ORIGINS
from app.database import SessionLocal, get_db, release_connection
from app.models.entities import User, ModalityType
from app.routers.modalities import _upload
from app.services import browser_sessions, edf_reader, upload_store
from app.services.auth import get_current_user, user_from_bearer

router = APIRouter(tags=["Recorded telemetry"])
_guard = threading.Lock()
_connections: dict[int, int] = {}
_transport_connections = 0
logger = logging.getLogger(__name__)
START_TIMEOUT_SECONDS = 5
ACK_TIMEOUT_SECONDS = 10


class ReplayStart(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    start_s: float = Field(default=0, ge=0)
    window_s: float = Field(default=1, ge=.1, le=2)
    channels: list[int] = Field(min_length=1, max_length=4)
    max_points: int = Field(default=256, ge=50, le=512)
    bearer_token: str | None = Field(default=None, min_length=1, max_length=2048)

    @field_validator("channels")
    @classmethod
    def valid_channels(cls, channels):
        if len(channels) != len(set(channels)) or any(not 0 <= channel <= 4095 for channel in channels):
            raise ValueError("CHANNEL_SELECTION_INVALID")
        return channels


class ReplayAck(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    ack: int = Field(ge=0)


class TelemetryStatus(BaseModel):
    mode: Literal["RECORDED_SIGNAL_REPLAY"] = "RECORDED_SIGNAL_REPLAY"
    live_hardware_available: Literal[False] = False
    physiological_deformation_validated: Literal[False] = False
    maximum_channels: int = 4
    maximum_points_per_channel: int = 512
    maximum_window_seconds: float = 2
    maximum_connection_seconds: int = 60


class SignalChannel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    index: int
    label: str
    unit: str
    sampling_rate_hz: float = Field(gt=0)
    points: int = Field(ge=0, le=512)
    seconds_per_point: float | None
    min: list[float] = Field(max_length=512)
    max: list[float] = Field(max_length=512)
    window_min: float | None
    window_max: float | None


class SignalWindow(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    start_s: float = Field(ge=0)
    duration_s: float = Field(gt=0, le=2)
    recording_duration_s: float = Field(gt=0)
    channels: list[SignalChannel] = Field(min_length=1, max_length=4)
    reduction: str


class ReplayResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    schema_version: Literal["medtwin.recorded-telemetry.v1"] = "medtwin.recorded-telemetry.v1"
    kind: Literal["recorded_window", "recording_end"]
    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    case_id: int
    upload_id: int
    clinical_deformation: Literal[False] = False
    sequence: int | None = None
    window: SignalWindow | None = None
    next_start_s: float | None = None
    processing_ms: float | None = None
    recording_duration_s: float | None = None


@router.get("/telemetry", response_model=TelemetryStatus)
def capabilities(current_user: User = Depends(get_current_user)):
    return TelemetryStatus()


def _user(db, bearer, cookie):
    if bearer: return user_from_bearer(bearer, db)
    if cookie:
        user, _ = browser_sessions.resolve(db, cookie)
        if user is not None and user.is_active: return user
    raise HTTPException(401, detail="AUTH_REQUIRED")


def _frame(db, user, case_id: int, upload_id: int, command: ReplayStart, expected_hash=None):
    record = _upload(upload_id, db, user)
    if record.case_id != case_id: raise HTTPException(404, detail="SOURCE_NOT_IN_CASE")
    if record.modality != ModalityType.SIGNAL: raise HTTPException(422, detail="DIGITAL_EDF_BDF_REQUIRED")
    if record.file_size_bytes > 64*1024**2: raise HTTPException(413, detail="REPLAY_SOURCE_SIZE_LIMIT")
    path, digest = Path(record.file_path), record.file_hash
    if expected_hash is not None and digest != expected_hash: raise HTTPException(409, detail="SOURCE_CHANGED")
    release_connection(db)
    started = time.perf_counter()
    try:
        with upload_store.materialize(path) as plain:
            with plain.open("rb") as source: actual = hashlib.file_digest(source, "sha256").hexdigest()
            if actual != digest: raise HTTPException(409, detail="SOURCE_HASH_MISMATCH")
            header = edf_reader.read_file_header(plain)
            if not set(command.channels) <= {signal.index for signal in header.data_signals}:
                raise HTTPException(422, detail="REPLAY_CHANNEL_NOT_PRESENT")
            total = header.records * header.record_duration_s
            if command.start_s >= total or total-command.start_s < .1:
                return {"kind": "recording_end", "source_sha256": digest, "recording_duration_s": total}
            duration = min(command.window_s, total-command.start_s)
            window = edf_reader.preview(plain, header, command.start_s, duration, command.channels, command.max_points)
    except edf_reader.EdfError as exc:
        raise HTTPException(422, detail="SIGNAL_REPLAY_INPUT_INVALID") from exc
    return {"kind": "recorded_window", "source_sha256": digest, "window": window,
            "next_start_s": command.start_s+duration, "processing_ms": (time.perf_counter()-started)*1000}


@router.post("/cases/{case_id}/telemetry/{upload_id}", response_model=ReplayResponse, response_model_exclude_none=True)
def preview(case_id: int, upload_id: int, command: ReplayStart, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    # HTTP authentication remains exclusively the normal request credential path.
    if command.bearer_token is not None: raise HTTPException(422, detail="USE_REQUEST_AUTHENTICATION")
    return {"schema_version": "medtwin.recorded-telemetry.v1", "case_id": case_id, "upload_id": upload_id,
            "clinical_deformation": False, **_frame(db, user, case_id, upload_id, command)}


def _authorized_frame(bearer, cookie, case_id, upload_id, command, expected_hash):
    with SessionLocal() as db:
        user = _user(db, bearer, cookie)
        return user.id, _frame(db, user, case_id, upload_id, command, expected_hash)


def _slot(user_id: int, acquire: bool):
    with _guard:
        count = _connections.get(user_id, 0)
        if acquire:
            if count >= 2 or sum(_connections.values()) >= 8: raise HTTPException(429, detail="REPLAY_CONNECTION_LIMIT")
            _connections[user_id] = count+1
        elif count <= 1: _connections.pop(user_id, None)
        else: _connections[user_id] = count-1


def _transport_slot(acquire: bool) -> bool:
    global _transport_connections
    with _guard:
        if acquire:
            if _transport_connections >= 16: return False
            _transport_connections += 1
        else:
            _transport_connections -= 1
        return True


@router.websocket("/cases/{case_id}/telemetry/{upload_id}")
async def replay(websocket: WebSocket, case_id: int, upload_id: int):
    origin = websocket.headers.get("origin")
    own_origin = ("https" if websocket.url.scheme == "wss" else "http")+"://"+websocket.headers.get("host", "")
    if origin and origin not in {*CORS_ORIGINS, own_origin}:
        await websocket.close(code=1008); return
    if websocket.query_params:
        await websocket.close(code=1008); return  # Credentials never travel in logged URLs.
    if not _transport_slot(True):
        await websocket.close(code=1013); return
    owner, claimed = None, False
    try:
        await websocket.accept()
        raw = await asyncio.wait_for(websocket.receive_text(), timeout=START_TIMEOUT_SECONDS)
        if len(raw) > 4096: raise ValueError("START_FRAME_TOO_LARGE")
        command = ReplayStart.model_validate_json(raw)
        bearer = command.bearer_token
        header = websocket.headers.get("authorization", "")
        if not bearer and header.startswith("Bearer "): bearer = header[7:]
        cookie = websocket.cookies.get(browser_sessions.COOKIE_NAME) if origin else None
        # Resolve identity and claim a quota before any source decryption/decoding.
        def identity():
            with SessionLocal() as db:
                user = _user(db, bearer, cookie)
                record = _upload(upload_id, db, user)
                if record.case_id != case_id: raise HTTPException(404, detail="SOURCE_NOT_IN_CASE")
                return user.id
        owner = await run_in_threadpool(identity)
        _slot(owner, True)
        claimed = True
        started, sequence, source_hash = time.monotonic(), 0, None
        while time.monotonic()-started < 60:
            user_id, frame = await run_in_threadpool(_authorized_frame, bearer, cookie, case_id, upload_id, command, source_hash)
            if user_id != owner: raise ValueError("AUTH_IDENTITY_CHANGED")
            source_hash = frame["source_sha256"]
            packet = {"schema_version": "medtwin.recorded-telemetry.v1", "sequence": sequence,
                      "case_id": case_id, "upload_id": upload_id, "clinical_deformation": False, **frame}
            packet = ReplayResponse.model_validate(packet).model_dump(exclude_none=True)
            await asyncio.wait_for(websocket.send_json(packet), timeout=5)
            if frame["kind"] == "recording_end":
                await websocket.close(code=1000); return
            raw = await asyncio.wait_for(websocket.receive_text(), timeout=ACK_TIMEOUT_SECONDS)
            if len(raw) > 1024: raise ValueError("ACK_TOO_LARGE")
            ack = ReplayAck.model_validate_json(raw)
            if ack.ack != sequence: raise ValueError("ACK_SEQUENCE_INVALID")
            command = command.model_copy(update={"start_s": frame["next_start_s"]})
            sequence += 1
        await websocket.close(code=1000, reason="Replay session budget reached")
    except WebSocketDisconnect:
        pass
    except (HTTPException, ValueError, ValidationError, asyncio.TimeoutError):
        await websocket.close(code=1008, reason="Replay refused or acknowledgement expired")
    except Exception as exc:
        logger.error("Recorded replay failed: %s", type(exc).__name__)
        await websocket.close(code=1011, reason="Recorded replay unavailable")
    finally:
        if owner is not None and claimed: _slot(owner, False)
        _transport_slot(False)
