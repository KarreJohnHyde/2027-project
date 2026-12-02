"""Opt-in device producer sessions. Process-local state requires one API process."""
import asyncio
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, Query
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from app.database import get_db, SessionLocal
from app.models.entities import User
from app.services.auth import get_current_user, verify_case_access
from app.services import live_signal
from app.routers.telemetry import _user, _transport_slot
from app.config import CORS_ORIGINS
from app.services.audit_service import log_audit_event

router = APIRouter(tags=["Device signal transport"])
logger = logging.getLogger(__name__)


async def close(socket, code, reason=""):
    try: await socket.close(code=code,reason=reason)
    except (RuntimeError,WebSocketDisconnect): pass  # Peer may already have completed the closing handshake.


def require_transport():
    if not live_signal.enabled(): raise HTTPException(503, detail="SINGLE_PROCESS_DEVICE_TRANSPORT_NOT_CONFIGURED")


@router.get("/device-signals/capabilities")
def capabilities(user: User = Depends(get_current_user)):
    return {"transport_enabled":live_signal.enabled(),"scope":"SINGLE_PROCESS_NDJSON_DEVICE_BRIDGE", "hardware_verified":False,
            "maximum_sessions":8,"session_seconds":300,"maximum_channels":4,"maximum_samples_per_packet":512,"clinical_deformation":False}


@router.post("/cases/{case_id}/device-signals")
def start(case_id: int, config: live_signal.Start, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_transport(); verify_case_access(case_id,user,db,access="write")
    try: result = live_signal.create(case_id,user.id,config)
    except ValueError as exc: raise HTTPException(429, detail="LIVE_SESSION_LIMIT") from exc
    log_audit_event(db=db,action="DEVICE_SESSION_CREATED",resource_type="CASE",resource_id=str(case_id),user=user,
                    details={"case_id":case_id,"source_kind":config.source_kind})
    return result


@router.get("/cases/{case_id}/device-signals/{session_id}")
def read(case_id: int, session_id: str, after: int = Query(-1,ge=-1), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_transport(); verify_case_access(case_id,user,db,access="read")
    try: return live_signal.latest(live_signal.get(session_id,case_id),after)
    except ValueError as exc: raise HTTPException(404, detail="LIVE_SESSION_UNAVAILABLE") from exc


@router.delete("/cases/{case_id}/device-signals/{session_id}")
def stop(case_id: int, session_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    verify_case_access(case_id,user,db,access="write")
    with live_signal.lock:
        session = live_signal.sessions.get(session_id)
        if session is None or session.case_id != case_id: raise HTTPException(404,detail="LIVE_SESSION_UNAVAILABLE")
        live_signal.sessions.pop(session_id)
    return {"status":"CLOSED"}


@router.websocket("/cases/{case_id}/device-signals/{session_id}/producer")
async def produce(socket: WebSocket, case_id: int, session_id: str):
    origin = socket.headers.get("origin")
    own = ("https" if socket.url.scheme == "wss" else "http")+"://"+socket.headers.get("host", "")
    if not live_signal.enabled() or socket.query_params or (origin and origin not in {*CORS_ORIGINS,own}) or not _transport_slot(True):
        await close(socket,1008); return
    session, claimed = None, False
    try:
        await socket.accept()
        raw = await asyncio.wait_for(socket.receive_text(),5)
        if len(raw)>4096: raise ValueError("AUTH_FRAME_LIMIT")
        auth = json.loads(raw)
        if not isinstance(auth,dict) or set(auth) != {"bearer_token","producer_key"} or any(not isinstance(v,str) or len(v)>2048 for v in auth.values()):
            raise ValueError("PRODUCER_AUTH_INVALID")
        def authorized():
            with SessionLocal() as db:
                user = _user(db,auth["bearer_token"],None)
                verify_case_access(case_id,user,db,access="write")
                return user.id
        owner = await run_in_threadpool(authorized)
        session = live_signal.get(session_id,case_id)
        if session.owner_id != owner: raise ValueError("SESSION_OWNER_MISMATCH")
        live_signal.claim(session,auth["producer_key"]); claimed = True
        await socket.send_json({"status":"READY","hardware_verified":False})
        for _ in range(10000):
            raw = await asyncio.wait_for(socket.receive_text(),10)
            if len(raw)>96*1024: raise ValueError("DEVICE_PACKET_LIMIT")
            packet = live_signal.Packet.model_validate_json(raw)
            if await run_in_threadpool(authorized) != owner: raise ValueError("PRODUCER_IDENTITY_CHANGED")
            acknowledgement = live_signal.accept(session,packet)
            await asyncio.wait_for(socket.send_json(acknowledgement),5)
        await close(socket,1000)
    except WebSocketDisconnect: pass
    except (ValueError,HTTPException,asyncio.TimeoutError): await close(socket,1008,"Device stream refused or expired")
    except Exception as exc:
        logger.error("Device transport failed: %s",type(exc).__name__)
        await close(socket,1011,"Device transport unavailable")
    finally:
        if session is not None and claimed:
            with live_signal.lock: session.producer_active = False
        _transport_slot(False)
