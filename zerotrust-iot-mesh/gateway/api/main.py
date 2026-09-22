"""FastAPI application for the Phase 1 gateway backend."""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from gateway.api import routes_devices, routes_events, routes_provision
from gateway.api.websocket import manager

running_loop: asyncio.AbstractEventLoop | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global running_loop
    running_loop = asyncio.get_running_loop()
    try:
        yield
    finally:
        running_loop = None


app = FastAPI(
    title="Zero-Trust IoT Mesh Gateway API",
    version="1.0.0",
    lifespan=lifespan,
)


# Browser Origin headers include a concrete port. A regex permits localhost on
# any port without opening development CORS to arbitrary internet origins.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(routes_devices.router, prefix="/devices", tags=["devices"])
app.include_router(routes_events.router, prefix="/events", tags=["events"])

app.include_router(routes_provision.router, prefix="/provision", tags=["provisioning"])

# Existing dashboard path compatibility; hidden so OpenAPI advertises one
# canonical API rather than duplicate paths. Week 4 does not restore the old
# reset, command, or attack-simulation endpoints because they are out of scope.
app.include_router(routes_devices.router, prefix="/api/devices", include_in_schema=False)
app.include_router(routes_events.router, prefix="/api/events", include_in_schema=False)
app.include_router(routes_provision.router, prefix="/api/provision", include_in_schema=False)


@app.get("/")
def health_check():
    return {"status": "ok"}


async def _websocket_session(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(websocket)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await _websocket_session(websocket)


@app.websocket("/api/ws")
async def dashboard_websocket_endpoint(websocket: WebSocket):
    await _websocket_session(websocket)
