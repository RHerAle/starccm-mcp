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
from contextlib import suppress
from pathlib import Path

from . import paths, session
from .masking import mask
from .runner import NO_WINDOW, kill_tree, process_started, write

LOST_AFTER_S = 15
LICENCE_ARGS = {"readonly": ["-readonly"], "power": ["-power"], "default": []}
_LAUNCH = threading.Lock()  # from choosing a port to writing it in job.json
# Names that this package and its runner write in a job folder, besides macros (*.java).
OUR_FILES = {"job.json", "log.txt", "runner_error.txt", "alive", "pid", "port", "cancel", "result.json", "image.png",
             "job.tmp", "pid.tmp", "port.tmp", "result.tmp"}


def folder(job_id: str) -> Path:
    d = paths.jobs_dir() / job_id
    if not re.fullmatch(r"[\w-]+", job_id) or not (d / "job.json").is_file():
        raise ValueError(f"Unknown job '{job_id}'. See starccm_job_list.")
    return d


def new_folder() -> Path:
    """Its name is the job id, with the time in UTC."""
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
        raise ValueError("Paths with %, quotes or line breaks are not supported, because cmd.exe gives them a meaning of "
                         f"its own: {bad}. Rename it or use a copy.")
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


def command_pid(d: Path) -> int | None:
    """Process id of a job's command, if it is still running. Windows can give the id to another process once ours has
    ended, so the start time has to match too."""
    try:
        pid, started = (d / "pid").read_text().split()
        return int(pid) if process_started(int(pid)) == float(started) else None
    except (OSError, ValueError):
        return None


def status(job_id: str) -> dict:
    """`ready` is when a server announced its port; until then `port` is the one it was asked to use. `unwatched` means
    that the runner stopped reporting but the command goes on: it can still be killed."""
    d = folder(job_id)
    job = json.loads((d / "job.json").read_text(encoding="utf-8"))
    out = {"job_id": job_id, **{k: v for k, v in job.items() if k not in ("command", "started")},
           "started": _iso(job["started"]), "log": str(d / "log.txt")}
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
        out.update(state="running", elapsed_s=round(time.time() - job["started"]))
        if silent >= LOST_AFTER_S:
            out.update({"unwatched": True} if command_pid(d) else {"state": "lost"})
    return out


def _log(job_id: str) -> str:
    """Output so far, as the runner wrote it: each line masked."""
    d = folder(job_id)
    log = d / "log.txt"
    text = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    return text or (d / "runner_error.txt").read_text(encoding="utf-8", errors="replace")


def log_text(job_id: str) -> str:
    """Output so far, to return to the client. Masking it again as a whole catches what spans lines. It can also hide
    the start of a line that follows one ending in `license:`, so the checks in this module read _log."""
    return mask(_log(job_id))


def listing(kind: str | None = None, running: bool = False) -> list[dict]:
    """Newest first."""
    found = []
    for p in paths.jobs_dir().glob("*/job.json"):
        try:
            found.append((json.loads(p.read_text(encoding="utf-8"))["started"], p.parent.name, status(p.parent.name)))
        except (ValueError, KeyError, TypeError, OSError):
            pass  # not one of our folders
    found.sort(key=lambda f: f[:2], reverse=True)
    return [j for _, _, j in found if (not kind or j["kind"] == kind) and (not running or j["state"] == "running")]


def cancel(job_id: str) -> None:
    """Asks the runner to kill the command, and kills it here if the runner does not (it may have died)."""
    d = folder(job_id)
    (d / "cancel").touch()
    end = time.monotonic() + 5
    while (pid := command_pid(d)) and time.monotonic() < end:
        time.sleep(0.2)
    if pid:
        kill_tree(pid)


def clean(older_than_days: float) -> dict:
    """Deletes the folders of jobs that ended. It keeps the macros of an open server, because stop_server reads
    whether the last one saved, and any folder with a file that is not ours, such as one written by a macro."""
    jobs = {j["job_id"]: j for j in listing()}
    is_open = {i for i, j in jobs.items() if j["state"] == "running"}
    limit = time.time() - max(older_than_days * 86400, 3600)  # a folder without job.json may be a job being prepared
    out: dict = {"deleted": 0, "freed_mb": 0.0, "kept": {"running_or_of_an_open_server": 0, "recent": 0,
                                                         "with_other_files": [], "could_not_delete": []}}
    for d in paths.jobs_dir().iterdir():
        if not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{4,5}", d.name) or d.is_symlink() or not d.is_dir():
            continue
        files = list(d.iterdir())
        if d.name in is_open or jobs.get(d.name, {}).get("server") in is_open:
            out["kept"]["running_or_of_an_open_server"] += 1
        elif max([d.stat().st_mtime, *(f.stat().st_mtime for f in files)]) > limit:
            out["kept"]["recent"] += 1
        elif any(not f.is_file() or (f.name not in OUR_FILES and f.suffix != ".java") for f in files):
            out["kept"]["with_other_files"].append(str(d))
        else:
            size, used = sum(f.stat().st_size for f in files), d.stat().st_mtime
            try:
                for f in sorted(files, key=lambda f: f.name == "job.json"):  # last, so that a failure leaves a job
                    f.unlink()
                d.rmdir()
            except OSError:
                with suppress(OSError):  # it may be gone
                    os.utime(d, (used, used))  # still old, so the next call tries again
                out["kept"]["could_not_delete"].append(str(d))
                continue
            out["deleted"] += 1
            out["freed_mb"] += size / 1e6
    out["freed_mb"] = round(out["freed_mb"], 2)
    return out


async def wait(job_id: str, timeout_s: float, ready=lambda: False) -> dict:
    end = time.monotonic() + timeout_s
    while True:
        st = await asyncio.to_thread(status, job_id)
        if st["state"] != "running" or ready() or time.monotonic() >= end:
            return st
        await asyncio.sleep(0.3)


# ---- macros ------------------------------------------------------------------------------------------
def start_macro(port: int, macro: str | Path, expected_sim: str | None = None, builtin: bool = False,
                d: Path | None = None) -> str:
    """Runs a macro (Java source, or the path of a .java file) on localhost:<port> as a background job, in a folder
    from new_folder."""
    d = d or new_folder()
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


def guard_problem(job: dict) -> str:
    """What to tell about expected_sim, given a job's status. Empty if there is nothing to tell."""
    if not job.get("expected_sim"):
        return ""
    text = _log(job["job_id"])
    if other := re.search(r"^MCP\|guard\|other\|(.*)$", text, re.M):
        return mask(f"port {job['port']} has '{other.group(1)}' open, not '{job['expected_sim']}'. The macro did not run.")
    if job["state"] != "running" and not re.search(r"^MCP\|guard\|ok$", text, re.M):
        return "the check of expected_sim did not finish, so the macro may have run on another simulation. See the output."
    return ""


async def run_macro(port: int, macro: str | Path, timeout_s: float, expected_sim: str | None = None,
                    builtin: bool = False, d: Path | None = None) -> dict:
    """Same, waiting for the end; on timeout only the batch client is killed."""
    job_id = await asyncio.to_thread(start_macro, port, macro, expected_sim, builtin, d)
    st = await wait(job_id, timeout_s)
    timed_out = st["state"] == "running"
    if timed_out:
        await asyncio.to_thread(cancel, job_id)
        st = await wait(job_id, 20)
    return {"job_id": job_id, "exit_code": st.get("exit_code"), "timed_out": timed_out,
            "output": await asyncio.to_thread(log_text, job_id),
            "guard_problem": await asyncio.to_thread(guard_problem, st)}


# ---- servers without a GUI ----------------------------------------------------------------------------
def free_port() -> int:
    ours = {j["port"] for j in listing("server", running=True)}  # also those that have not announced their port yet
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


def own_server(port: int) -> dict | None:
    """The job of the server on a port, if it was opened here: one that announced that port, else one asked to use it."""
    ours = [j for j in listing("server", running=True) if j["port"] == port]
    return min(ours, key=lambda j: "ready" not in j, default=None)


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
    return last if last and not saved_last(_log(last)) else None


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
        await asyncio.to_thread(cancel, job_id)
        return {"stopped": (await wait(job_id, 30))["state"] != "running", "how": "killed before it announced its port"}
    res = await run_macro(port, session.STOP_MACRO, 120, builtin=True)
    st = await wait(job_id, 60)
    how = "closed"
    if st["state"] == "running" and discard_changes:
        await asyncio.to_thread(cancel, job_id)
        st, how = await wait(job_id, 30), "killed: it did not answer"
    stopped = st["state"] != "running"
    return {"stopped": stopped, "how": how if stopped else "it did not answer", "macro_job": res["job_id"]}
