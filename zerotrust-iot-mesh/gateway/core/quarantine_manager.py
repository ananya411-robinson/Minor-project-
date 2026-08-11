import os
import subprocess
from gateway.core import db_models

ACL_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "broker", "acl.conf")

def apply_quarantine_rules():
    """
    Reads the device list from the database, builds a new acl.conf,
    and signals the Mosquitto broker to reload rules.
    """
    devices = db_models.get_devices()
    
    acl_content = []
    
    # 1. Add admin client rule
    acl_content.append("# Gateway Admin Client (has full access)")
    acl_content.append("clientid gateway_admin")
    acl_content.append("topic readwrite #")
    acl_content.append("")

    # 2. Add rules for each device depending on status
    for device in devices:
        device_id = device["device_id"]
        status = device["status"]
        
        acl_content.append(f"# rules for {device_id} (Status: {status})")
        acl_content.append(f"clientid {device_id}")
        
        if status == "quarantined":
            # Quarantined devices are blocked from their normal telemetry and command channels
            # They are only allowed to read/write from a useless quarantine topic (effectively isolated)
            acl_content.append(f"topic read devices/quarantine/{device_id}")
        else:
            # Trusted devices have standard readwrite access to their topic namespaces
            acl_content.append(f"topic readwrite devices/{device_id}/#")
        acl_content.append("")
        
    # Write to acl.conf
    try:
        with open(ACL_PATH, "w") as f:
            f.write("\n".join(acl_content))
        print(f"Successfully wrote new ACL file: {ACL_PATH}")
    except Exception as e:
        print(f"Error writing to ACL file: {e}")
        return False

    # Reload Mosquitto config via SIGHUP
    try:
        # killall -HUP mosquitto reloads configuration in Mosquitto
        subprocess.run(["killall", "-HUP", "mosquitto"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        print("Sent SIGHUP to Mosquitto broker to reload ACL configuration.")
        return True
    except Exception as e:
        print(f"Could not signal Mosquitto broker: {e}")
        return False
