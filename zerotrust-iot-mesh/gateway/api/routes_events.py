"""Read-only event log API."""

from fastapi import APIRouter, Query

from gateway.api.routes_devices import EventResponse
from gateway.core import db_models

router = APIRouter()


@router.get("", response_model=list[EventResponse])
def get_events(
    limit: int = Query(default=50, ge=1, le=500),
    device_id: str | None = None,
):
    return db_models.get_events(limit=limit, device_id=device_id)
