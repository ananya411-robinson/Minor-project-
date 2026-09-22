"""Thin device API: serialize database records and delegate enforcement."""

import time
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from gateway.api.websocket import manager
from gateway.core import db_models, quarantine_manager

router = APIRouter()


class EventResponse(BaseModel):
    id: int
    device_id: str
    event_type: str
    message: str
    timestamp: int
    details: str | None = None


class DeviceResponse(BaseModel):
    id: str
    score: int
    status: str
    last_seen: int


class DeviceDetailResponse(DeviceResponse):
    recent_events: list[EventResponse]


class DeviceActionResponse(BaseModel):
    type: str
    device_id: str
    score: int
    status: str
    timestamp: int


class DeviceStatusUpdate(BaseModel):
    status: Literal["trusted", "quarantined"]


def _public_device(device: dict) -> dict:
    """Expose protocol names only; never leak shared_key/secret over the API."""
    return {
        "id": device["device_id"],
        "score": device["trust_score"],
        "status": device["status"],
        "last_seen": device["last_timestamp"],
    }


def _recent_events(device_id: str, limit: int = 20) -> list[dict]:
    conn = db_models.get_db()
    try:
        rows = conn.execute(
            """
            SELECT * FROM events
            WHERE device_id = ?
            ORDER BY timestamp DESC, id DESC
            LIMIT ?
            """,
            (device_id, limit),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def _get_or_404(device_id: str) -> dict:
    device = db_models.get_device(device_id)
    if not device:
        raise HTTPException(
            status_code=404,
            detail=f"Device '{device_id}' was not found",
        )
    return device


@router.get("", response_model=list[DeviceResponse])
def get_devices():
    return [_public_device(device) for device in db_models.get_devices()]


@router.get("/{device_id}", response_model=DeviceDetailResponse)
def get_device(device_id: str):
    device = _public_device(_get_or_404(device_id))
    device["recent_events"] = _recent_events(device_id)
    return device


async def _broadcast_state(device_id: str) -> DeviceActionResponse:
    device = _public_device(_get_or_404(device_id))
    message = DeviceActionResponse(
        type="device_update",
        device_id=device_id,
        score=device["score"],
        status=device["status"],
        timestamp=int(time.time()),
    )
    await manager.broadcast(message.model_dump())
    return message


@router.post("/{device_id}/quarantine", response_model=DeviceActionResponse)
async def quarantine(device_id: str, payload: DeviceStatusUpdate | None = None):
    _get_or_404(device_id)
    if payload and payload.status == "trusted":
        quarantine_manager.release_device(device_id)
    else:
        quarantine_manager.quarantine_device(device_id)
    return await _broadcast_state(device_id)


@router.post("/{device_id}/release", response_model=DeviceActionResponse)
async def release(device_id: str):
    _get_or_404(device_id)
    quarantine_manager.release_device(device_id)
    return await _broadcast_state(device_id)
