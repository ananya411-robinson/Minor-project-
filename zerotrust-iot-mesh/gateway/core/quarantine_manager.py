"""
Quarantine enforcement for the zero-trust IoT mesh gateway.

Enforcement is deliberately two-layered, because either layer alone has a hole:

  1. Broker layer (this file). Rewrites gateway/broker/acl.conf to revoke the
     quarantined device's `topic write` permission, then SIGHUPs Mosquitto to
     reload it. After this the broker silently drops the device's PUBLISH — the
     message never reaches the gateway at all. Verified against Mosquitto 2.1.2:
     the ACL is re-checked on *every* publish, so this takes effect on the very
     next message even over a TCP session the broker already accepted. The
     device is not disconnected and gets no error back (an ACL denial at QoS 0
     is silent by design), which is why the gateway-side log is where you
     observe it.

  2. Application layer (auth_verifier.verify_message). Rejects every message
     from a device whose SQLite status is 'quarantined', before any processing.
     This is the backstop: it still holds if the ACL write fails, if the broker
     is restarted from a stale config, or if a future broker version does not
     honour SIGHUP. Defence in depth — the gateway never relies on the broker
     alone to know a device is untrusted.

quarantine_device() and release_device() below apply both, in that order.

ACL edit strategy: COMMENT OUT, not delete.
    Commenting is reversible with no reconstruction. release_device() finds the
    marker and strips it, restoring the exact original line — including any
    hand-added rules on it. Deleting the line would force release_device() to
    rebuild it from a template, which silently discards anything the template
    doesn't know about and makes an accidental release-of-a-never-quarantined
    device indistinguishable from a correct one. The `#QUARANTINED# ` marker
    also leaves the ACL file self-documenting: reading it shows which devices
    are cut off and why the line is inert.
"""

import os
import subprocess
import tempfile

from gateway.core import db_models

BROKER_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "broker")
ACL_PATH = os.path.join(BROKER_DIR, "acl.conf")

# Prefix stamped onto a revoked ACL line. Chosen to start with '#' so Mosquitto
# treats the line as a comment, and to be distinctive enough that release can
# match it exactly without touching ordinary '#' comments.
MARKER = "#QUARANTINED# "

# The gateway's own MQTT username (see mosquitto.conf / password_file). It is
# not a device, so it is never quarantined.
GATEWAY_USER = "gateway_admin"

ACL_HEADER = """# ============================================================
# Mosquitto ACL — Zero-Trust IoT Mesh
#
# GENERATED FILE — do not hand-edit. Rewritten by
# gateway/core/quarantine_manager.py; hand edits are lost on the next
# apply_quarantine_rules() call (which runs at every gateway startup).
#
# Permissions are keyed on MQTT username. Each device authenticates with a
# username equal to its client id and its device_id in the SQLite `devices`
# table, so one name identifies it across broker, ACL, and database.
#
# A line prefixed with "%s" is a revoked permission: the device's
# trust score fell below the quarantine threshold. Mosquitto reads it as a
# comment, so the permission is gone. release_device() strips the prefix to
# restore it.
# ============================================================
""" % MARKER.strip()


def _device_block(device_id, quarantined):
    """
    Build one device's ACL stanza. The `topic write` line is the single line
    quarantine revokes — read access to its own command topic is left intact so
    the gateway can still address a quarantined device (e.g. to tell it to
    reboot or re-provision). Cutting a device off from instructions would make
    it unrecoverable without physical access.
    """
    write_line = "topic write devices/%s/telemetry" % device_id
    if quarantined:
        write_line = MARKER + write_line
    return [
        "# --- %s ---" % device_id,
        "user %s" % device_id,
        write_line,
        "topic read devices/%s/commands" % device_id,
        "",
    ]


def _atomic_write(path, text):
    """
    Write `text` to `path` without ever leaving a partially-written file behind.

    A truncated acl.conf breaks the whole broker (Mosquitto refuses to start on
    a malformed ACL, and a half-written one can silently grant or revoke the
    wrong permissions), so the new content goes to a temp file in the SAME
    directory — same filesystem, which os.replace requires to be atomic — is
    flushed and fsync'd to disk, and only then renamed over the target. A crash
    at any point leaves either the complete old file or the complete new one.
    """
    directory = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".acl.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _reload_broker():
    """
    Signal Mosquitto to re-read its config (and therefore acl_file).

    SIGHUP is the documented reload mechanism. It does not drop live client
    sessions, but Mosquitto re-reads the ACL and re-checks it on every publish,
    so a revoked device stops getting through immediately without needing to
    reconnect — confirmed against Mosquitto 2.1.2 during Week 3 testing.

    If a future broker version does not honour SIGHUP, restart instead:
        killall mosquitto && mosquitto -c gateway/broker/mosquitto.conf
    A restart also drops every live session, at the cost of a brief outage for
    the healthy devices.
    """
    result = subprocess.run(
        ["killall", "-HUP", "mosquitto"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if result.returncode != 0:
        print("  ! Could not SIGHUP mosquitto (is the broker running?): %s"
              % result.stderr.decode().strip())
        return False
    print("  - Sent SIGHUP to mosquitto; ACL reloaded.")
    return True


def apply_quarantine_rules(acl_path=ACL_PATH):
    """
    Regenerate acl.conf in full from the current SQLite device table.

    This is the bootstrap/resync path: it runs at gateway startup (gateway/run.py)
    and after any out-of-band status change (the API's manual quarantine routes),
    so the ACL file always reflects the database even if it was deleted, edited
    by hand, or left stale by a crash mid-edit.
    """
    devices = db_models.get_devices()

    lines = [ACL_HEADER]
    for device in devices:
        lines.extend(_device_block(device["device_id"], device["status"] == "quarantined"))

    lines.extend([
        "# --- gateway ---",
        "# The gateway listener subscribes to every device's telemetry and",
        "# publishes commands back. It is the only identity with cross-device",
        "# access, and it authenticates with its own password like any device.",
        "user %s" % GATEWAY_USER,
        "topic read devices/+/telemetry",
        "topic write devices/+/commands",
        "",
    ])

    _atomic_write(acl_path, "\n".join(lines))
    print("ACL regenerated from database: %s (%d devices)" % (acl_path, len(devices)))
    _reload_broker()
    return True


def _rewrite_acl_line(acl_path, device_id, revoke):
    """
    Read acl.conf, comment out (revoke=True) or uncomment (revoke=False) the
    named device's `topic write` line, and write the file back atomically.

    Returns True if a line actually changed. Returns False if the device has no
    stanza in the ACL at all, so the caller can fall back to a full regenerate
    rather than silently doing nothing.
    """
    target = "topic write devices/%s/telemetry" % device_id
    with open(acl_path) as f:
        lines = f.read().split("\n")

    found = False
    changed = False
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped == target:
            found = True
            if revoke:
                lines[i] = MARKER + target
                changed = True
        elif stripped == MARKER + target:
            found = True
            if not revoke:
                lines[i] = target
                changed = True

    if not found:
        return False
    if changed:
        _atomic_write(acl_path, "\n".join(lines))
    return True


def quarantine_device(device_id, acl_path=ACL_PATH):
    """
    Revoke a device's broker publish rights and mark it quarantined.

    Broker layer first, then database — if the ACL write fails we raise before
    recording a quarantine the broker never actually enforced, rather than
    leaving the two out of sync in the dangerous direction.
    """
    print("QUARANTINE %s" % device_id)

    if not _rewrite_acl_line(acl_path, device_id, revoke=True):
        # No stanza for this device (new device, or ACL never generated).
        # Regenerate the whole file from the DB instead — but the DB status has
        # to say 'quarantined' first for the regenerate to revoke anything.
        db_models.update_device_trust(device_id, 0, "quarantined")
        apply_quarantine_rules(acl_path)
    else:
        print("  - Revoked: topic write devices/%s/telemetry" % device_id)
        _reload_broker()
        db_models.update_device_trust(device_id, 0, "quarantined")

    print("  - Database status set to 'quarantined' (blocks messages immediately,")
    print("    even over a connection the broker has already accepted).")

    db_models.log_event(
        device_id=device_id,
        event_type="QUARANTINED",
        message="Device quarantined: broker publish access revoked",
        details="ACL write permission commented out in %s; SIGHUP sent to mosquitto" % acl_path,
    )
    return True


def release_device(device_id, acl_path=ACL_PATH):
    """
    Restore a device's broker publish rights and put it back into service on
    probation.

    The score is reset to 50, not 100: 50 is exactly the TRUSTED threshold, so
    the device is served again but sits on the boundary. A single further
    INVALID_HMAC (-30) drops it straight back to SUSPICIOUS, and two put it back
    in quarantine. A device that has already misbehaved once has to re-earn the
    other 50 points five at a time through clean heartbeats — it does not get a
    free pass back to full trust.
    """
    print("RELEASE %s" % device_id)

    if not _rewrite_acl_line(acl_path, device_id, revoke=False):
        db_models.update_device_trust(device_id, 50, "trusted")
        apply_quarantine_rules(acl_path)
    else:
        print("  - Restored: topic write devices/%s/telemetry" % device_id)
        _reload_broker()
        db_models.update_device_trust(device_id, 50, "trusted")

    print("  - Database status set to 'trusted', trust score reset to 50 (probation).")

    db_models.log_event(
        device_id=device_id,
        event_type="RELEASED",
        message="Device released from quarantine; trust score reset to 50 (probation)",
        details="ACL write permission restored in %s; SIGHUP sent to mosquitto" % acl_path,
    )
    return True


if __name__ == "__main__":
    # Manual enforcement test — no MQTT pipeline needed:
    #   python3 -m gateway.core.quarantine_manager quarantine device-a-temp
    #   python3 -m gateway.core.quarantine_manager release    device-a-temp
    #   python3 -m gateway.core.quarantine_manager regenerate
    #   python3 -m gateway.core.quarantine_manager selftest
    import sys

    db_models.init_db()
    action = sys.argv[1] if len(sys.argv) > 1 else "selftest"
    device = sys.argv[2] if len(sys.argv) > 2 else "device-a-temp"

    if action == "quarantine":
        quarantine_device(device)
    elif action == "release":
        release_device(device)
    elif action == "regenerate":
        apply_quarantine_rules()
    elif action == "selftest":
        # Exercises the ACL read-modify-write against a throwaway file, so it
        # never touches the real broker config or the real database.
        import shutil

        tmpdir = tempfile.mkdtemp()
        acl = os.path.join(tmpdir, "acl.conf")
        try:
            body = "\n".join([ACL_HEADER] + _device_block("device-a-temp", False)
                             + _device_block("device-b-motion", False))
            _atomic_write(acl, body)

            assert _rewrite_acl_line(acl, "device-a-temp", revoke=True) is True
            text = open(acl).read()
            assert MARKER + "topic write devices/device-a-temp/telemetry" in text
            assert "\ntopic write devices/device-b-motion/telemetry" in text, "sibling untouched"

            assert _rewrite_acl_line(acl, "device-a-temp", revoke=False) is True
            assert open(acl).read() == body, "release must restore the file byte-for-byte"

            assert _rewrite_acl_line(acl, "no-such-device", revoke=True) is False

            # Atomic write leaves no temp files behind on success...
            assert os.listdir(tmpdir) == ["acl.conf"]
            # ...nor on failure.
            try:
                _atomic_write(acl, None)  # TypeError inside the temp file write
            except TypeError:
                pass
            assert os.listdir(tmpdir) == ["acl.conf"], "temp file leaked on failure"
            assert open(acl).read() == body, "failed write must not corrupt the target"

            print("quarantine_manager selftest: all assertions passed.")
        finally:
            shutil.rmtree(tmpdir)
    else:
        print(__doc__)
        print("usage: python3 -m gateway.core.quarantine_manager "
              "{quarantine|release|regenerate|selftest} [device_id]")
