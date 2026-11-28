import os
from unittest.mock import patch, MagicMock
from gateway.core import quarantine_manager

DEVICES = [
    {"device_id": "device-a-temp", "status": "trusted"},
    {"device_id": "device-b-motion", "status": "quarantined"},
]


def test_acl_uses_user_lines_not_clientid():
    acl = quarantine_manager.build_acl(DEVICES)
    assert "clientid" not in acl
    assert "user gateway_admin" in acl
    assert "user device-a-temp" in acl


def test_trusted_device_gets_its_own_namespace_only():
    lines = quarantine_manager.build_acl(DEVICES).splitlines()
    i = lines.index("user device-a-temp")
    assert lines[i + 1] == "topic readwrite devices/device-a-temp/#"


def test_quarantined_device_loses_access():
    lines = quarantine_manager.build_acl(DEVICES).splitlines()
    i = lines.index("user device-b-motion")
    assert lines[i + 1] == "topic read devices/quarantine/device-b-motion"
    assert "topic readwrite devices/device-b-motion/#" not in lines


def test_acl_write_is_atomic_and_private(tmp_path):
    target = tmp_path / "acl.conf"
    target.write_text("old")
    quarantine_manager.write_acl_atomically("new content", path=str(target))
    assert target.read_text() == "new content"
    assert oct(os.stat(target).st_mode & 0o777) == "0o600"
    # no temp files left behind
    assert [p.name for p in tmp_path.iterdir()] == ["acl.conf"]


def test_reload_reports_failure_when_broker_not_found():
    with patch("subprocess.run", return_value=MagicMock(returncode=1)):
        assert quarantine_manager.reload_broker() is False


def test_reload_targets_only_this_projects_broker():
    with patch("subprocess.run", return_value=MagicMock(returncode=0)) as run:
        assert quarantine_manager.reload_broker() is True
        args = run.call_args[0][0]
        assert args[:3] == ["pkill", "-HUP", "-f"]
        assert "gateway/broker/mosquitto.conf" in args[3]
