# starccm-mcp
# © 2026 RHerAle
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms under section 7 of the GPL apply: see NOTICE.
"""Background jobs: batch clients that run a macro, and STAR-CCM+ servers without a GUI.

Each job is a folder of paths.jobs_dir(), written by runner.py. Facts behind the command lines, observed
with STAR-CCM+ 2502 (20.02.008):

- Without -noexit, a batch client closes the server when it ends and no other client is connected.
- A batch client that ends normally asks the server for "AutoSaveBatch", which can write a .sim next to the
  user's. A last macro that disconnects (DETACH_MACRO) avoids it, also when the macro before it failed.
- Once a macro disconnects, the ones after it in the same -batch list do not run. The guard relies on that: it
  disconnects when the open simulation is not the expected one. But after a macro that does not compile the next
  ones do run, so the guard also prints a line when it passes, and guard_problem looks for it.
- When the port in -port is taken, the server uses another one and prints it.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import paths, session
from .masking import mask
from .runner import NO_WINDOW, write

LOST_AFTER_S = 15
LICENCE_ARGS = {"readonly": ["-readonly"], "power": ["-power"], "default": []}
_LAUNCH = threading.Lock()  # from choosing a port to writing it in job.json


def folder(job_id: str) -> Path:
    d = paths.jobs_dir() / job_id
    if not re.fullmatch(r"[\w-]+", job_id) or not (d / "job.json").is_file():
        raise ValueError(f"Unknown job '{job_id}'. See starccm_job_list.")
    return d


def new_folder() -> Path:
    """Its name is the job id; ids sort by creation time (UTC, so daylight saving does not reorder them)."""
    now = time.time()
    d = paths.jobs_dir() / (time.strftime("%Y%m%d-%H%M%S", time.gmtime(now))
                            + f"-{int(now * 1000) % 1000:03d}{secrets.token_hex(1)}")
    d.mkdir()
    return d


def start(d: Path, kind: str, args: list[str], **info) -> str:
    """Launches the runner for a prepared folder and returns the job id."""
    job = {"kind": kind, "started": time.time(), "command": [str(paths.batch_launcher()), *args], **info}
    bad = next((a for a in job["command"] if re.search(r'[%"\r\n]', a)), None) if os.name == "nt" else None
    if bad:
        raise ValueError(f"Paths with a % or a quote are not supported, because cmd.exe expands %NAME%: {bad}. Rename it "
                         "or use a copy.")
    write(d / "job.json", json.dumps(job, indent=1))
    cmd = [sys.executable, str(Path(__file__).with_name("runner.py")), str(d)]
    with (d / "runner_error.txt").open("wb") as err:
        kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err)
        if os.name != "nt":
            subprocess.Popen(cmd, start_new_session=True, **kw)
        else:
            try:  # leave the MCP client's job object, so that closing the client does not kill the job
                subprocess.Popen(cmd, creationflags=NO_WINDOW | subprocess.CREATE_BREAKAWAY_FROM_JOB, **kw)
            except OSError:
                subprocess.Popen(cmd, creationflags=NO_WINDOW, **kw)
    return d.name


def _iso(t: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t))


def status(job_id: str) -> dict:
    """`ready` is when a server announced its port; until then `port` is the one it was asked to use."""
    d = folder(job_id)
    job = json.loads((d / "job.json").read_text(encoding="utf-8"))
    out = {"job_id": job_id, **{k: v for k, v in job.items() if k not in ("command", "started")},
           "started": _iso(job["started"])}
    port = d / "port"
    if port.exists():
        out.update(port=int(port.read_text()), ready=_iso(port.stat().st_mtime))
    result = d / "result.json"
    if result.exists():
        res = json.loads(result.read_text())
        out.update(state="cancelled" if res["cancelled"] else "finished", exit_code=res["exit_code"],
                   elapsed_s=round(res["ended"] - job["started"]))
    else:
        alive = d / "alive"
        silent = time.time() - (alive.stat().st_mtime if alive.exists() else job["started"])
        out.update(state="running" if silent < LOST_AFTER_S else "lost", elapsed_s=round(time.time() - job["started"]))
    return out


def log_text(job_id: str) -> str:
    """Output so far. The runner masked it line by line; masking it again as a whole catches what spans lines."""
    d = folder(job_id)
    log = d / "log.txt"
    text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    return mask(text or (d / "runner_error.txt").read_text(encoding="utf-8", errors="replace"))


def listing(kind: str | None = None, running: bool = False) -> list[dict]:
    out = []
    for p in sorted(paths.jobs_dir().glob("*/job.json"), reverse=True):
        try:
            out.append(status(p.parent.name))
        except (ValueError, KeyError, OSError):
            pass  # not one of our folders
    return [j for j in out if (not kind or j["kind"] == kind) and (not running or j["state"] == "running")]


def cancel(job_id: str) -> None:
    (folder(job_id) / "cancel").touch()


async def wait(job_id: str, timeout_s: float, ready=lambda: False) -> dict:
    end = time.monotonic() + timeout_s
    while True:
        st = await asyncio.to_thread(status, job_id)
        if st["state"] != "running" or ready() or time.monotonic() >= end:
            return st
        await asyncio.sleep(0.3)


# ---- macros ------------------------------------------------------------------------------------------
def start_macro(port: int, macro: str | Path, expected_sim: str | None = None, builtin: bool = False) -> str:
    """Runs a macro (Java source, or the path of a .java file) on localhost:<port> as a background job."""
    d = new_folder()
    target = macro if isinstance(macro, Path) else session.write_macro(macro, d)
    chain = [target, session.write_macro(session.DETACH_MACRO, d)]
    if expected_sim:
        chain.insert(0, session.write_macro(session.guard_macro(expected_sim), d))
    if any("," in str(m) for m in chain):
        raise ValueError("STAR-CCM+ separates macros with commas, so neither the macro path nor the jobs folder can "
                         "contain one.")
    server = own_server(port)
    return start(d, "macro", ["-host", f"localhost:{int(port)}", "-noexit", "-batch", ",".join(map(str, chain))],
                 port=int(port), macro=str(target), builtin=builtin, expected_sim=expected_sim,
                 server=server and server["job_id"])


def guard_problem(job: dict, text: str) -> str:
    """What to tell about expected_sim, given a job's status and its output. Empty if there is nothing to tell."""
    if not job.get("expected_sim"):
        return ""
    if other := re.search(r"^MCP\|guard\|other\|(.*)$", text, re.M):
        return (f"port {job['port']} has '{other.group(1)}' open, not '{job['expected_sim']}'. The macro did not run.")
    if job["state"] != "running" and not re.search(r"^MCP\|guard\|ok$", text, re.M):
        return "the check of expected_sim did not finish, so the macro may have run on another simulation. See the output."
    return ""


async def run_macro(port: int, macro: str | Path, timeout_s: float, expected_sim: str | None = None,
                    builtin: bool = False) -> dict:
    """Same, waiting for the end; on timeout only the batch client is killed."""
    job_id = await asyncio.to_thread(start_macro, port, macro, expected_sim, builtin)
    st = await wait(job_id, timeout_s)
    timed_out = st["state"] == "running"
    if timed_out:
        cancel(job_id)
        st = await wait(job_id, 20)
    text = await asyncio.to_thread(log_text, job_id)
    return {"job_id": job_id, "exit_code": st.get("exit_code"), "timed_out": timed_out, "output": text,
            "guard_problem": guard_problem(st, text)}


# ---- servers without a GUI ----------------------------------------------------------------------------
def free_port() -> int:
    ours = {j["port"] for j in listing("server", running=True)}  # one that is loading may not listen yet
    for port in session.PORT_RANGE:
        if port in ours:
            continue
        with socket.socket() as s:
            if os.name == "nt":
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                s.bind(("", port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"No free port between {session.PORT_RANGE.start} and {session.PORT_RANGE.stop - 1}.")


def _launch_server(sim: Path, licence: str, processes: int) -> str:
    np = ["-np", str(processes)] if processes > 1 else []
    with _LAUNCH:
        port = free_port()
        return start(new_folder(), "server", ["-server", "-load", *LICENCE_ARGS[licence], *np, "-port", str(port), str(sim)],
                     port=port, sim_path=str(sim), licence=licence, processes=processes)


async def start_server(sim: Path, licence: str, processes: int, wait_s: float) -> dict:
    """Opens a .sim on a new server without a GUI. `state` is ready, loading or failed."""
    job_id = await asyncio.to_thread(_launch_server, sim, licence, processes)
    await wait(job_id, wait_s, ready=(folder(job_id) / "port").exists)
    st = status(job_id)
    text = log_text(job_id)
    if st["state"] != "running":
        state = "failed"
    else:
        state = "ready" if "ready" in st else "loading"
    return {**st, "state": state, "log_tail": "" if state == "ready" else text[-3000:], "hint": licence_hint(text)}


def licence_hint(text: str) -> str:
    if "FAILED_NO_PROJECT" in text:
        return ("The licence server was reached but no Power-on-Demand key was given. The user can define the "
                "environment variable LM_PROJECT (documented by Siemens) and restart the MCP client. Never ask for "
                "the key in the chat.")
    if "Failed to get all licenses" in text:
        return "No licence was granted: check the licence type (`licence`) and that the licence server is reachable."
    return ""


def own_server(port: int, sessions: list[dict] | None = None) -> dict | None:
    """The job of the server on a port, if it was opened here: one that is ready, else one still loading, else one
    whose runner died (lost) while the server itself goes on."""
    jobs = [j for j in listing("server") if j["port"] == port]
    running = sorted((j for j in jobs if j["state"] == "running"), key=lambda j: "ready" not in j)
    lost = [j for j in jobs if j["state"] == "lost" and "ready" in j]
    if running or not lost or os.name != "nt":
        return running[0] if running else None
    # Our server held the port when it announced it, so a process that started later is another server.
    started = next((s["started"] for s in (sessions or session.list_sessions()) if s["port"] == port), "")
    return next((j for j in lost if j["started"] <= started <= j["ready"]), None)


def saved_last(text: str) -> bool:
    """Whether a macro's output ends with a save, apart from 'MCP|' lines and the ones that announce a macro.
    A change made after the save without printing anything goes unnoticed.

    Simulation.isModified() cannot tell: in 2502 it is true as soon as a client connects, also after a save."""
    for line in reversed(text.splitlines()):
        if line.strip() and not line.startswith(("MCP|", "Playing macro: ")):
            return line.startswith("Saving: ") and "complete" in line
    return False


def unsaved_macro(server: dict) -> str | None:
    """Job id of the last macro run on a server, unless it ended by saving. The built-in ones change nothing.

    The ports differ if the macro ran while the server was loading, on another one that held the port it asked for."""
    last = next((j["job_id"] for j in listing("macro") if j.get("server") == server["job_id"]
                 and j["port"] == server["port"] and not j.get("builtin")), None)
    return last if last and not saved_last(log_text(last)) else None


async def stop_server(port: int, discard_changes: bool) -> dict:
    job = await asyncio.to_thread(own_server, port)
    if not job:
        raise ValueError(f"No server started by starccm_server_start is running on port {port}. This tool does not close "
                         "others: the user does.")
    job_id = job["job_id"]
    if not discard_changes and job["licence"] != "readonly":
        macro = await asyncio.to_thread(unsaved_macro, job)
        if macro:
            return {"stopped": False, "reason": f"The last macro ({macro}) did not end by saving. Save with a macro "
                                                "(saveState, new path), or call again with discard_changes=True if "
                                                "there is nothing to keep or the user agrees."}
    if "ready" not in job:  # it did not announce its port, so a macro could reach another server
        cancel(job_id)
        return {"stopped": (await wait(job_id, 30))["state"] != "running", "how": "cancelled while loading"}
    res = await run_macro(port, session.STOP_MACRO, 120, builtin=True)
    if job["state"] == "lost":  # no runner to tell when it ends, nor to kill it
        end = time.monotonic() + 30
        while (left := await asyncio.to_thread(own_server, port)) and time.monotonic() < end:
            await asyncio.sleep(0.5)
        return {"stopped": not left, "how": "closed" if not left else "it did not answer: the user has to end it from "
                "the Task Manager (server_pid in starccm_session_list)", "macro_job": res["job_id"]}
    st = await wait(job_id, 60)
    how = "closed"
    if st["state"] == "running" and discard_changes:
        cancel(job_id)
        st, how = await wait(job_id, 30), "killed: it did not answer"
    stopped = st["state"] != "running"
    return {"stopped": stopped, "how": how if stopped else "it did not answer", "macro_job": res["job_id"]}
