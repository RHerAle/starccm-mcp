# starccm-mcp
# © 2026 RHerAle
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms under section 7 of the GPL apply: see NOTICE.
"""Runs one STAR-CCM+ command of a job and outlives the MCP server.

Started by jobs.start as `python runner.py <job folder>`. It writes the output to log.txt, masking each line,
touches `alive` while the command runs, writes the port that a server announces to `port`, kills the command
when a file named `cancel` appears and leaves the exit code in result.json. The MCP server only reads those files, so a job survives a cut MCP call or a
restart of the server.
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from starccm_mcp.masking import mask

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# Printed by a server after its "Loading:" line (14 logs of 2502). The port can differ from the one in -port if that one was taken.
READY = re.compile(r"Server::start -host \S*:(\d+)\s*$")


def decode(b: bytes) -> str:
    for enc in ("utf-8", "cp1252"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            pass
    return b.decode("latin-1")


def _kill_tree(p: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, creationflags=NO_WINDOW)
    else:
        os.killpg(p.pid, signal.SIGKILL)


def write(path: Path, text: str) -> None:
    """Whole or not at all, because other processes are reading."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _copy_output(p: subprocess.Popen, d: Path) -> None:
    with (d / "log.txt").open("w", encoding="utf-8", newline="\n") as f:
        for raw in p.stdout:
            line = decode(raw)
            f.write(mask(line).replace("\r\n", "\n"))
            f.flush()
            m = READY.match(line)  # the raw line: masking can hide the port
            if m and not (d / "port").exists():
                write(d / "port", m.group(1))


def main(folder: str) -> None:
    d = Path(folder)
    args = json.loads((d / "job.json").read_text(encoding="utf-8"))["command"]
    if os.name == "nt":
        # Python wraps this in cmd /c "...", so the inner quotes survive.
        command: str | list[str] = " ".join(a if a.startswith("-") else f'"{a}"' for a in args)
    else:
        command = args
    p = subprocess.Popen(command, shell=os.name == "nt", cwd=d, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, creationflags=NO_WINDOW, start_new_session=os.name != "nt")
    reader = threading.Thread(target=_copy_output, args=(p, d), daemon=True)
    reader.start()
    cancelled = False
    while p.poll() is None:
        (d / "alive").touch()
        if not cancelled and (d / "cancel").exists():
            cancelled = True
            _kill_tree(p)
        time.sleep(0.3)
    reader.join(timeout=5)  # a grandchild may keep the pipe open
    write(d / "result.json", json.dumps({"exit_code": p.returncode, "cancelled": cancelled, "ended": time.time()}))


if __name__ == "__main__":
    main(sys.argv[1])
