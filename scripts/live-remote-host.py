#!/usr/bin/env python3
"""Host-side listener for the temporary BidonaOS live-session polling tunnel.

Run on the helper host:
    python3 scripts/live-remote-host.py --port 8766 --token TOKEN

Submit a command and wait for its result:
    curl --data-binary 'uname -a' -H 'X-Bidona-Token: TOKEN' \
      'http://127.0.0.1:8766/exec?wait=120'

Only the token holder can enqueue/poll commands.
"""
from __future__ import annotations

import argparse
import json
import queue
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


class State:
    def __init__(self, token: str) -> None:
        self.token = token
        self.jobs: "queue.Queue[dict]" = queue.Queue()
        self.pending: dict[str, dict] = {}
        self.results: dict[str, dict] = {}
        self.events: dict[str, threading.Event] = {}
        self.lock = threading.Lock()


STATE: State


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: object) -> None:
        return

    def _check(self) -> bool:
        if self.headers.get("X-Bidona-Token") != STATE.token:
            self.send_error(403, "Bad token")
            return False
        return True

    def _send(self, code: int, body: bytes, ctype: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if not self._check():
            return
        if urlparse(self.path).path == "/ping":
            self._send(200, b'{"ok":true}\n')
        else:
            self._send(404, b'{"error":"not found"}\n')

    def do_POST(self) -> None:
        if not self._check():
            return
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        length = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(min(length, 1024 * 1024))
        if parsed.path == "/poll":
            try:
                job = STATE.jobs.get_nowait()
            except queue.Empty:
                self._send(204, b"")
                return
            self._send(200, json.dumps(job).encode("utf-8"))
            return
        if parsed.path == "/result":
            job_id = query.get("id", [""])[0]
            try:
                result = json.loads(body.decode("utf-8"))
            except ValueError:
                result = {"exit": 1, "stdout": "", "stderr": "bad result JSON"}
            with STATE.lock:
                STATE.results[job_id] = result
                event = STATE.events.get(job_id)
                if event:
                    event.set()
            self._send(200, b'{"ok":true}\n')
            return
        if parsed.path == "/exec":
            cmd = body.decode("utf-8", "replace")
            try:
                timeout = max(1, min(600, int(query.get("timeout", ["60"])[0])))
            except ValueError:
                timeout = 60
            try:
                wait = max(1, min(300, int(query.get("wait", ["120"])[0])))
            except ValueError:
                wait = 120
            job_id = uuid.uuid4().hex[:12]
            event = threading.Event()
            with STATE.lock:
                STATE.events[job_id] = event
            STATE.jobs.put({"id": job_id, "cmd": cmd, "timeout": timeout})
            event.wait(wait)
            with STATE.lock:
                result = STATE.results.pop(job_id, None)
                STATE.events.pop(job_id, None)
            if result is None:
                self._send(504, json.dumps({"error": "timeout waiting for client", "id": job_id}).encode("utf-8"))
            else:
                self._send(200, json.dumps(result).encode("utf-8"))
            return
        self._send(404, b'{"error":"not found"}\n')


def main() -> None:
    global STATE
    ap = argparse.ArgumentParser()
    ap.add_argument("--bind", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--token", required=True)
    args = ap.parse_args()
    STATE = State(args.token)
    print(f"Listening on {args.bind}:{args.port}", flush=True)
    ThreadingHTTPServer((args.bind, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
