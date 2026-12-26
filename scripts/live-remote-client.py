#!/usr/bin/env python3
"""Outbound polling client for a temporary BidonaOS live-session command tunnel.

Run on the ThinkPad live root shell:
    curl -fsSL https://raw.githubusercontent.com/Goshko812/bidonaos-packages/master/scripts/live-remote-client.py \
      | python3 - 192.168.1.8 8766 TOKEN

The client only connects outward to the given host/port, executes commands
received from the token-protected host listener, and posts the results back.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request

HOST = sys.argv[1] if len(sys.argv) > 1 else "192.168.1.8"
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8766
TOKEN = sys.argv[3] if len(sys.argv) > 3 else ""
BASE = f"http://{HOST}:{PORT}"


def post(path: str, data: bytes, timeout: float = 15) -> bytes:
    req = urllib.request.Request(
        BASE + path,
        data=data,
        headers={"X-Bidona-Token": TOKEN, "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def run_command(cmd: str, timeout: int) -> dict:
    try:
        proc = subprocess.run(
            ["/bin/sh", "-c", cmd],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return {
            "exit": proc.returncode,
            "stdout": proc.stdout[-200_000:],
            "stderr": proc.stderr[-200_000:],
        }
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout or ""
        err = exc.stderr or ""
        if isinstance(out, bytes):
            out = out.decode("utf-8", "replace")
        if isinstance(err, bytes):
            err = err.decode("utf-8", "replace")
        return {"exit": 124, "stdout": out[-200_000:], "stderr": (err + "\ntimeout")[-200_000:]}
    except Exception as exc:  # noqa: BLE001
        return {"exit": 1, "stdout": "", "stderr": f"{type(exc).__name__}: {exc}"}


def main() -> None:
    if not TOKEN:
        raise SystemExit("usage: live-remote-client.py HOST PORT TOKEN")
    print(f"Connecting outward to {BASE} ...", flush=True)
    warned = 0.0
    connected = False
    while True:
        try:
            raw = post("/poll", b"", timeout=10)
            if not connected:
                print("Connected. Waiting for commands...", flush=True)
                connected = True
            if raw:
                job = json.loads(raw.decode("utf-8"))
                if job.get("id"):
                    cmd = job.get("cmd", "")
                    timeout = int(job.get("timeout", 60))
                    print(f"[remote] id={job['id']} cmd={cmd[:120]!r}", flush=True)
                    result = run_command(cmd, timeout)
                    post(f"/result?id={job['id']}", json.dumps(result).encode("utf-8"), timeout=20)
            warned = 0.0
            time.sleep(0.5)
        except KeyboardInterrupt:
            break
        except (urllib.error.URLError, OSError, ValueError) as exc:
            now = time.monotonic()
            if now - warned > 10:
                print(f"waiting for host {BASE}: {exc}", flush=True)
                warned = now
            time.sleep(1.0)


if __name__ == "__main__":
    main()
