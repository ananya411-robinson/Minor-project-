# Zero-Trust IoT Mesh: Phase 2 Additions Roadmap

This document serves as a placeholder and design roadmap for the Phase 2 integrations. These features are kept in reserve or stubbed in Phase 1 to ensure compatibility.

## Upcoming Phase 2 Features

1. **Machine Learning Anomaly Detection (`gateway/ml/`)**
   - **Feature Extractor (`feature_extractor.py`)**: Computes statistical features (mean, variance, messaging frequency, lag) from historical sliding windows of device telemetry.
   - **Isolation Forest Model (`anomaly_model.py`)**: Unsupervised anomaly detection model trained online or offline to output anomaly scores.
   - **Training Pipeline (`train.py`)**: Script to fit/update the model and save artifacts to `models/` directory.
   - **API Router (`routes_ml.py`)**: Exposes ML prediction scores, model status, and training controls to the dashboard.

2. **Network Segmentation (`gateway/segmentation/`)**
   - **NFTables Manager (`iptables_manager.py`)**: Modifies network namespace filtering rules on the gateway host to block rogue TCP/UDP packets.
   - **VLAN Manager (`vlan_manager.py`)**: Interacts with managed switches using SNMP or SSH to assign rogue devices to an isolated quarantine VLAN.

3. **Mesh gossip protocol (`gateway/mesh/`)**
   - **Peer Gossip (`peer_gossip.py`)**: Emulates device-to-device trust propagation, where devices query neighbors to confirm trust status.

4. **Attack Simulation Suite (`attack-sim/`)**
   - Automated scripts simulating replay attacks, message flooding, and rogue device spoofing to test ML models and segmentation rules.

5. **Advanced Dashboard Visuals (`dashboard/src/components/TopologyGraph.jsx`)**
   - Visualizing mesh links, routing paths, and gossiped trust scores dynamically.

---

## Phase 1 Compatibility Stubs

The following files exist in Phase 1 to prevent import issues or layout crashes, but are stubbed out or left empty:
- `gateway/ml/` (empty directory or `__init__.py` only)
- `gateway/segmentation/` (empty directory or `__init__.py` only)
- `gateway/mesh/` (empty directory or `__init__.py` only)
- `gateway/api/routes_ml.py` (empty FastAPI router)
- `dashboard/src/components/TopologyGraph.jsx` (displays a static 2D star topology mapping client-broker connections)
