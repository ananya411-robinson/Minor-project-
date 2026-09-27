const HOST =
  typeof window !== 'undefined' && window.location.hostname
    ? `${window.location.hostname}:8000`
    : '127.0.0.1:8000';

export const API_BASE_URL = `http://${HOST}/api`;
export const WS_BASE_URL = `ws://${HOST}/api/ws`;

// FastAPI reports validation failures as {detail: [{msg}, ...]} and everything
// else as {detail: "text"}. Turn either into one readable message.
async function parse(response, fallback) {
  if (response.ok) return response.json();
  let message = fallback;
  try {
    const { detail } = await response.json();
    if (typeof detail === 'string') message = detail;
    else if (Array.isArray(detail)) {
      message = detail.map((d) => String(d.msg).replace(/^Value error, /, '')).join('. ');
    }
  } catch {
    /* body was not JSON; keep the fallback */
  }
  throw new Error(message);
}

// The gateway API (gateway/api/routes_devices.py:_public_device) returns
// {id, score, status, last_seen}. Components use these names directly.
export async function fetchDevices() {
  return parse(await fetch(`${API_BASE_URL}/devices`), 'Could not load devices');
}

export async function fetchEvents(limit = 50) {
  return parse(await fetch(`${API_BASE_URL}/events?limit=${limit}`), 'Could not load events');
}

// `status` is 'quarantined' or 'trusted' (release).
export async function setQuarantine(deviceId, status) {
  return parse(
    await fetch(`${API_BASE_URL}/devices/${encodeURIComponent(deviceId)}/quarantine`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status }),
    }),
    'Could not change the device status',
  );
}

// --- Onboarding (gateway/api/routes_provision.py) ---------------------------

// Which network is this computer on, and where is the broker on it?
export async function fetchNetwork() {
  return parse(await fetch(`${API_BASE_URL}/provision/network`), 'Could not read network info');
}

// Is a board in setup mode reachable right now? Never rejects on "not found".
export async function probeSetupDevice() {
  return parse(await fetch(`${API_BASE_URL}/provision/probe`), 'Probe failed');
}

// Authorize the device: hand it a network and the broker address.
export async function sendProvisioning({ ssid, password, broker }) {
  return parse(
    await fetch(`${API_BASE_URL}/provision/send`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ssid, password, broker }),
    }),
    'Could not send the network to the device',
  );
}
