#!/usr/bin/env python3
"""Temporary token-protected remote command helper for the BidonaOS live shell.

Usage (on the live ThinkPad console):
    curl -fsSL https://raw.githubusercontent.com/Goshko812/bidonaos-packages/master/scripts/live-remote-helper.py \
      | python3 - 192.168.1.8 TOKEN

The helper binds 0.0.0.0:8765, accepts only clients from ALLOWED_IP (or any if
ALLOWED_IP is *), and requires X-Bidona-Token. Stop it with Ctrl+C or kill the
process; nothing is persisted to the installed target.
"""
from __future__ import annotations

import json
import os
import shlex
import socket
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ALLOWED_IP = sys.argv[1] if len(sys.argv) > 1 else "192.168.1.8"
TOKEN = sys.argv[2] if len(sys.argv) > 2 else ""
PORT = int(sys.argv[3]) if len(sys.argv) > 3 else 8765
MAX_OUT = 200_000


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: object) -> None:
        print("helper:", fmt % args, flush=True)

    def _allowed(self) -> bool:
        if ALLOWED_IP != "*" and self.client_address[0] != ALLOWED_IP:
            self.send_error(403, "Forbidden client")
            return False
        if self.headers.get("X-Bidona-Token") != TOKEN:
            self.send_error(403, "Bad token")
            return False
        return True

    def _send(self, code: int, body: bytes, ctype: str = "text/plain; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if not self._allowed():
            return
        if urlparse(self.path).path == "/ping":
            self._send(200, b"pong\n")
        else:
            self._send(404, b"not found\n")

    def do_POST(self) -> None:
        if not self._allowed():
            return
        parsed = urlparse(self.path)
        if parsed.path != "/run":
            self._send(404, b"not found\n")
            return
        query = parse_qs(parsed.query)
        try:
            timeout = max(1, min(600, int(query.get("timeout", ["60"])[0])))
        except ValueError:
            timeout = 60
        length = int(self.headers.get("Content-Length", "0") or "0")
        command = self.rfile.read(min(length, 1024 * 1024)).decode("utf-8", "replace")
        try:
            proc = subprocess.run(
                ["/bin/sh", "-c", command],
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            result = {
                "exit": proc.returncode,
                "stdout": proc.stdout[-MAX_OUT:],
                "stderr": proc.stderr[-MAX_OUT:],
            }
        except subprocess.TimeoutExpired as exc:
            result = {
                "exit": 124,
                "stdout": (exc.stdout or b"")[-MAX_OUT:] if isinstance(exc.stdout, bytes) else (exc.stdout or "")[-MAX_OUT:],
                "stderr": "timeout",
            }
        except Exception as exc:  # noqa: BLE001
            result = {"exit": 1, "stdout": "", "stderr": f"{type(exc).__name__}: {exc}"}
        self._send(200, json.dumps(result).encode("utf-8"), "application/json")


def main() -> None:
    if not TOKEN:
        raise SystemExit("usage: live-remote-helper.py ALLOWED_IP TOKEN [PORT]")
    local_ip = "unknown"
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("192.168.1.1", 80))
        local_ip = sock.getsockname()[0]
        sock.close()
    except OSError:
        pass
    print(f"BidonaOS live helper listening on http://{local_ip}:{PORT}", flush=True)
    print(f"Allowed client: {ALLOWED_IP}  token: {TOKEN}", flush=True)
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
