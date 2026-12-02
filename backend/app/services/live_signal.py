"""Bounded single-process device transport; no diagnostic or biomechanical inference."""
from __future__ import annotations
from collections import deque
from dataclasses import dataclass, field
import hashlib
import math
import os
import secrets
import threading
import time
from typing import Literal, Annotated
from pydantic import BaseModel, ConfigDict, Field, model_validator

lock = threading.Lock()
sessions: dict[str, "Session"] = {}
MAX_SESSIONS, SESSION_SECONDS = 8, 300


def enabled(): return os.getenv("MEDTWIN_LIVE_SIGNAL_SINGLE_PROCESS", "").lower() in {"1", "true"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Channel(Strict):
    label: Annotated[str, Field(pattern=r"^[A-Za-z0-9_. -]{1,16}$")]
    unit: Literal["mV", "uV", "V", "bpm"]


class Start(Strict):
    channels: list[Channel] = Field(min_length=1, max_length=4)
    sample_rate_hz: int = Field(ge=1, le=1024)
    source_kind: Literal["DECLARED_DEVICE_STREAM", "SYNTHETIC_SOFTWARE_TEST"]


class Packet(Strict):
    sequence: int = Field(ge=0, le=9007199254740991)
    device_time_s: float = Field(gt=0, le=253402300799)
    samples: list[list[float]] = Field(min_length=1, max_length=4)
    quality: Literal["PASSED_DEVICE_CHECK", "UNKNOWN", "FAILED_DEVICE_CHECK"] = "UNKNOWN"

    @model_validator(mode="after")
    def matrix(self):
        widths = {len(channel) for channel in self.samples}
        if len(widths) != 1 or not 1 <= next(iter(widths)) <= 512 or any(abs(x) > 1e9 for channel in self.samples for x in channel):
            raise ValueError("BOUNDED_RECTANGULAR_FINITE_SAMPLES_REQUIRED")
        return self


@dataclass
class Session:
    identity: str
    case_id: int
    owner_id: int
    key_hash: str
    config: Start
    expires: float
    created: float
    producer_active: bool = False
    frames: deque = field(default_factory=lambda: deque(maxlen=8))
    received: float | None = None
    next_device_s: float | None = None
    next_accept_s: float = 0
    last_packet_sha256: str | None = None


def _reap(instant):
    for key in [key for key, value in sessions.items() if value.expires <= instant]: sessions.pop(key)


def create(case_id: int, owner_id: int, config: Start):
    instant = time.monotonic()
    with lock:
        _reap(instant)
        if len(sessions) >= MAX_SESSIONS or sum(s.owner_id == owner_id for s in sessions.values()) >= 2:
            raise ValueError("LIVE_SESSION_LIMIT")
        key, identity = secrets.token_urlsafe(32), secrets.token_urlsafe(18)
        sessions[identity] = Session(identity, case_id, owner_id, hashlib.sha256(key.encode()).hexdigest(), config, instant+SESSION_SECONDS, instant)
    return {"session_id": identity, "producer_key": key, "expires_in_seconds": SESSION_SECONDS, "hardware_verified": False,
            "source_kind": config.source_kind, "clinical_deformation": False}


def get(identity: str, case_id: int):
    with lock:
        _reap(time.monotonic())
        session = sessions.get(identity)
        if session is None or session.case_id != case_id: raise ValueError("LIVE_SESSION_UNAVAILABLE")
        return session


def claim(session: Session, key: str):
    with lock:
        if session.producer_active or not secrets.compare_digest(session.key_hash, hashlib.sha256(key.encode()).hexdigest()):
            raise ValueError("LIVE_PRODUCER_REFUSED")
        session.producer_active = True


def accept(session: Session, packet: Packet):
    instant = time.monotonic()
    with lock:
        if session.expires <= instant or sessions.get(session.identity) is not session: raise ValueError("LIVE_SESSION_EXPIRED")
        if len(packet.samples) != len(session.config.channels): raise ValueError("CHANNEL_CONTRACT_CHANGED")
        previous = session.frames[-1]["sequence"] if session.frames else -1
        packet_hash = hashlib.sha256(packet.model_dump_json().encode()).hexdigest()
        if packet.sequence == previous and session.last_packet_sha256 == packet_hash:
            return {"ack":packet.sequence,"duplicate_acknowledgement":True}
        if packet.sequence <= previous: raise ValueError("REPLAYED_OR_REORDERED_PACKET")
        if session.next_device_s is not None and packet.device_time_s < session.next_device_s-1e-6:
            raise ValueError("SOURCE_CLOCK_MOVED_BACKWARD")
        flags = []
        if packet.sequence != previous+1: flags.append("SEQUENCE_GAP")
        if session.next_device_s is not None and packet.device_time_s-session.next_device_s > 2/session.config.sample_rate_hz:
            flags.append("SOURCE_TIME_GAP")
        if abs(time.time()-packet.device_time_s) > 300: flags.append("SOURCE_CLOCK_OFFSET_REVIEW_REQUIRED")
        if packet.quality != "PASSED_DEVICE_CHECK": flags.append(packet.quality)
        count = len(packet.samples[0]); rate = session.config.sample_rate_hz
        duration = count/rate
        if not .1 <= duration <= 2: raise ValueError("DEVICE_WINDOW_OUT_OF_RANGE")
        if instant < session.next_accept_s-2: raise ValueError("DEVICE_PACKET_RATE_LIMIT")
        session.next_accept_s = max(session.next_accept_s,instant-2)+duration/2
        channels = []
        for index, (channel, values) in enumerate(zip(session.config.channels, packet.samples)):
            stride = max(1, math.ceil(count/256))
            groups = [values[i:i+stride] for i in range(0,count,stride)]
            channels.append({"index":index,"label":channel.label,"unit":channel.unit,"sampling_rate_hz":rate,
                             "min":[min(g) for g in groups],"max":[max(g) for g in groups],"points":len(groups),
                             "window_min":min(values),"window_max":max(values),"seconds_per_point":stride/rate})
        frame = {"schema_version":"medtwin.live-signal-window.v1", "sequence":packet.sequence, "source_kind":session.config.source_kind,
                 "device_time_s":packet.device_time_s,"duration_s":count/rate,"received_at_s":time.time(),
                 "quality_flags":flags,"channels":channels,"hardware_verified":False,"clinical_deformation":False}
        session.frames.append(frame); session.received = instant; session.next_device_s = packet.device_time_s+count/rate; session.last_packet_sha256=packet_hash
        return {"ack":packet.sequence,"quality_flags":flags}


def latest(session: Session, after: int):
    with lock:
        frame = session.frames[-1] if session.frames else None
        age = time.monotonic()-session.received if session.received is not None else None
        return {"session_id":session.identity,"status":"WAITING" if frame is None else "STALE" if age > 2 else "RECEIVING",
                "age_seconds":round(age,3) if age is not None else None, "producer_connected":session.producer_active,
                "new_frame":frame if frame and frame["sequence"] > after else None,
                "sequence_gap":max(0,frame["sequence"]-after-1) if frame and after >= 0 else 0,
                "hardware_verified":False,"clinical_deformation":False}
