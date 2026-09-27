import sys
from pathlib import Path

# Ensure the zerotrust-iot-mesh directory is on sys.path for test discovery
MESH_ROOT = Path(__file__).resolve().parent.parent
if str(MESH_ROOT) not in sys.path:
    sys.path.insert(0, str(MESH_ROOT))
