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
    if device_id is None:
        return db_models.get_events(limit)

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
