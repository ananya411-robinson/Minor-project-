"""
Rule-based trust scoring for the zero-trust IoT mesh gateway.

Deliberately has NO MQTT and NO database imports, so every function here can
be unit tested standalone (see the __main__ block and tests/test_trust_scorer.py).
The caller (gateway/core/mqtt_listener.py) owns all I/O: it reads the current
score from SQLite, calls into here, and writes the result back.

Scoring model
-------------
A device starts at 100 and walks a single scalar downward on evidence of
misbehaviour, upward on sustained good behaviour. One scalar (rather than a
per-attack state machine) is chosen because it degrades gracefully: a device
with one bad signature is not treated the same as a device with four, without
needing an explicit rule for "four bad signatures".
"""

# Penalty table. Reason strings are the codes returned by
# auth_verifier.verify_message(), plus 'rate_anomaly' produced locally by
# check_rate_anomaly() below.
#
# The numbers are ordered by how strongly each failure implies an *attacker*
# rather than a *malfunction*, because quarantining a merely-broken sensor is
# a cheap mistake and trusting a spoofed one is an expensive mistake:
#
#   INVALID_HMAC   -30  Strongest signal. The HMAC key never leaves the device
#                       and never touches the broker, so a wrong signature
#                       means either the key leaked or someone is forging
#                       messages. There is no benign cause. Heaviest penalty:
#                       4 of these (100 -> 0) quarantine outright, and 2 are
#                       enough to fall out of TRUSTED.
#   REPLAY_SEQUENCE -25  A correctly-signed message with a non-increasing
#                       sequence number. The signature was valid, so this is a
#                       captured-and-resent packet: an active attacker. Scored
#                       just below INVALID_HMAC only because a device that
#                       reboots and restarts its counter at 1 produces the same
#                       symptom, which is a real (if rare) benign cause.
#   STALE_TIMESTAMP -20  Message older than the 10s freshness window. Same
#                       attack shape as replay, but the far more common cause
#                       is mundane: a drifting RTC on a cheap ESP32, or a slow
#                       network hop. Lightest of the three crypto failures for
#                       that reason.
#   rate_anomaly    -10  Timing looks wrong (see check_rate_anomaly). This is
#                       circumstantial evidence only, never proof, so it is
#                       weighted at a third of a forged signature. It exists to
#                       accelerate a device that is *already* failing, not to
#                       convict one on its own: a healthy device would need ten
#                       consecutive anomalies to be quarantined.
#   MISSING_FIELDS  -15  Malformed payload. Signals broken or non-conforming
#                       firmware. Penalised more than a rate anomaly (the
#                       payload is objectively wrong, not just oddly timed) but
#                       less than a crypto failure (nothing was forged).
#   UNKNOWN_DEVICE  -30  Traffic from a device id not in the registry. Treated
#                       as severely as a forged signature: in a zero-trust
#                       mesh, an unenrolled identity has no legitimate reason
#                       to be publishing at all.
#
# Recovery is +5, deliberately asymmetric against the -20..-30 penalties. A
# quarantined device needs 20 consecutive clean heartbeats (~60s at the 3s
# publish interval) to climb back to TRUSTED, while a single forged signature
# costs 30. Trust should be slow to earn and fast to lose; a symmetric table
# would let an attacker forge one message in every seven and hold a passing
# score indefinitely.
PENALTIES = {
    "INVALID_HMAC": -30,
    "REPLAY_SEQUENCE": -25,
    "STALE_TIMESTAMP": -20,
    "UNKNOWN_DEVICE": -30,
    "MISSING_FIELDS": -15,
    "rate_anomaly": -10,
}

RECOVERY = 5

# Status thresholds.
#
#   >= 50  TRUSTED      Full service.
#   20-49  SUSPICIOUS   Still served, but flagged. This band exists so an
#                       operator (and the dashboard) sees a device degrading
#                       *before* it is cut off. 50 is the boundary because it
#                       is exactly two INVALID_HMACs below the starting score
#                       of 100: one forged message is an anomaly worth logging,
#                       two is a pattern worth surfacing.
#   < 20   QUARANTINED  Broker access revoked. 20 is placed one full
#                       INVALID_HMAC penalty (-30) below the SUSPICIOUS floor,
#                       so a device cannot cross from TRUSTED straight to
#                       QUARANTINED on a single failure. Crossing the line
#                       always takes at least two independent bad events,
#                       which keeps a one-off glitch from severing a device.
TRUSTED_THRESHOLD = 50
QUARANTINE_THRESHOLD = 20

# Rate-anomaly bounds, in seconds.
#
# Every device publishes on the SAME cadence: TELEMETRY_INTERVAL_SEC = 5 in
# firmware/common/include/device_config.h. The interval was standardised
# because no device in this design has a legitimate reason to run faster or
# slower than any other, and a single nominal value is what makes the
# thresholds below defensible — with a mix of 3s/4s/5s devices there is no
# single number that is loose enough for the slowest and tight enough for the
# fastest.
#
# The bounds must BRACKET the nominal cadence, not sit on one side of it:
#
#   < 3s   Flooding. Two seconds below the 5s nominal, so ordinary scheduler
#          jitter, a slow network hop, or a retried publish never reads as an
#          attack — a healthy device's interval has to be cut nearly in half
#          before this fires. A genuine flood (the actuator's MISBEHAVE_ON mode
#          publishes every 1s) is still caught immediately.
#   > 45s  Missed beats. Nine consecutive intervals lost. Long enough that a
#          brief WiFi dropout or a broker restart does not trigger it, short
#          enough that a device that has silently died (or been physically
#          removed and is being impersonated later) is noticed within a minute.
#
# These numbers are paired with TELEMETRY_INTERVAL_SEC. If the firmware cadence
# changes, re-derive both — see tests/test_trust_scorer.py, which asserts the
# nominal interval sits strictly inside these bounds.
NOMINAL_INTERVAL = 5
MIN_INTERVAL = 3
MAX_INTERVAL = 45

# device_id -> epoch seconds of the last heartbeat we scored. This is the state
# auth_verifier.py deliberately does not keep: it verifies each message in
# isolation, so it cannot see timing patterns across messages.
_last_seen = {}


def _reason_of(verify_result):
    """
    Normalise whatever auth_verifier handed us into a single reason string.

    verify_message() returns a (is_valid, reason) tuple, but callers variously
    pass the bare reason string, None for success, or a dict. Accept all of
    them rather than making every call site remember which.
    """
    if isinstance(verify_result, tuple):
        is_valid, reason = verify_result
        return None if is_valid else reason
    if isinstance(verify_result, dict):
        return verify_result.get("reason")
    if verify_result in (None, True, "ok", "OK"):
        return None
    return verify_result


def update_score(current_score, verify_result):
    """
    Return the device's new trust score after one verification result.

    Pure function: no database, no clock, no MQTT. `verify_result` is whatever
    auth_verifier.verify_message() returned (tuple, bare reason string, or
    None/'ok' for success). An unrecognised reason scores as a no-op rather
    than guessing a penalty.

    Clamped to 0..100 so the score stays a readable percentage and a device
    cannot bank credit in either direction: a long-quiet good device does not
    accumulate a buffer of trust to spend on later attacks, and a device that
    has failed twenty times is not stuck thousands of points below a threshold
    it could otherwise never climb back over.
    """
    reason = _reason_of(verify_result)
    delta = RECOVERY if reason is None else PENALTIES.get(reason, 0)
    return max(0, min(100, current_score + delta))


def get_status(score):
    """Map a trust score to a policy status. See the threshold notes above."""
    if score >= TRUSTED_THRESHOLD:
        return "TRUSTED"
    if score >= QUARANTINE_THRESHOLD:
        return "SUSPICIOUS"
    return "QUARANTINED"


def check_rate_anomaly(device_id, now_timestamp, last_seen_timestamp=None):
    """
    Return 'rate_anomaly' if this heartbeat's timing is out of bounds, else None.

    Records `now_timestamp` as the device's last-seen time either way, so the
    caller can simply call this once per message. Pass `last_seen_timestamp`
    explicitly to test without touching module state; omit it to use the
    internal per-device record.

    The first heartbeat from a device is never an anomaly — there is no
    interval to measure yet, and penalising a device for connecting would make
    every gateway restart look like an attack.
    """
    previous = last_seen_timestamp if last_seen_timestamp is not None else _last_seen.get(device_id)
    _last_seen[device_id] = now_timestamp

    if previous is None:
        return None

    interval = now_timestamp - previous
    if interval < MIN_INTERVAL or interval > MAX_INTERVAL:
        return "rate_anomaly"
    return None


if __name__ == "__main__":
    # Standalone check — no broker, no database:
    #   python3 -m gateway.core.trust_scorer
    print("update_score() / get_status(): TRUSTED -> SUSPICIOUS -> QUARANTINED -> recovery\n")

    score = 100
    print(f"{'event':<18} {'delta':>6} {'score':>6}  status")
    print("-" * 48)
    print(f"{'(start)':<18} {'':>6} {score:>6}  {get_status(score)}")

    sequence = [
        "INVALID_HMAC",     # 100 -> 70   TRUSTED
        "rate_anomaly",     #  70 -> 60   TRUSTED
        "STALE_TIMESTAMP",  #  60 -> 40   SUSPICIOUS
        "REPLAY_SEQUENCE",  #  40 -> 15   QUARANTINED
        None,               #  15 -> 20   SUSPICIOUS (recovery begins)
    ]
    for reason in sequence:
        before = score
        score = update_score(score, reason)
        label = reason or "ok"
        print(f"{label:<18} {score - before:>+6} {score:>6}  {get_status(score)}")

    # Slow climb back: 6 more clean beats to re-enter TRUSTED.
    beats = 0
    while get_status(score) != "TRUSTED":
        score = update_score(score, (True, None))
        beats += 1
    print(f"{'ok x%d' % beats:<18} {'':>6} {score:>6}  {get_status(score)}")

    assert update_score(100, None) == 100, "recovery must clamp at 100"
    assert update_score(5, "INVALID_HMAC") == 0, "penalty must clamp at 0"
    assert update_score(100, (False, "INVALID_HMAC")) == 70, "tuple form"
    assert update_score(100, "SOMETHING_NEW") == 100, "unknown reason is a no-op"
    assert get_status(50) == "TRUSTED" and get_status(49) == "SUSPICIOUS"
    assert get_status(20) == "SUSPICIOUS" and get_status(19) == "QUARANTINED"

    print("\ncheck_rate_anomaly():")
    for label, now, last in [
        ("first heartbeat", 1000, None),
        ("normal (3s... 10s)", 1010, 1000),
        ("flooding (2s)", 1002, 1000),
        ("missed beats (60s)", 1060, 1000),
    ]:
        result = check_rate_anomaly("test-device", now, last)
        print(f"  {label:<22} -> {result}")

    assert check_rate_anomaly("d", 1000, None) is None
    assert check_rate_anomaly("d", 1010, 1000) is None
    assert check_rate_anomaly("d", 1002, 1000) == "rate_anomaly"
    assert check_rate_anomaly("d", 1060, 1000) == "rate_anomaly"
    # Internal state: second call for the same device measures against the first.
    _last_seen.clear()
    assert check_rate_anomaly("stateful", 2000) is None
    assert check_rate_anomaly("stateful", 2001) == "rate_anomaly"

    print("\nAll assertions passed.")
