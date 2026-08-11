const HOST = '127.0.0.1:8000';

export const API_BASE_URL = `http://${HOST}/api`;
export const WS_BASE_URL = `ws://${HOST}/api/ws`;

export async function fetchDevices() {
  const response = await fetch(`${API_BASE_URL}/devices`);
  if (!response.ok) throw new Error('Failed to fetch devices');
  return response.json();
}

export async function fetchEvents(limit = 50) {
  const response = await fetch(`${API_BASE_URL}/events?limit=${limit}`);
  if (!response.ok) throw new Error('Failed to fetch events');
  return response.json();
}

export async function toggleQuarantine(deviceId, status) {
  const response = await fetch(`${API_BASE_URL}/devices/${deviceId}/quarantine`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status })
  });
  if (!response.ok) throw new Error('Failed to toggle quarantine');
  return response.json();
}

export async function resetDevice(deviceId) {
  const response = await fetch(`${API_BASE_URL}/devices/${deviceId}/reset`, {
    method: 'POST'
  });
  if (!response.ok) throw new Error('Failed to reset device');
  return response.json();
}

export async function sendDeviceCommand(deviceId, command) {
  const response = await fetch(`${API_BASE_URL}/devices/${deviceId}/command`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ command })
  });
  if (!response.ok) throw new Error('Failed to send device command');
  return response.json();
}
