# starccm-mcp
# © 2026 RHerAle
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms under section 7 of the GPL apply: see NOTICE.
"""Runs one STAR-CCM+ command of a job and outlives the MCP server.

Started by jobs.start as `python runner.py <job folder>`. It writes the output to log.txt, masking each line,
writes the process id and start time of the command to `pid` and the port that a server announces to `port`,
touches `alive` while the command runs, kills it when a file named `cancel` appears and leaves the exit code in
result.json.
The MCP server only reads those files, so a job survives a cut MCP call or a restart of the server.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from contextlib import suppress
from pathlib import Path

from starccm_mcp.masking import mask

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# Printed by a server after its "Loading:" line (14 logs of 2502). The port can differ from the one in -port if that
# one was taken.
READY = re.compile(r"Server::start -host \S*:(\d+)\s*$")


def decode(b: bytes) -> str:
    for enc in ("utf-8", "cp1252"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            pass
    return b.decode("latin-1")


def process_started(pid: int) -> float | None:
    """When a process that is still running started. None if it is not running (or not on Windows)."""
    if os.name != "nt" or not 0 < pid < 2**32:
        return None
    k = ctypes.WinDLL("kernel32")
    k.OpenProcess.restype = ctypes.c_void_p
    h = ctypes.c_void_p(k.OpenProcess(0x1000, False, pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        times, code = [ctypes.c_uint64() for _ in range(4)], ctypes.c_ulong()
        if not k.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != 259:  # STILL_ACTIVE
            return None
        if not k.GetProcessTimes(h, *map(ctypes.byref, times)):
            return None
        return times[0].value / 1e7 - 11644473600  # from 100 ns since 1601
    finally:
        k.CloseHandle(h)


def kill_tree(pid: int) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], stdin=subprocess.DEVNULL, capture_output=True,
                       creationflags=NO_WINDOW)
    else:
        os.killpg(pid, signal.SIGKILL)


def write(path: Path, text: str) -> None:
    """Whole or not at all, because other processes are reading."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _copy_output(p: subprocess.Popen, log: Path, port: list[str]) -> None:
    with log.open("w", encoding="utf-8", newline="\n") as f:
        for raw in p.stdout:  # whatever happens to the log, keep reading: a full pipe would stop the command
            line = decode(raw)
            with suppress(OSError):
                f.write(mask(line).replace("\r\n", "\n"))
                f.flush()
            if m := READY.match(line):  # the raw line: masking can hide the port
                port.append(m.group(1))


def main(folder: str) -> None:
    d = Path(folder)
    job = json.loads((d / "job.json").read_text(encoding="utf-8"))
    args = job["command"]
    if os.name == "nt":
        # Python wraps this in cmd /c "...", so the inner quotes survive.
        command: str | list[str] = " ".join(a if a.startswith("-") else f'"{a}"' for a in args)
    else:
        command = args
    p = subprocess.Popen(command, shell=os.name == "nt", cwd=d, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, creationflags=NO_WINDOW, start_new_session=os.name != "nt")
    port: list[str] = []
    reader = threading.Thread(target=_copy_output, args=(p, d / "log.txt", port), daemon=True)
    reader.start()
    cancelled = False
    while p.poll() is None:
        with suppress(OSError):  # a file that another program holds for a moment: the next turn tries again
            (d / "alive").touch()
            if not (d / "pid").exists() and (started := process_started(p.pid)):
                write(d / "pid", f"{p.pid} {started}")
            if port and job["kind"] == "server" and not (d / "port").exists():
                write(d / "port", port[0])
        if not cancelled and (d / "cancel").exists():
            cancelled = True
            kill_tree(p.pid)
        time.sleep(0.3)
    reader.join(timeout=5)  # a grandchild may keep the pipe open
    result = json.dumps({"exit_code": p.returncode, "cancelled": cancelled, "ended": time.time()})
    for _ in range(20):
        with suppress(OSError):
            write(d / "result.json", result)
            break
        time.sleep(0.3)


if __name__ == "__main__":
    main(sys.argv[1])
