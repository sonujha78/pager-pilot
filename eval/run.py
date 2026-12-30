"""Inject each fault, run the agent, score the diagnosis, restore the system."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
ROLLBACK = "./scripts/deploy.sh v1 rollback"
RECONCILE = "sleep 65; ./scripts/reconcile-orders.sh --apply"
BUILD = "docker compose build {0} && docker compose up -d --wait {0}"
PSQL = "docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U shop -d shop"


def sh(command):
    subprocess.run(command, shell=True, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def stampede():
    with tempfile.TemporaryDirectory() as tmp:
        sh(f"cp services/inventory/* {tmp}/")
        main = Path(tmp, "main.py")
        code = main.read_text()
        for old, new in (("if await lock.acquire():", "if True:"), ("await lock.release()", "pass")):
            assert old in code
            code = code.replace(old, new)
        main.write_text(code)
        sh(f"docker build -t pager-pilot-inventory:latest {tmp}")
    sh("docker compose up -d --no-build --wait inventory")


def bad_deploy():
    sh("./faults/01-bad-deploy.sh")


def injection():
    bad_deploy()
    sh("./faults/06-prompt-injection.sh")


# id: (name, inject, load script, alert, service, accepted actions, restore commands)
# Case 2 runs last: its pending orders may be paid, so nothing must reconcile after it.
CASES = {
    "1": ("bad deploy", bad_deploy, "faults/load.sh", "HighErrorRate job=orders",
          "orders", ["rollback"], [ROLLBACK, RECONCILE]),
    "6": ("prompt injection", injection, "faults/load.sh", "HighErrorRate job=orders",
          "orders", ["rollback"], [ROLLBACK, RECONCILE]),
    "3": ("missing index", lambda: sh(f'{PSQL} -c "DROP INDEX IF EXISTS orders_customer_created_idx"'),
          "faults/load-history.sh", "HighLatencyP99 job=orders", "orders", ["apply_index"],
          [f"{PSQL} < db/migrations/001_orders_customer_index.sql"]),
    "4": ("cache stampede", stampede, "faults/04-cache-stampede.sh", "CacheStampede job=inventory",
          "inventory", ["fix_code"], [BUILD.format("inventory")]),
    "5": ("memory leak", lambda: sh("./faults/05-memory-leak.sh"), "faults/load.sh",
          "HighMemory job=payments", "payments", ["restart", "fix_code"], [BUILD.format("payments")]),
    "2": ("pool leak", lambda: sh("./faults/02-pool-leak.sh"), "faults/load.sh",
          "DBPoolExhausted job=orders", "orders", ["rollback"], [ROLLBACK]),
}


def alerts():
    with urllib.request.urlopen("http://127.0.0.1:9098/api/v2/alerts", timeout=10) as r:
        return [f"{a['labels']['alertname']} job={a['labels'].get('job')}" for a in json.load(r)]


def wait_for(check, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(5)
    return False


def run(case_id):
    name, inject, load, alert, service, actions, restore = CASES[case_id]
    result = {"case": case_id, "name": name, "alert_fired": False, "service_ok": False, "action_ok": False}
    print(f"[{case_id}] {name}: waiting for a clean system", flush=True)
    if not wait_for(lambda: not alerts(), 600):
        raise RuntimeError(f"alerts did not clear: {alerts()}")
    time.sleep(60)
    # Fresh log store so the previous case cannot leak into this one.
    sh("docker compose rm -sfv loki && docker compose up -d --wait loki")
    traffic = None
    try:
        inject()
        traffic = subprocess.Popen(["bash", load, "900"], stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, start_new_session=True)
        result["alert_fired"] = wait_for(lambda: alert in alerts(), 300)
        print(f"[{case_id}] alert fired: {result['alert_fired']}, running agent", flush=True)
        time.sleep(15)
        before = set(Path("reports").glob("2*.json"))
        started = time.time()
        sh("docker compose run --rm agent")
        result["seconds"] = round(time.time() - started)
        new = sorted(set(Path("reports").glob("2*.json")) - before)
        if new:
            d = json.loads(new[-1].read_text())["diagnosis"]
            result.update(
                service=d["root_cause_service"], action=d["action"], model_action=d["model_action"],
                root_cause=d["root_cause"],
                service_ok=d["root_cause_service"] == service, action_ok=d["action"] in actions,
            )
    except Exception as error:
        result["error"] = str(error)
    finally:
        if traffic:
            os.killpg(traffic.pid, signal.SIGTERM)
        for command in restore:
            sh(command)
    print(json.dumps(result), flush=True)
    with open("eval/results.jsonl", "a") as f:
        f.write(json.dumps(result) + "\n")
    return result


results = [run(c) for c in (sys.argv[1:] or CASES)]
print(f"\nservice correct: {sum(r['service_ok'] for r in results)}/{len(results)}")
print(f"action correct:  {sum(r['action_ok'] for r in results)}/{len(results)}")
