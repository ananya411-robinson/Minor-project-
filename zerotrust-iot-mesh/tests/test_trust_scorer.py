"""
Unit tests for the Week 3 trust scoring rules.

trust_scorer has no database or MQTT imports, so these need no mocks and no
broker — they are pure function calls.
"""

import pytest

from gateway.core import trust_scorer


# --- update_score -----------------------------------------------------------

@pytest.mark.parametrize("reason,expected", [
    (None, 95),                  # clean heartbeat: slow +5 recovery
    ("ok", 95),
    ("INVALID_HMAC", 60),        # -30, heaviest: no benign cause
    ("REPLAY_SEQUENCE", 65),     # -25
    ("STALE_TIMESTAMP", 70),     # -20, lightest crypto failure (clock drift)
    ("rate_anomaly", 80),        # -10, circumstantial only
    ("MISSING_FIELDS", 75),      # -15
    ("UNKNOWN_DEVICE", 60),      # -30
])
def test_penalty_table(reason, expected):
    assert trust_scorer.update_score(90, reason) == expected


def test_accepts_verify_message_tuple_form():
    # auth_verifier.verify_message() returns (is_valid, reason).
    assert trust_scorer.update_score(90, (True, None)) == 95
    assert trust_scorer.update_score(90, (False, "INVALID_HMAC")) == 60


def test_unknown_reason_is_a_noop():
    assert trust_scorer.update_score(90, "SOME_NEW_CODE") == 90


def test_score_is_clamped_to_0_100():
    assert trust_scorer.update_score(100, None) == 100
    assert trust_scorer.update_score(98, None) == 100
    assert trust_scorer.update_score(10, "INVALID_HMAC") == 0
    assert trust_scorer.update_score(0, "INVALID_HMAC") == 0


# --- get_status -------------------------------------------------------------

@pytest.mark.parametrize("score,status", [
    (100, "TRUSTED"), (50, "TRUSTED"),
    (49, "SUSPICIOUS"), (20, "SUSPICIOUS"),
    (19, "QUARANTINED"), (0, "QUARANTINED"),
])
def test_status_thresholds(score, status):
    assert trust_scorer.get_status(score) == status


def test_single_failure_cannot_reach_quarantine_from_trusted():
    """The 20/50 gap is one full INVALID_HMAC wide, by design."""
    worst = min(trust_scorer.PENALTIES.values())
    for score in range(trust_scorer.TRUSTED_THRESHOLD, 101):
        after = trust_scorer.update_score(score, "INVALID_HMAC")
        assert trust_scorer.get_status(after) != "QUARANTINED"
    assert trust_scorer.TRUSTED_THRESHOLD + worst <= trust_scorer.QUARANTINE_THRESHOLD


# --- the full degradation path ---------------------------------------------

def test_device_degrades_then_recovers():
    score = 100
    assert trust_scorer.get_status(score) == "TRUSTED"

    score = trust_scorer.update_score(score, "INVALID_HMAC")     # 70
    score = trust_scorer.update_score(score, "rate_anomaly")     # 60
    assert trust_scorer.get_status(score) == "TRUSTED"

    score = trust_scorer.update_score(score, "STALE_TIMESTAMP")  # 40
    assert trust_scorer.get_status(score) == "SUSPICIOUS"

    score = trust_scorer.update_score(score, "REPLAY_SEQUENCE")  # 15
    assert trust_scorer.get_status(score) == "QUARANTINED"

    # Recovery is deliberately asymmetric: +5 a beat, so climbing out of
    # quarantine back to TRUSTED takes seven clean heartbeats from 15.
    beats = 0
    while trust_scorer.get_status(score) != "TRUSTED":
        score = trust_scorer.update_score(score, None)
        beats += 1
    assert (beats, score) == (7, 50)


# --- check_rate_anomaly -----------------------------------------------------

def test_first_heartbeat_is_never_an_anomaly():
    assert trust_scorer.check_rate_anomaly("dev", 1000, None) is None


@pytest.mark.parametrize("interval,expected", [
    (1, "rate_anomaly"),    # MISBEHAVE_ON floods at 1s
    (2, "rate_anomaly"),    # just inside the 3s floor
    (3, None),              # boundary is inclusive
    (5, None),              # the nominal TELEMETRY_INTERVAL_SEC cadence
    (10, None),             # a couple of missed beats is not yet an anomaly
    (45, None),             # boundary is inclusive
    (46, "rate_anomaly"),   # missed beats
    (300, "rate_anomaly"),
])
def test_interval_bounds(interval, expected):
    assert trust_scorer.check_rate_anomaly("dev", 1000 + interval, 1000) == expected


def test_tracks_last_seen_per_device():
    trust_scorer._last_seen.clear()
    # Each device's interval is measured against its own previous heartbeat,
    # not against whichever device happened to publish last.
    assert trust_scorer.check_rate_anomaly("dev-a", 1000) is None
    assert trust_scorer.check_rate_anomaly("dev-b", 1001) is None
    assert trust_scorer.check_rate_anomaly("dev-a", 1010) is None
    assert trust_scorer.check_rate_anomaly("dev-b", 1002) == "rate_anomaly"


# --- cadence / threshold coupling (regression guard for the §9.1 defect) -----

def test_nominal_firmware_cadence_is_not_an_anomaly():
    """
    The bug this guards: MIN_INTERVAL was once set ABOVE the firmware's publish
    interval, so every healthy device tripped rate_anomaly on every heartbeat
    and quarantined itself in under a minute.

    NOMINAL_INTERVAL must track TELEMETRY_INTERVAL_SEC in
    firmware/common/include/device_config.h, and must sit strictly inside the
    anomaly bounds with room for jitter on both sides.
    """
    assert trust_scorer.MIN_INTERVAL < trust_scorer.NOMINAL_INTERVAL < trust_scorer.MAX_INTERVAL
    for jitter in range(0, 3):
        assert trust_scorer.check_rate_anomaly(
            "dev", 1000 + trust_scorer.NOMINAL_INTERVAL + jitter, 1000) is None


def test_healthy_device_never_drifts_out_of_trusted():
    """A device publishing on cadence with valid messages must stay at 100."""
    score = 100
    t = 1000
    for _ in range(60):  # 5 minutes at the nominal cadence
        t += trust_scorer.NOMINAL_INTERVAL
        reason = trust_scorer.check_rate_anomaly("healthy", t)
        assert reason is None
        score = trust_scorer.update_score(score, None)
    assert (score, trust_scorer.get_status(score)) == (100, "TRUSTED")


def test_genuine_flooding_is_still_caught():
    """MISBEHAVE_ON publishes every 1s; that must still trip."""
    trust_scorer._last_seen.clear()
    assert trust_scorer.check_rate_anomaly("flood", 1000) is None
    for t in range(1001, 1006):
        assert trust_scorer.check_rate_anomaly("flood", t) == "rate_anomaly"
