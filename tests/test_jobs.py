# starccm-mcp
# © 2026 RHerAle
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms under section 7 of the GPL apply: see NOTICE.
"""Background jobs and servers without a GUI, against a fake launcher that stands in for starccm+."""
import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from starccm_mcp import jobs, runner, server, session

KEY = "Qw3rTy7UiOp9AsDfGh2JkL"
FAKE = f'''
import json, pathlib, re, sys, time
args = sys.argv[1:]
print("ARGS", *args, flush=True)
if "-server" in args:
    sim = args[-1]
    print("starting with -podkey {KEY}", flush=True)
    if "nokey" in sim:
        print("PoD database message: -30001 FAILED_NO_PROJECT", flush=True)
        sys.exit(8)
    if "slow" not in sim:  # the host name is one that masking hides together with the port
        print("Server::start -host LICENSEPC:" + str(int(args[args.index("-port") + 1]) + ("taken" in sim)), flush=True)
    stop = pathlib.Path(sim + ".stop")
    while not stop.exists():
        time.sleep(0.1)
    sys.exit(0)
code = 0
for m in args[args.index("-batch") + 1].split(","):
    src = pathlib.Path(m).read_text(encoding="utf-8")
    print("Playing macro:", pathlib.Path(m).name, flush=True)
    while "SLEEP" in src:
        pathlib.Path(__file__).with_name("beat").touch()
        time.sleep(0.1)
    if "FAIL" in src:
        code = 1
    if "ANNOUNCE" in src:
        print("Server::start -host PC:50000", flush=True)
        time.sleep(1)
    if "StarccmMcpImage" in m:
        pathlib.Path(json.loads(re.search(r'new File\\((".*?")\\)', src).group(1))).write_bytes(b"\\x89PNG fake")
    if "StarccmMcpReports" in m:
        print(pathlib.Path(__file__).with_name("reports.txt").read_text(), flush=True)
    if "StarccmMcpStop" in m:
        target = pathlib.Path(pathlib.Path(__file__).with_name("open_sim").read_text())
        pathlib.Path(str(target) + ".stop").touch()
    if "StarccmMcpGuard" in m:
        if 'equals("does not compile")' in src:
            code = 1
            continue
        if 'equals("wing")' not in src:
            print("MCP|guard|other|wing", flush=True)
            sys.exit(1)
        print("MCP|guard|ok", flush=True)
    if "SAVE" in src:
        print("Saving: C:/cases/new.sim... complete (9.6MB in 0.28s).", flush=True)
    if "ITERATE" in src:
        print("     22049   7.890066e-06   8.745925e-06", flush=True)
    print("MCP|ran|" + pathlib.Path(m).stem, flush=True)
sys.exit(code)
'''
MACRO = "import star.common.*;\npublic class Mine extends StarMacro { public void execute() { /* %s */ } }"


@pytest.fixture
def home(tmp_path, monkeypatch):
    b = tmp_path / "ccm" / "star" / "bin"
    b.mkdir(parents=True)
    (b / "fake.py").write_text(FAKE, encoding="utf-8")
    if os.name == "nt":
        (b / "starccm+.bat").write_text(f'@"{sys.executable}" "%~dp0fake.py" %*\n')
    else:
        (b / "starccm+").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{b}/fake.py" "$@"\n')
        (b / "starccm+").chmod(0o755)
    monkeypatch.setenv("STARCCM_HOME", str(tmp_path / "ccm"))
    monkeypatch.setenv("STARCCM_MCP_JOBS", str(tmp_path / "my jobs"))
    monkeypatch.setattr(session, "list_sessions", lambda: [{"port": 47827, "clients": []}])
    yield tmp_path
    for j in jobs.listing(running=True):
        jobs.cancel(j["job_id"])
        asyncio.run(jobs.wait(j["job_id"], 10))


def kill_runner(job_id):
    """Only the process that watches the job, not the command."""
    if os.name != "nt":
        pytest.skip("the tools are only for Windows")
    find = (f"(Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | Where-Object {{ $_.CommandLine -like "
            f"'*runner.py*{job_id}*' }}).ProcessId")
    pids = subprocess.run(["powershell", "-NoProfile", "-Command", find], stdin=subprocess.DEVNULL, capture_output=True,
                          text=True).stdout.split()
    assert pids
    for pid in pids:
        subprocess.run(["taskkill", "/F", "/PID", pid], capture_output=True)


def open_sim(home, name, licence="readonly"):
    """Starts a fake server on home/<name>.sim and tells the fake client which one is open."""
    sim = home / f"{name}.sim"
    sim.write_text("")
    (home / "ccm" / "star" / "bin" / "open_sim").write_text(str(sim))
    return sim, asyncio.run(jobs.start_server(sim, licence, 1, 1 if "slow" in name else 20))


# ---- macros ------------------------------------------------------------------------------------------
def test_macro_never_autosaves_nor_closes_the_server(home):
    res = asyncio.run(jobs.run_macro(47827, MACRO % "", 20))
    assert res["exit_code"] == 0 and not res["timed_out"]
    assert "-noexit" in res["output"]
    assert [s for s in res["output"].splitlines() if s.startswith("MCP|")] == ["MCP|ran|Mine", "MCP|ran|StarccmMcpDetach"]


def test_failed_macro_is_reported(home):
    assert asyncio.run(jobs.run_macro(47827, MACRO % "FAIL", 20))["exit_code"] == 1


def test_timeout_kills_the_client_tree(home):
    res = asyncio.run(jobs.run_macro(47827, MACRO % "SLEEP", 4))
    assert res["timed_out"] and jobs.status(res["job_id"])["state"] == "cancelled"
    beat = home / "ccm" / "star" / "bin" / "beat"  # touched by the grandchild while it lives
    last = beat.stat().st_mtime_ns
    time.sleep(1)
    assert beat.stat().st_mtime_ns == last


def test_expected_sim_is_checked_on_the_server(home):
    run = lambda name: asyncio.run(server.starccm_run_macro(47827, source=MACRO % "", expected_sim=name))
    assert "ran|Mine" in run("wing")
    with pytest.raises(server.ToolError, match="has 'wing' open, not 'tail'. The macro did not run"):
        run("tail")
    with pytest.raises(server.ToolError, match="may have run on another simulation(?s:.)*ran.Mine"):
        run("does not compile")


@pytest.mark.parametrize("name, hint", [("tail", "The macro did not run"), ("does not compile", "may have run")])
def test_background_job_tells_about_expected_sim(home, name, hint):
    async def flow():
        res = await server.starccm_run_macro(47827, source=MACRO % "", expected_sim=name, background=True)
        return json.loads(await server.starccm_job_status(json.loads(res)["job_id"], wait_s=20))
    assert hint in asyncio.run(flow())["hint"]


def test_relative_macro_path(home, monkeypatch):
    (home / "Mine.java").write_text(MACRO % "")
    monkeypatch.chdir(home)
    assert "ran|Mine" in asyncio.run(server.starccm_run_macro(47827, macro_path="Mine.java"))


def test_no_output_when_none_is_asked(home):
    job = asyncio.run(jobs.run_macro(47827, MACRO % "", 20))["job_id"]
    assert "Playing" not in json.loads(asyncio.run(server.starccm_job_status(job, max_chars=0)))["output"]


def test_folders_that_are_not_jobs_are_ignored(home):
    for name, text in (("copy.of.job", "{}"), ("empty", ""), ("other", "{}")):
        (jobs.paths.jobs_dir() / name).mkdir()
        (jobs.paths.jobs_dir() / name / "job.json").write_text(text)
    assert jobs.listing() == []


def test_log_is_masked_across_lines(home):
    d = jobs.folder(asyncio.run(jobs.run_macro(47827, MACRO % "", 20))["job_id"])
    (d / "log.txt").write_text("License server:\nlic.example.org\n")
    assert "lic.example.org" not in jobs.log_text(d.name)
    (d / "log.txt").write_text("License server:\nMCP|guard|ok\nlicense:\nSaving: C:/a.sim... complete\n")
    assert not jobs.guard_problem({**jobs.status(d.name), "expected_sim": "wing"})
    (d / "job.json").write_text(json.dumps({**json.loads((d / "job.json").read_text()), "server": "srv"}))
    assert jobs.unsaved_macro({"job_id": "srv", "port": 47827}) is None
    (d / "log.txt").write_text("")
    (d / "runner_error.txt").write_text(f"-podkey {KEY}")
    assert KEY not in jobs.log_text(d.name)


def test_background_job_is_followed_and_cancelled(home):
    async def flow():
        job = json.loads(await server.starccm_run_macro(47827, source=MACRO % "SLEEP", background=True))["job_id"]
        await jobs.wait(job, 20, ready=lambda: "Playing macro" in jobs.log_text(job))
        running = json.loads(await server.starccm_job_status(job))
        return running, json.loads(await server.starccm_job_cancel(job))
    running, cancelled = asyncio.run(flow())
    assert running["state"] == "running" and "Playing macro: Mine.java" in running["output"]
    assert cancelled["state"] == "cancelled"


def test_job_without_heartbeat_is_lost(home):
    job = asyncio.run(jobs.run_macro(47827, MACRO % "", 20))["job_id"]
    d = jobs.folder(job)
    (d / "result.json").unlink()
    os.utime(d / "alive", (time.time() - 60,) * 2)
    assert jobs.status(job)["state"] == "lost"
    other = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    (d / "pid").write_text(f"{other.pid} 1000000000.0")  # Windows gave the id to another process
    state = jobs.status(job)["state"]
    other.kill()
    assert state == "lost"
    for text in ("", "12", "x y", f"{2**40} 1.0", "-1 None"):
        (d / "pid").write_text(text)
        assert jobs.status(job)["state"] == "lost"


def test_listing_is_newest_first_whatever_the_folder_names(home):
    for name, started in (("20261216-190000-aaaaa", 1000), ("20261216-180800-bbbbb", 2000)):
        d = jobs.paths.jobs_dir() / name
        d.mkdir()
        (d / "job.json").write_text(json.dumps({"kind": "macro", "started": started, "command": [], "port": 47827}))
    assert [j["job_id"][-5:] for j in jobs.listing()] == ["bbbbb", "aaaaa"]


def test_an_unwatched_macro_can_be_cancelled(home, monkeypatch):
    monkeypatch.setattr(jobs, "LOST_AFTER_S", 1)
    job = jobs.start_macro(47827, MACRO % "SLEEP")
    asyncio.run(jobs.wait(job, 20, ready=lambda: "Playing macro" in jobs.log_text(job)))
    kill_runner(job)
    time.sleep(1.5)
    assert jobs.status(job)["state"] == "running" and jobs.status(job)["unwatched"]
    jobs.cancel(job)
    assert asyncio.run(jobs.wait(job, 10))["state"] == "lost"


def test_a_job_can_be_cancelled_right_after_its_runner_dies(home):
    """Before the lack of reports shows that it died."""
    job = jobs.start_macro(47827, MACRO % "SLEEP")
    asyncio.run(jobs.wait(job, 20, ready=lambda: "Playing macro" in jobs.log_text(job)))
    kill_runner(job)
    assert jobs.command_pid(jobs.folder(job))
    jobs.cancel(job)
    time.sleep(1)
    assert jobs.command_pid(jobs.folder(job)) is None


@pytest.mark.skipif(os.name != "nt", reason="start times are read only on Windows")
def test_the_runner_tries_again_to_read_the_start_time(home, monkeypatch):
    d = jobs.new_folder()
    (d / "job.json").write_text(json.dumps({"kind": "macro", "started": time.time(), "port": 47827,
                                            "command": [sys.executable, "-c", "import time; time.sleep(2)"]}))
    answers = iter([None, 12.5])
    monkeypatch.setattr(runner, "process_started", lambda pid: next(answers))
    runner.main(str(d))
    assert (d / "pid").read_text().endswith(" 12.5")


# ---- cleaning ----------------------------------------------------------------------------------------
def age(job_id, days):
    d = jobs.paths.jobs_dir() / job_id
    for f in [*d.iterdir(), d]:
        os.utime(f, (time.time() - days * 86400,) * 2)


def test_clean_deletes_old_jobs_and_keeps_the_rest(home):
    run = lambda: asyncio.run(jobs.run_macro(47827, MACRO % "", 20))["job_id"]
    old, recent, with_file = run(), run(), run()
    (jobs.folder(with_file) / "results.csv").write_text("written by the macro")
    image = jobs.new_folder()
    (image / "image.png").write_bytes(b"x")
    (jobs.paths.jobs_dir() / "mine").mkdir()
    for j in (old, with_file, image.name, "mine"):
        age(j, 40)
    res = json.loads(asyncio.run(server.starccm_job_clean()))
    left = {d.name for d in jobs.paths.jobs_dir().iterdir()}
    assert res["deleted"] == 2 and left == {recent, with_file, "mine"}
    assert res["kept"]["recent"] == 1 and with_file in res["kept"]["with_other_files"][0]
    jobs.new_folder()  # a job being prepared
    assert jobs.clean(0)["deleted"] == 0


@pytest.mark.skipif(os.name != "nt", reason="an open file can be deleted elsewhere")
def test_clean_can_try_again_a_folder_with_a_file_in_use(home):
    job = asyncio.run(jobs.run_macro(47827, MACRO % "", 20))["job_id"]
    age(job, 40)
    with (jobs.folder(job) / "log.txt").open():
        assert len(jobs.clean(30)["kept"]["could_not_delete"]) == 1
        assert [j["job_id"] for j in jobs.listing()] == [job]
    assert jobs.clean(30)["deleted"] == 1


def test_clean_goes_on_when_a_folder_disappears(home, monkeypatch):
    """Another session can clean at the same time."""
    for _ in range(2):
        age(asyncio.run(jobs.run_macro(47827, MACRO % "", 20))["job_id"], 40)
    unlink, gone = Path.unlink, []

    def vanish(f, *args, **kw):
        if not gone:
            gone.append(f.parent)
            shutil.rmtree(f.parent)
        unlink(f, *args, **kw)

    monkeypatch.setattr(Path, "unlink", vanish)
    res = jobs.clean(30)
    assert res["deleted"] == 1 and res["kept"]["could_not_delete"] == [str(gone[0])]


def test_clean_keeps_what_the_stop_check_reads(home):
    _, st = open_sim(home, "wing", "power")
    macro = asyncio.run(jobs.run_macro(st["port"], MACRO % "", 20))["job_id"]
    age(macro, 40)
    assert jobs.clean(30)["deleted"] == 0
    assert not asyncio.run(jobs.stop_server(st["port"], False))["stopped"]


@pytest.mark.parametrize("job_id", ["", "..", "../x", "nope", "a/b"])
def test_unknown_job_ids_are_refused(home, job_id):
    with pytest.raises(ValueError):
        jobs.folder(job_id)


def test_image_reaches_the_client(home):
    """Through the protocol layer, where a result that is not JSON failed."""
    res = asyncio.run(server.mcp.call_tool("starccm_image", {"port": 47827, "name": "Scalar Scene 1"}))
    kinds = [c.type for c in getattr(res, "content", res)]
    assert kinds == ["text", "image"]
    assert (jobs.folder(jobs.listing()[0]["job_id"]) / "image.png").is_file() and len(jobs.listing()) == 1


REPORTS = """MCP|simulation|wing
MCP|iteration|500
MCP|read_only|{read_only}
MCP|wanted|0
MCP|report|CL
MCP|class|ForceCoefficientReport
MCP|units|
{value}MCP|monitor|CL Monitor
MCP|samples|50
MCP|last_iteration|490
MCP|last_value|0.41
MCP|other|Tip | angle
MCP|done|ok"""


@pytest.mark.parametrize("read_only, value, expected", [
    ("true", "", None), ("false", "MCP|value|0.42\n", 0.42), ("false", "MCP|value|NaN\n", "NaN")])
def test_reports_reach_the_client(home, read_only, value, expected):
    (home / "ccm" / "star" / "bin" / "reports.txt").write_text(REPORTS.format(read_only=read_only, value=value))
    out = json.loads(asyncio.run(server.starccm_session_reports(47827, ["cl", "Drag"])))
    assert (out["iteration"], out["read_only"]) == (500, read_only == "true")
    assert out["reports"] == [{"name": "CL", "value": expected, "class": "ForceCoefficientReport", "units": "",
                               "monitors": [{"name": "CL Monitor", "samples": 50, "last_iteration": 490, "last_value": 0.41}]}]
    assert out["not_found"] == {"names": ["Drag"], "other_reports": ["Tip | angle"]}


def test_a_report_with_a_masked_name_is_found(home):
    name = "LiftCoefficientAlpha04"
    (home / "ccm" / "star" / "bin" / "reports.txt").write_text(
        REPORTS.format(read_only="false", value="").replace("report|CL", f"report|{name}"))
    out = json.loads(asyncio.run(server.starccm_session_reports(47827, [name])))
    assert out["reports"][0]["name"] == "<masked-token>" and "not_found" not in out


def test_reports_cut_short_are_an_error(home):
    (home / "ccm" / "star" / "bin" / "reports.txt").write_text(REPORTS.format(read_only="false", value="").replace("MCP|done|ok", ""))
    with pytest.raises(server.ToolError, match="did not finish"):
        asyncio.run(server.starccm_session_reports(47827))


@pytest.mark.parametrize("command, expected", [
    ("StepSimulation", "the solver is iterating: wait until it stops"), ("Mesh", "busy .Mesh.: wait until it ends")])
@pytest.mark.parametrize("ask", [server.starccm_session_reports, server.starccm_session_info,
                                 lambda port: server.starccm_image(port, "Mesh Scene 1")])
def test_a_busy_server_says_to_wait(home, monkeypatch, ask, command, expected):
    async def run_macro(*args, **kwargs):
        return {"timed_out": False, "output": f"error: The Server is currently busy executing {command} and cannot "
                                              "execute the command: RestoreState\n   error: Server Error"}
    monkeypatch.setattr(server.jobs, "run_macro", run_macro)
    with pytest.raises(server.ToolError, match=expected):
        asyncio.run(ask(47827))


def test_report_names_cannot_inject_java():
    src = session.reports_macro(['CL"}; System.exit(0); String[] x = {"', "α\\"])
    assert '"CL\\"}; System.exit(0); String[] x = {\\"", "\\u03b1\\\\"' in src
    assert session.check_macro(src) == []


# ---- servers -----------------------------------------------------------------------------------------
def test_server_starts_hides_the_key_and_stops(home):
    sim, st = open_sim(home, "a wing")
    assert st["state"] == "ready" and st["port"] in session.PORT_RANGE
    log = jobs.log_text(st["job_id"])
    assert "-readonly" in log and str(sim) in log and KEY not in log
    assert jobs.own_server(st["port"])["job_id"] == st["job_id"]
    assert asyncio.run(jobs.stop_server(st["port"], False))["stopped"]
    assert jobs.own_server(st["port"]) is None


def test_the_port_is_the_one_the_server_announces(home):
    _, st = open_sim(home, "taken")
    asked = json.loads((jobs.folder(st["job_id"]) / "job.json").read_text())["port"]
    assert st["state"] == "ready" and st["port"] == asked + 1
    with pytest.raises(ValueError, match="No server started"):  # whoever is there, it is not ours
        asyncio.run(jobs.stop_server(asked, True))
    assert asyncio.run(jobs.stop_server(st["port"], False))["stopped"]


def test_servers_started_together_ask_for_different_ports(home):
    async def flow():
        return await asyncio.gather(*(jobs.start_server(home / "slow.sim", "readonly", 1, 0) for _ in range(3)))
    assert len({st["port"] for st in asyncio.run(flow())}) == 3


@pytest.mark.parametrize("name", ["wing", "slow"])
def test_a_server_whose_runner_died_can_be_closed(home, monkeypatch, name):
    """Also when it died before the server announced its port (slow)."""
    monkeypatch.setattr(jobs, "LOST_AFTER_S", 1)
    sim, st = open_sim(home, name, "power")
    kill_runner(st["job_id"])
    time.sleep(1.5)
    assert jobs.own_server(st["port"])["unwatched"]
    res = asyncio.run(jobs.stop_server(st["port"], False))
    assert res["stopped"] and jobs.command_pid(jobs.folder(st["job_id"])) is None
    assert Path(f"{sim}.stop").exists() == (name == "wing")  # a macro closes it only if its port is known


def test_the_log_line_of_a_server_means_nothing_in_a_macro(home):
    job = asyncio.run(jobs.run_macro(47827, MACRO % "ANNOUNCE", 20))["job_id"]
    assert jobs.status(job)["port"] == 47827 and "Server::start" in jobs._log(job)


def test_another_server_on_the_port_of_one_that_loads(home, monkeypatch):
    """Like a window that takes the port while ours loads a big file and ends up on another port."""
    _, st = open_sim(home, "slow", "power")
    monkeypatch.setattr(session, "list_sessions", lambda: [{"port": st["port"], "clients": []}])
    assert "started_by_mcp" not in asyncio.run(server.starccm_session_list())
    asyncio.run(jobs.run_macro(st["port"], MACRO % "", 20))
    (jobs.folder(st["job_id"]) / "port").write_text(str(st["port"] + 1))
    assert jobs.unsaved_macro(jobs.status(st["job_id"])) is None


@pytest.mark.skipif(os.name != "nt", reason="cmd.exe")
def test_paths_that_cmd_would_expand_are_refused(home, monkeypatch):
    monkeypatch.setenv("REVDUMMY", "expanded")
    (home / "%REVDUMMY%.sim").write_text("")
    with pytest.raises(ValueError, match="cmd.exe"):
        asyncio.run(jobs.start_server(home / "%REVDUMMY%.sim", "readonly", 1, 5))


def test_missing_key_is_explained(home):
    _, st = open_sim(home, "nokey")
    assert st["state"] == "failed" and st["exit_code"] == 8 and "LM_PROJECT" in st["hint"]


@pytest.mark.parametrize("last", ["", "SAVE ITERATE"])
def test_unsaved_changes_are_not_lost_by_default(home, last):
    _, st = open_sim(home, "wing", "power")
    stop = lambda discard: asyncio.run(jobs.stop_server(st["port"], discard))
    asyncio.run(jobs.run_macro(st["port"], MACRO % "SAVE", 20))
    job = asyncio.run(jobs.run_macro(st["port"], MACRO % last, 20))["job_id"]
    res = stop(False)
    assert not res["stopped"] and job in res["reason"]
    assert stop(True)["stopped"]


@pytest.mark.parametrize("builtin, body", [(True, ""), (False, "SAVE")])
def test_nothing_to_save_closes_without_asking(home, builtin, body):
    _, st = open_sim(home, "wing", "power")
    asyncio.run(jobs.run_macro(st["port"], MACRO % body, 20, builtin=builtin))
    assert asyncio.run(jobs.stop_server(st["port"], False))["stopped"]


@pytest.mark.skipif(os.name != "nt", reason="sessions are only listed on Windows")
def test_a_connected_window_keeps_the_server_open(home, monkeypatch):
    _, st = open_sim(home, "wing")
    monkeypatch.setattr(session, "list_sessions", lambda: [{"port": st["port"], "clients": [{"pid": 1}]}])
    with pytest.raises(server.ToolError, match="connected"):
        asyncio.run(server.starccm_server_stop(st["port"]))
    assert jobs.own_server(st["port"])


def test_saved_last():
    save = "Saving: C:/cases/a.sim... complete (9.6MB in 0.28s).\n"
    assert jobs.saved_last(save + "MCP|done\n\nPlaying macro: X.java\n")
    assert not jobs.saved_last(save + "  22050  1e-5\n") and not jobs.saved_last("")
    t = time.perf_counter()
    assert not jobs.saved_last(save + "\n" * 50_000 + "x")
    assert time.perf_counter() - t < 2


def test_a_loading_server_with_unsaved_work_is_kept(home):
    _, st = open_sim(home, "slow", "power")
    asyncio.run(jobs.run_macro(st["port"], MACRO % "", 20))
    assert not asyncio.run(jobs.stop_server(st["port"], False))["stopped"]


def test_a_loading_server_can_be_stopped(home):
    sim = home / "slow.sim"
    sim.write_text("")
    st = asyncio.run(jobs.start_server(sim, "power", 4, 1))
    assert st["state"] == "loading"
    assert "-power -np 4" in jobs.log_text(st["job_id"])
    assert asyncio.run(jobs.stop_server(st["port"], False))["stopped"]


def test_servers_of_the_user_are_never_closed(home):
    with pytest.raises(ValueError, match="No server started by starccm_server_start"):
        asyncio.run(jobs.stop_server(47827, True))


def test_server_start_checks_the_path(home):
    with pytest.raises(server.ToolError, match="existing .sim"):
        asyncio.run(server.starccm_server_start("wing.sim"))


# ---- built-in macros ---------------------------------------------------------------------------------
def test_names_cannot_inject_java():
    evil = '"); System.exit(0); //\\'
    for src in (session.guard_macro(evil), session.image_macro(evil, Path("x.png"), 10, 10)):
        assert "System" not in session._code(src)


def test_image_macro_does_not_replace_inside_the_name():
    src = session.image_macro("WIDTH of PNG", Path("a.png"), 640, 480)
    assert '"WIDTH of PNG"' in src and "640, 480" in src


@pytest.mark.parametrize("call", ['sim.loadState("x.sim");', 'sim.loadStateReadOnly("x.sim");'])
def test_loading_another_simulation_needs_permission(call):
    src = f"public class M extends StarMacro {{ public void execute() {{ {call} }} }}"
    assert session.check_macro(src) and not session.check_macro(src, allow_risky=True)
