# Zero-Trust IoT Mesh — Operator Dashboard

A real-time React + Vite dashboard for monitoring continuous device authentication, trust score degradation, dynamic broker quarantine, and Wi-Fi provisioning across the IoT mesh network.

---

## Features

- **Live Device Cards**: Displays device identity, hardware role, connection state (Online, Degraded, Suspicious, Quarantined, Offline), and an interactive SVG trust score meter.
- **Dynamic Network Topology**: Renders the 2D star topology between edge devices, the local Wi-Fi router, and the gateway broker. Blocked and quarantined links are flagged in real time.
- **Trust Score History Chart**: Continuous multi-line SVG chart sampling device trust scores on a 5-second interval, visualizing policy transitions across `TRUSTED` (>= 50), `SUSPICIOUS` (20–49), and `QUARANTINED` (< 20) boundaries.
- **Security Event Log**: Filterable real-time stream of security events (`INVALID_HMAC`, `REPLAY_SEQUENCE`, `STALE_TIMESTAMP`, `rate_anomaly`, `QUARANTINED`, `RELEASED`, `session_restart`) with expandable raw payload payloads.
- **Wi-Fi Provisioning Wizard**: Step-by-step modal guiding operators through connecting factory-fresh ESP32 boards over temporary SoftAP (`ZT-<device_id>`) with automated enrollment validation before handing over network credentials.
- **One-Click Policy Controls**: Manual quarantine trigger with safety arming and instant probation release.

---

## Architecture & Communication

The dashboard communicates directly with the Python gateway running on port `8000`:

- **REST API (`/api`)**:
  - `GET /api/devices`: List all registered devices, scores, and last-seen timestamps.
  - `GET /api/devices/{id}`: Detailed view including recent security events.
  - `POST /api/devices/{id}/quarantine`: Revoke broker access and quarantine node.
  - `POST /api/devices/{id}/release`: Restore broker publish rights on probation.
  - `GET /api/events`: Paginated event stream.
  - `GET /api/provision/network`: Detect gateway host IP and current network.
  - `GET /api/provision/probe`: Check for a board in setup mode at `192.168.4.1`.
  - `POST /api/provision/send`: Push encrypted network credentials to board.
- **WebSocket (`/api/ws`)**: Receives instant push notifications on state transitions and score adjustments, triggering immediate local re-validation.
- **LAN Host Auto-Detection**: The API client automatically resolves the gateway host against `window.location.hostname`, allowing smooth testing across physical laptops, tablets, and phones on the same workbench Wi-Fi.

---

## Project Structure

```
dashboard/
├── src/
│   ├── api/
│   │   └── client.js             # Gateway REST and WebSocket client
│   ├── components/
│   │   ├── ConnectDeviceModal.jsx # Multi-step SoftAP onboarding wizard
│   │   ├── DeviceCard.jsx         # Device status card with SVG trust ring
│   │   ├── EventLog.jsx           # Real-time filterable security event audit
│   │   ├── SetupDevicePanel.jsx   # Top onboarding quick-action banner
│   │   ├── TopologyGraph.jsx      # SVG network topology diagram
│   │   └── TrustScoreChart.jsx    # SVG multi-series trust history chart
│   ├── hooks/
│   │   └── useGateway.js          # Unified polling, WebSocket, and history hook
│   ├── lib/
│   │   ├── devices.js             # Device state calculators and formatters
│   │   └── events.js              # Event classification and tone mapping
│   ├── App.jsx                    # Main dashboard layout and KPI aggregate
│   ├── index.css                  # Dark-mode dashboard styling
│   └── main.jsx                   # React 19 entry point
├── package.json
└── vite.config.js
```

---

## Quickstart

### Prerequisites
- Node.js 18+ (tested on Node 20/22)
- npm

### Development
```bash
# Install dependencies
npm install

# Start Vite dev server on http://localhost:5173
npm run dev
```

### Production Build & Linting
```bash
# Fast linting with oxlint
npm run lint

# Production bundle build
npm run build
```
