import asyncio
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from gateway.api import routes_devices, routes_events, routes_ml
from gateway.api.websocket import manager

app = FastAPI(title="Zero-Trust IoT Mesh Gateway API", version="1.0.0")
running_loop = None

@app.on_event("startup")
async def startup_event():
    global running_loop
    running_loop = asyncio.get_running_loop()

# Enable CORS for frontend dashboard running on another local port (e.g. 5173)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # In development, allow all origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routes
app.include_router(routes_devices.router, prefix="/api/devices", tags=["devices"])
app.include_router(routes_events.router, prefix="/api/events", tags=["events"])
app.include_router(routes_ml.router, prefix="/api/ml", tags=["ml"])

@app.websocket("/api/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            # Keep connection open and read ping/pong messages if sent
            data = await websocket.receive_text()
            # Respond to a simple ping command
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        print(f"WebSocket connection error: {e}")
        manager.disconnect(websocket)
