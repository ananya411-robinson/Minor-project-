import os
import subprocess

ACL_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "broker", "acl.conf")

# Static ACL body. Mosquitto's acl_file format only supports `topic`,
# `user <name>`, and `pattern` directives — there is no per-clientid
# directive, so per-device broker-level rules (e.g. dropping just one
# quarantined device's access) aren't possible without giving every
# device a real MQTT username/password, which is out of scope here (see
# mosquitto.conf: devices connect anonymously). Quarantine is instead
# enforced at the application layer in auth_verifier.verify_message(),
# which rejects any message from a device whose status is "quarantined"
# before it's processed — this file only provides the broker-level
# fallback of coarse cross-device topic isolation.
ACL_BODY = [
    "# Anonymous clients (all devices + the gateway) are identified only",
    "# by their self-reported MQTT client ID (%c). Each may read/write",
    "# only its own device namespace.",
    "pattern readwrite devices/%c/#",
    "",
    "# The gateway's own client id (\"gateway_admin\") isn't a device id,",
    "# so the pattern rule above doesn't grant it access to subscribe to",
    "# every device's telemetry. Anonymous rules are shared by every",
    "# anonymous client (there's no per-identity distinction without real",
    "# MQTT credentials), so this read grant is broad: any anonymous",
    "# client can subscribe to any device's telemetry. Write access stays",
    "# restricted to each device's own namespace via the pattern rule",
    "# above, so this only widens *read*/eavesdrop exposure, not spoofing",
    "# risk — an accepted trade-off for this project's scope.",
    "topic read devices/+/telemetry",
]


def apply_quarantine_rules():
    """
    Rewrites acl.conf with the static ACL_BODY and signals the Mosquitto
    broker to reload it. Content doesn't vary per device (see ACL_BODY's
    comment for why) — this function's job is just to keep acl.conf in
    sync and poke the broker to pick up changes.
    """
    acl_content = list(ACL_BODY)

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
