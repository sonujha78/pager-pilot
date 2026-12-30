"""The only code that changes the system. Fixed commands, validated inputs."""
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUDIT = ROOT / "reports" / "audit.jsonl"
SERVICES = {"gateway", "orders", "inventory", "payments"}
MIGRATION = ROOT / "db" / "migrations" / "001_orders_customer_index.sql"


def audit(event, **data):
    record = {"time": datetime.now(timezone.utc).isoformat(), "event": event, **data}
    with AUDIT.open("a") as f:
        f.write(json.dumps(record) + "\n")


def plan(diagnosis):
    """Return (command, stdin_text), or raise ValueError if nothing may run."""
    action, service = diagnosis.get("action"), diagnosis.get("root_cause_service")
    if service not in SERVICES:
        raise ValueError("unknown service")
    if action == "restart":
        return ["docker", "compose", "restart", service], None
    if action == "apply_index":
        cmd = "docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U shop -d shop"
        return cmd.split(), MIGRATION.read_text()
    if action == "rollback" and service == "orders":
        history = (ROOT / "deploys" / "history.jsonl").read_text().splitlines()
        last = json.loads(history[-1])
        if last["change"] == "rollback":
            raise ValueError("already rolled back")
        return [str(ROOT / "scripts" / "deploy.sh"), last["from"], "rollback"], None
    raise ValueError(f"'{action}' needs a human")


def execute(diagnosis):
    command, stdin = plan(diagnosis)
    result = subprocess.run(command, cwd=ROOT, input=stdin, text=True,
                            capture_output=True, timeout=300)
    return result.returncode, (result.stdout + result.stderr)[-1500:]
