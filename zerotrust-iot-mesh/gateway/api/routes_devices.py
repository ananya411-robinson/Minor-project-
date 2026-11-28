from fastapi import APIRouter, HTTPException, BackgroundTasks
from pydantic import BaseModel
from gateway.core import db_models, quarantine_manager
from gateway.api.websocket import manager
import paho.mqtt.publish as publish
from gateway.core.mqtt_auth import gateway_auth
import asyncio
import json
import time
import hmac
import hashlib

router = APIRouter()

class DeviceStatusUpdate(BaseModel):
    status: str # 'trusted' or 'quarantined'

class DeviceCommand(BaseModel):
    command: str # e.g. 'ON', 'OFF', 'MISBEHAVE_ON', 'MISBEHAVE_OFF'

class AttackSimulation(BaseModel):
    attack_type: str # 'replay', 'tampering', 'flooding'

@router.get("")
def get_devices():
    return db_models.get_devices()

@router.get("/{device_id}")
def get_device(device_id: str):
    device = db_models.get_device(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
    return device

@router.post("/{device_id}/quarantine")
async def toggle_quarantine(device_id: str, payload: DeviceStatusUpdate):
    device = db_models.get_device(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    new_status = payload.status
    if new_status not in ["trusted", "quarantined"]:
        raise HTTPException(status_code=400, detail="Invalid status. Must be 'trusted' or 'quarantined'")

    # Set score to 0 on quarantine, 100 on unquarantine
    score = 0 if new_status == "quarantined" else 100
    db_models.update_device_trust(device_id, score, new_status)
    
    db_models.log_event(
        device_id=device_id,
        event_type="quarantine" if new_status == "quarantined" else "unquarantine",
        message=f"Device manually {new_status} by operator",
        details=f"Operator manually forced state to {new_status}"
    )

    # Re-apply firewall rules
    quarantine_manager.apply_quarantine_rules()

    # Stream websocket updates
    await manager.broadcast({"type": "devices_update"})
    await manager.broadcast({
        "type": "event", 
        "data": {
            "device_id": device_id, 
            "event_type": "quarantine" if new_status == "quarantined" else "unquarantine",
            "message": f"Device manually {new_status} by operator",
            "timestamp": int(time.time())
        }
    })

    return {"status": "success", "device_id": device_id, "status": new_status, "trust_score": score}

@router.post("/{device_id}/reset")
async def reset_device(device_id: str):
    device = db_models.get_device(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    # Reset metrics & trust
    db_models.update_device_trust(device_id, 100, "trusted")
    
    # Reset last sequence and last timestamp to 0 to permit clean reconnection
    conn = db_models.get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE devices SET last_seq = 0, last_timestamp = 0 WHERE device_id = ?", (device_id,))
    conn.commit()
    conn.close()

    db_models.log_event(
        device_id=device_id,
        event_type="unquarantine",
        message="Device trust score reset to 100. Restored to service",
        details="Operator manually reset device metrics"
    )

    quarantine_manager.apply_quarantine_rules()

    await manager.broadcast({"type": "devices_update"})
    return {"status": "success", "device_id": device_id, "message": "Device reset successfully"}

@router.post("/{device_id}/command")
async def send_command(device_id: str, payload: DeviceCommand):
    device = db_models.get_device(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    command = payload.command
    topic = f"devices/{device_id}/commands"
    
    try:
        # Publish MQTT command
        publish.single(
            topic, 
            payload=command, 
            hostname="127.0.0.1", 
            port=1883,
            client_id="gateway_api",
            auth=gateway_auth()
        )
        
        db_models.log_event(
            device_id=device_id,
            event_type="command",
            message=f"Sent command to device: {command}",
            details=f"MQTT Topic: {topic}"
        )
        
        await manager.broadcast({"type": "devices_update"})
        return {"status": "success", "topic": topic, "command": command}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to publish MQTT command: {str(e)}")

@router.post("/{device_id}/simulate-attack")
async def simulate_attack(device_id: str, payload: AttackSimulation):
    device = db_models.get_device(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")

    topic = f"devices/{device_id}/telemetry"

    if payload.attack_type == "replay":
        # Fetch last event of type 'telemetry' for this device
        conn = db_models.get_db()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT details FROM events 
            WHERE device_id = ? AND event_type = 'telemetry' 
            ORDER BY timestamp DESC LIMIT 1
        """, (device_id,))
        row = cursor.fetchone()
        conn.close()

        if not row:
            raise HTTPException(
                status_code=400, 
                detail="No telemetry history available to replay. Please start device simulator first."
            )

        replayed_payload = row["details"]
        try:
            publish.single(topic, payload=replayed_payload, hostname="127.0.0.1", port=1883, auth=gateway_auth())
            return {"status": "success", "message": "Replay attack simulated", "payload": replayed_payload}
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to publish replayed message: {str(e)}")

    elif payload.attack_type == "tampering":
        # Send telemetry message with corrupt HMAC
        corrupt_payload = json.dumps({
            "data": 99.9,
            "timestamp": int(time.time()),
            "seq": device["last_seq"] + 1,
            "hmac": "fa4b6f8490a6e0c65de45e321e14930129037fe1bc38a9da01bd346fa01c3852" # incorrect hash for 99.9
        })
        try:
            publish.single(topic, payload=corrupt_payload, hostname="127.0.0.1", port=1883, auth=gateway_auth())
            return {"status": "success", "message": "Tampering/Spoofing attack simulated", "payload": corrupt_payload}
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to publish tampered message: {str(e)}")

    elif payload.attack_type == "flooding":
        # Send 10 messages in rapid succession (under 0.5s) to trigger rate penalties
        async def flood():
            for i in range(10):
                ts = int(time.time())
                seq = device["last_seq"] + 1 + i
                data_val = 25.0
                data_str = "25.00"
                sign_str = f"data:{data_str}|timestamp:{ts}|seq:{seq}"
                
                calculated_hmac = hmac.new(
                    device["shared_key"].encode("utf-8"),
                    sign_str.encode("utf-8"),
                    hashlib.sha256
                ).hexdigest()

                flood_payload = json.dumps({
                    "data": data_val,
                    "timestamp": ts,
                    "seq": seq,
                    "hmac": calculated_hmac
                })
                try:
                    publish.single(topic, payload=flood_payload, hostname="127.0.0.1", port=1883, auth=gateway_auth())
                except Exception as e:
                    print(f"Flooding publish error: {e}")
                await asyncio.sleep(0.02)

        asyncio.create_task(flood())
        return {"status": "success", "message": "Flooding attack initiated in background"}

    else:
        raise HTTPException(status_code=400, detail="Invalid attack_type")
