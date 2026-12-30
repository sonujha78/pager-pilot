import html
import json
import secrets
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "action-runner"))
import runner  # noqa: E402

HOST = "127.0.0.1:8099"
TOKEN = secrets.token_urlsafe(16)


def latest():
    files = sorted((ROOT / "reports").glob("2*.json"))
    return json.loads(files[-1].read_text()) if files else None


def decided(pid):
    if not runner.AUDIT.exists():
        return False
    records = map(json.loads, runner.AUDIT.read_text().splitlines())
    return any(r.get("id") == pid and r["event"] in ("approved", "rejected") for r in records)


def page():
    p = latest()
    body = "<p>No proposals yet.</p>"
    if p:
        body = f"<h2>Proposal {html.escape(p['id'])}</h2><pre>{html.escape(json.dumps(p['diagnosis'], indent=2))}</pre>"
        try:
            command, _ = runner.plan(p["diagnosis"])
            run = " ".join(command)
        except (ValueError, OSError) as error:
            run, command = str(error), None
        body += f"<p><b>Will run:</b> <code>{html.escape(run)}</code></p>"
        if decided(p["id"]):
            body += "<p>Already decided.</p>"
        elif time.time() - p["created"] > 1800:
            body += "<p>Expired. Run the agent again.</p>"
        else:
            buttons = "<button name=d value=rejected>Reject</button>"
            if command:
                buttons = "<button name=d value=approved>Approve</button> " + buttons
            body += (f"<form method=post><input type=hidden name=token value={TOKEN}>"
                     f"<input type=hidden name=id value='{html.escape(p['id'])}'>{buttons}</form>")
    log = runner.AUDIT.read_text()[-4000:] if runner.AUDIT.exists() else ""
    return f"<meta charset=utf-8><title>Pager Pilot</title><h1>Pager Pilot</h1>{body}<h2>Audit log</h2><pre>{html.escape(log)}</pre>"


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, text):
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(text.encode())

    def do_GET(self):
        if self.headers.get("Host") != HOST:
            return self.reply(403, "forbidden")
        self.reply(200, page())

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(length).decode()).items()}
        p = latest()
        if (self.headers.get("Host") != HOST or form.get("token") != TOKEN or not p
                or form.get("id") != p["id"] or decided(p["id"])
                or time.time() - p["created"] > 1800
                or form.get("d") not in ("approved", "rejected")):
            return self.reply(403, "refused")
        runner.audit(form["d"], id=p["id"], diagnosis=p["diagnosis"])
        if form["d"] == "approved":
            try:
                code, output = runner.execute(p["diagnosis"])
                runner.audit("executed", id=p["id"], exit_code=code, output=output)
            except Exception as error:
                runner.audit("failed", id=p["id"], error=str(error))
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()


print(f"Console: http://{HOST}")
HTTPServer(("127.0.0.1", 8099), Handler).serve_forever()
