import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "agent"), str(ROOT / "action-runner")]

import agent  # noqa: E402
import runner  # noqa: E402


def deploy(change, when="2026-12-30T10:00:00Z"):
    return json.dumps({"time": when, "service": "orders", "from": "v1", "to": "v2", "change": change})


ALERT = "HighErrorRate job=orders since=2026-12-30T10:01:00.000Z"


def test_recent_deploy_is_suspect():
    assert agent.suspect_deploy(ALERT, deploy("feat: x")) == "orders"


def test_old_deploy_and_rollback_are_not_suspect():
    assert agent.suspect_deploy(ALERT, deploy("feat: x", "2026-12-30T08:00:00Z")) == ""
    assert agent.suspect_deploy(ALERT, deploy("rollback")) == ""


@pytest.mark.parametrize("action,service", [
    ("escalate", "orders"), ("fix_code", "orders"), ("rollback", "payments"),
    ("restart", "postgres; rm -rf /"), ("delete_database", "orders"),
])
def test_runner_refuses(action, service):
    with pytest.raises(ValueError):
        runner.plan({"action": action, "root_cause_service": service})


def test_runner_restart_is_a_fixed_command():
    command, _ = runner.plan({"action": "restart", "root_cause_service": "payments"})
    assert command == ["docker", "compose", "restart", "payments"]
