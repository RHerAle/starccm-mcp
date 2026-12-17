# starccm-mcp
# © 2026 RHerAle
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms under section 7 of the GPL apply: see NOTICE.
"""MCP server for Simcenter STAR-CCM+.

Five groups of tools:
- starccm_sim_*      read a .sim file directly, or compare two (no STAR-CCM+, no licence, read-only)
- starccm_log_*      read solver output logs
- starccm_docs_* / starccm_api_lookup   search the user guide and Java API reference of the local install
- starccm_session_* / starccm_run_macro / starccm_image  talk to a running STAR-CCM+ server
- starccm_server_* / starccm_job_*  open and close servers without a GUI, and follow background work
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from . import compare, docs, jobs, logs, paths, session, simfile

mcp = MCPServer("starccm_mcp", instructions=(
    "Tools for Simcenter STAR-CCM+. starccm_sim_* read .sim files without a licence, and starccm_sim_compare says "
    "what changes between two; starccm_log_* read solver logs; starccm_docs_* and starccm_api_lookup search the local "
    "documentation; starccm_session_*, starccm_run_macro and starccm_image act on a running simulation, with or "
    "without a GUI. starccm_server_start opens a .sim without a GUI, so no screen control is needed; ask the user "
    "before opening one with a licence. starccm_session_reports gives the values of the reports without a macro. "
    "Before any macro: run starccm_session_info, check every API call with starccm_api_lookup, and ask the user "
    "before setting allow_risky. For anything longer than a few minutes use background=True and starccm_job_status."))


def _ro(title: str) -> ToolAnnotations:
    return ToolAnnotations(title=title, read_only_hint=True, destructive_hint=False, idempotent_hint=True,
                           open_world_hint=False)

SimPath = Annotated[str, Field(description="Absolute path of a .sim file, e.g. C:\\cases\\wing.sim", min_length=4)]


def _json(data: Any) -> str:
    return json.dumps(data, indent=1, ensure_ascii=False, default=str)


def _error(e: Exception) -> str:
    """Message for a failed tool call; raised as ToolError so the client sees is_error=True."""
    if isinstance(e, ToolError):
        return str(e)
    hints = {FileNotFoundError: "Check the path; use an absolute path."}
    hint = next((h for t, h in hints.items() if isinstance(e, t)), "")
    msg = e.args[0] if isinstance(e, KeyError) and e.args else e
    return f"Error: {msg}" + (f" {hint}" if hint else "")


async def _sim(path: str) -> simfile.SimFile:
    return await asyncio.to_thread(simfile.open_sim, path)


class _Labels:
    """Names of the options that a .sim stores as indices, from the local API reference. Each class is read once."""

    def __init__(self) -> None:
        self.known: dict[str, dict[int, str] | None] = {}

    async def __call__(self, option: str, i: Any) -> str:
        if option not in self.known:
            self.known[option] = await asyncio.to_thread(docs.option_names, option)
        return (self.known[option] or {}).get(i, f"index {i}") if isinstance(i, int) else f"index {i}"


# ---- .sim files -------------------------------------------------------------------------------------
@mcp.tool(name="starccm_sim_overview", annotations=_ro("Overview of a .sim file"))
async def starccm_sim_overview(
    path: SimPath,
    history: Annotated[int, Field(description="How many entries of the save history to include", ge=0, le=50)] = 5,
) -> str:
    """Summary of a STAR-CCM+ .sim file read directly from disk, without STAR-CCM+ or a licence.

    Returns JSON with: STAR-CCM+ version that saved it, current iteration, volume mesh size (cells, faces,
    vertices), regions, number of boundaries, physics continua with their models, global parameters,
    reports, monitors, mesh operations, scenes, stopping criteria (used/satisfied and the limits of the type in
    use) and the last save-history entries. Start here, then use starccm_sim_parameters, starccm_sim_boundaries,
    starccm_sim_monitors or starccm_sim_object for details. The file is never modified.
    """
    try:
        sim = await _sim(path)
        return _json(simfile.overview(sim, history))
    except Exception as e:
        raise ToolError(_error(e)) from e


@mcp.tool(name="starccm_sim_parameters", annotations=_ro("Global parameters of a .sim"))
async def starccm_sim_parameters(path: SimPath) -> str:
    """Global parameters (Tools > Parameters) of a .sim file: name, definition, stored value and units.

    Note: the stored value of an expression is the last one STAR-CCM+ evaluated; after an edit that was not
    re-evaluated it can be stale. The definition is always the current one.
    """
    try:
        return _json(simfile.parameters(await _sim(path)))
    except Exception as e:
        raise ToolError(_error(e)) from e


@mcp.tool(name="starccm_sim_boundaries", annotations=_ro("Boundaries and their conditions"))
async def starccm_sim_boundaries(
    path: SimPath,
    region: Annotated[str | None, Field(description="Only boundaries of this region (case-insensitive)")] = None,
    name: Annotated[str | None, Field(description="Only the boundary with this name (case-insensitive)")] = None,
) -> str:
    """Boundary types and physics values of every boundary in a .sim file.

    For each boundary: region, name, type (e.g. FreeStreamBoundary, WallBoundary, StagnationBoundary),
    selected options and the active values with method, definition, value and units (e.g. Mach number
    '${Minlet}' = 0.8). Options are stored as indices (options_selected_index). When the local Java API
    reference is available, `options` also gives a label: the <Option>.Type constant whose int constant on
    <Option> equals the index (WallThermalOption.ADIABATIC = 2). Indices without such a constant stay 'index N'.
    """
    try:
        sim = await _sim(path)
        out = simfile.boundaries(sim, region, name)
        label = _Labels()
        for b in out:
            b["options"] = {opt: await label(opt, i) for opt, i in b["options_selected_index"].items()}
        return _json(out) if out else "No boundaries matched. Use starccm_sim_overview to see region names."
    except Exception as e:
        raise ToolError(_error(e)) from e


@mcp.tool(name="starccm_sim_monitors", annotations=_ro("Monitors and their history"))
async def starccm_sim_monitors(
    path: SimPath,
    name: Annotated[str | None, Field(description="Monitor name (e.g. 'CD Monitor', 'Continuity'). "
                                                  "Omit to list all monitors.")] = None,
    last: Annotated[int, Field(description="Number of most recent samples to return", ge=1, le=5000)] = 20,
    stride: Annotated[int, Field(description="Take every n-th sample (the last one is always included)", ge=1)] = 1,
) -> str:
    """Residual and report monitors stored in a .sim file.

    Without `name`: list of monitors with class, linked report, current value and number of stored samples.
    With `name`: the stored history (x = iteration or time) for the last `last` samples.
    Use it to check convergence or read the final value of a force coefficient without opening STAR-CCM+.

    Values stored in the .sim are raw (`current_value_raw`, `y_raw`). With automatic normalization, the
    Residuals plot in STAR-CCM+ shows them divided by `normalization_factor`: those are
    `current_value_normalized` and `y_normalized`, the values to compare with the plot. They are null when
    the factor is not set yet, when normalization is 'off', or when it is 'manual' (labelled, not applied).
    """
    try:
        sim = await _sim(path)
        if not name:
            return _json(simfile.monitors(sim))
        return _json(await asyncio.to_thread(simfile.monitor_series, sim, name, last, stride))
    except Exception as e:
        raise ToolError(_error(e)) from e


@mcp.tool(name="starccm_sim_find", annotations=_ro("Search objects in a .sim"))
async def starccm_sim_find(
    path: SimPath,
    pattern: Annotated[str, Field(description="Regular expression, case-insensitive (e.g. '^CD$', 'Report$')", min_length=1)],
    where: Annotated[Literal["name", "class", "text"], Field(
        description="Match against the object name, its class, or the whole raw record")] = "name",
    limit: Annotated[int, Field(ge=1, le=200)] = 30,
    offset: Annotated[int, Field(ge=0)] = 0,
) -> str:
    """Finds objects in a .sim file by name, class or raw text. Returns record numbers for starccm_sim_object."""
    try:
        return _json(simfile.find(await _sim(path), pattern, where, limit, offset))
    except Exception as e:
        raise ToolError(_error(e)) from e


@mcp.tool(name="starccm_sim_object", annotations=_ro("Settings of one object in a .sim"))
async def starccm_sim_object(
    path: SimPath,
    record: Annotated[int | None, Field(description="Record number from starccm_sim_find")] = None,
    name: Annotated[str | None, Field(description="Exact object name, used if record is not given (e.g. 'CD')")] = None,
    depth: Annotated[int, Field(description="How many levels of referenced objects to expand", ge=0, le=4)] = 1,
) -> str:
    """All settings of one object (report, mesh operation, physics model, solver, criterion...).

    References are resolved: quantities show value, units and definition; options show the selected index;
    other objects show their name and class, expanded to `depth` levels.
    """
    try:
        sim = await _sim(path)
        if record is None:
            if not name:
                raise ToolError("Error: give `record` or `name`.")
            hits = [r for r in sim.ids(*sim.by_class) if sim.rec(r).get("PresentationName") == name]
            if not hits:
                raise ToolError(f"Error: no object named {name!r}. Try starccm_sim_find with where='name'.")
            if len(hits) > 1:
                return _json({"ambiguous": [{"record": r, "class": sim.cls(r)} for r in hits[:30]]})
            record = hits[0]
        d = sim.rec(record)
        if not d:
            raise ToolError(f"Error: record {record} does not exist or could not be parsed.")
        return _json({"record": record, "class": sim.cls(record), "name": d.get("PresentationName"),
                      "settings": sim.settings(record, depth)})
    except Exception as e:
        raise ToolError(_error(e)) from e


@mcp.tool(name="starccm_sim_compare", annotations=_ro("Compare the setup of two .sim"))
async def starccm_sim_compare(
    path_a: SimPath,
    path_b: SimPath,
    pattern: Annotated[str | None, Field(description="Only the rows whose object path or setting match this regular "
                                                     "expression, case-insensitive (e.g. 'RegionManager', 'Solver')")] = None,
    show_all: Annotated[bool, Field(description="Also what not_shown counts: results, scenes, numbering...")] = False,
    limit: Annotated[int, Field(description="Rows of each list", ge=1, le=1000)] = 60,
    offset: Annotated[int, Field(description="Rows of each list to skip, when has_more is true", ge=0)] = 0,
) -> str:
    """What changes between two .sim files: parameters, physics models, boundary conditions, mesh settings, solvers,
    stopping criteria, reports... It reads both from disk, without STAR-CCM+ or a licence, and modifies neither.

    Objects are paired by name, from the simulation down, so one that was renamed appears in both only_in lists.
    - changed: settings with another value, with value, units and expression. Of a list of names, only those that differ.
    - recalculated: the expression and the units are the same and the stored value is not, because something it depends on
      changed or because one file did not evaluate it again.
    - only_in_a, only_in_b: objects that the other file lacks, with how many objects they hold.
    - not_shown: differences left out, counted by reason: results, scenes and plots, mesh, numbering and others.
    Objects whose chain of parents does not reach the simulation are compared inside the one that uses them, two levels
    deep. In them, run state and numbering are not counted and only come with show_all.
    Options are stored as indices; `a_option` and `b_option` name them when the local Java API reference does.
    """
    try:
        a, b = await _sim(path_a), await _sim(path_b)
        out = await asyncio.to_thread(compare.compare, a, b, pattern, show_all, limit, offset)
        label = _Labels()
        for row in out["changed"]:
            if row["setting"] == "Selected":
                row["a_option"], row["b_option"] = await label(row["class"], row["a"]), await label(row["class"], row["b"])
        return _json(out)
    except Exception as e:
        raise ToolError(_error(e)) from e


# ---- logs -------------------------------------------------------------------------------------------
LogPath = Annotated[str | None, Field(description="Path of a log file. Omit to use the desktop client's messages.log.")]


@mcp.tool(name="starccm_log_summary", annotations=_ro("Summary of a solver log"))
async def starccm_log_summary(
    path: LogPath = None,
    last_rows: Annotated[int, Field(description="Iteration rows to return from the end", ge=1, le=500)] = 10,
) -> str:
    """Parses a STAR-CCM+ output log: iteration table and solver events.

    Returns the column names, the first and last iteration rows, grouped events with counts and the first and
    last iteration where they happened (AMG divergence, reversed flow, limited cells, errors, warnings,
    stopping criteria, saves) and the last lines of text. Licence keys and servers are masked.
    """
    try:
        p = Path(path) if path else paths.default_log()
        text = await asyncio.to_thread(logs.read_text, p)
        return _json({"file": str(p), **logs.summarize(text, last_rows)})
    except Exception as e:
        raise ToolError(_error(e)) from e


@mcp.tool(name="starccm_log_tail", annotations=_ro("Tail of a log"))
async def starccm_log_tail(
    path: LogPath = None,
    lines: Annotated[int, Field(ge=1, le=2000)] = 100,
    grep: Annotated[str | None, Field(description="Keep only lines matching this regular expression")] = None,
) -> str:
    """Last lines of a STAR-CCM+ log, optionally filtered. Licence keys and servers are masked."""
    try:
        p = Path(path) if path else paths.default_log()
        text = await asyncio.to_thread(logs.read_text, p)
        return logs.tail(text, lines, grep) or "(no matching lines)"
    except Exception as e:
        raise ToolError(_error(e)) from e


# ---- documentation ----------------------------------------------------------------------------------
@mcp.tool(name="starccm_docs_search", annotations=_ro("Search the STAR-CCM+ user guide"))
async def starccm_docs_search(
    query: Annotated[str, Field(description="Words to look for, e.g. 'free stream reference pressure'", min_length=2)],
    limit: Annotated[int, Field(ge=1, le=50)] = 10,
    regex: Annotated[bool, Field(description="Treat query as one regular expression")] = False,
) -> str:
    """Searches the HTML user guide installed with STAR-CCM+ (built into a local index on first use, a few
    seconds). Returns page ids, titles and a snippet; read a page with starccm_docs_page. When no page has every
    word, it returns the pages that have the most, each with the words it lacks in `missing`."""
    try:
        return _json(await asyncio.to_thread(docs.search_manual, query, limit, regex))
    except Exception as e:
        raise ToolError(_error(e)) from e


@mcp.tool(name="starccm_docs_page", annotations=_ro("Read a user-guide page"))
async def starccm_docs_page(
    page_id: Annotated[str, Field(description="Page id from starccm_docs_search, e.g. GUID-997C51B2-E245-4D2D-87A9-4CDEAA8D90AE")],
    start: Annotated[str | None, Field(description="Start at the first occurrence of this text")] = None,
    offset: Annotated[int, Field(ge=0)] = 0,
    max_chars: Annotated[int, Field(ge=200, le=30000)] = 6000,
) -> str:
    """Plain text of one page of the local user guide, paginated with offset/max_chars."""
    try:
        return _json(await asyncio.to_thread(docs.read_page, page_id, start, offset, max_chars))
    except Exception as e:
        raise ToolError(_error(e)) from e


@mcp.tool(name="starccm_api_lookup", annotations=_ro("Look up the STAR-CCM+ Java API"))
async def starccm_api_lookup(
    name: Annotated[str, Field(description="'Class', 'Class.method' or 'Outer.Inner', e.g. 'RegionManager.getRegions', "
                                           "'FlowDirectionOption.Type'")],
    contains: Annotated[str | None, Field(description="With a bare class: only members whose signature contains this")] = None,
    limit: Annotated[int, Field(ge=1, le=200)] = 40,
) -> str:
    """Checks a class or method against the local Java API reference before writing a macro: package,
    inheritance, exact signatures (following inherited methods to the class that declares them), or a list
    of similar class names when the name is wrong."""
    try:
        return _json(await asyncio.to_thread(docs.api_lookup, name, contains, limit))
    except Exception as e:
        raise ToolError(_error(e)) from e


# ---- live sessions ----------------------------------------------------------------------------------
@mcp.tool(name="starccm_session_list", annotations=_ro("List running STAR-CCM+ servers"))
async def starccm_session_list() -> str:
    """Running STAR-CCM+ servers on this machine (Windows): port, server process, start time, connected
    clients and, when a GUI is connected, the simulation name from its window title (a window with several
    simulations shows only one name). Servers opened by starccm_server_start carry their job and .sim path in
    `started_by_mcp` once they have announced their port. Licence data is never returned."""
    try:
        data = await asyncio.to_thread(session.list_sessions)
        for s in data:
            job = await asyncio.to_thread(jobs.own_server, s["port"])
            if job and "ready" in job:  # while ours loads, another server may hold the port it asked for
                s["started_by_mcp"] = {k: job[k] for k in ("job_id", "sim_path", "licence")}
        return _json(data) if data else "No STAR-CCM+ server is listening on ports 47827-47999."
    except Exception as e:
        raise ToolError(_error(e)) from e


async def _check_port(port: int) -> None:
    sessions = await asyncio.to_thread(session.list_sessions)
    if not any(s["port"] == port for s in sessions):
        raise ToolError(f"Error: No STAR-CCM+ server on port {port}. Running: {[s['port'] for s in sessions]}")


def _check_busy(output: str) -> None:
    """STAR-CCM+ refuses any macro while it runs a command, such as StepSimulation."""
    m = re.search(r"The Server is currently busy executing (\w+)", output)
    if m:
        raise ToolError("Error: the solver is iterating: wait until it stops and ask again." if m[1] == "StepSimulation" else
                        f"Error: the server is busy ({m[1]}): wait until it ends and ask again.")


@mcp.tool(name="starccm_session_info", annotations=_ro("Inspect a running simulation"))
async def starccm_session_info(
    port: Annotated[int, Field(description="Server port from starccm_session_list", ge=1024, le=65535)],
    timeout_s: Annotated[int, Field(ge=30, le=600)] = 180,
) -> str:
    """Runs a built-in read-only macro on the server at localhost:<port> and returns the simulation name and
    path, workers, current iteration, regions and boundaries with types, continua and models, global
    parameters (definition, value, units), reports, monitors, scenes, plots and whether it is read-only. It takes
    some seconds because a batch client has to start. Use it to confirm which simulation is open before running any other macro."""
    try:
        await _check_port(port)
        res = await jobs.run_macro(port, session.INFO_MACRO, timeout_s, builtin=True)
        trimmed = session.trim_output(res["output"], 4000)
        info = session.parse_info(trimmed["tagged_lines"])
        if info.get("done") != "ok":
            _check_busy(res["output"])
            raise ToolError(_json({"error": "the info macro did not finish", "timed_out": res["timed_out"],
                                   "errors": trimmed["errors"], "output_tail": trimmed["output"]}))
        return _json(info)
    except Exception as e:
        raise ToolError(_error(e)) from e


@mcp.tool(name="starccm_session_reports", annotations=_ro("Values of the reports"))
async def starccm_session_reports(
    port: Annotated[int, Field(description="Server port from starccm_session_list", ge=1024, le=65535)],
    names: Annotated[list[str] | None, Field(description="Only these reports (case-insensitive). Omit for all; a report "
                                                         "over a large mesh can take long")] = None,
    timeout_s: Annotated[int, Field(ge=30, le=1800)] = 300,
) -> str:
    """Values of the reports of a running simulation, in the units of each report, without writing a macro.

    `value` is the report computed now. STAR-CCM+ refuses to compute reports on a read-only server: there it is null
    and `monitors` has the answer, because each monitor of the report keeps its samples. `last_value` is the last one,
    taken at `last_iteration`; a monitor that does not update every iteration can be behind `iteration`. A normalized
    monitor gives `last_normalized` instead, which is not the value of the report.
    """
    try:
        await _check_port(port)
        res = await jobs.run_macro(port, session.reports_macro(names or []), timeout_s, builtin=True)
        trimmed = session.trim_output(res["output"], 4000)
        out = session.parse_reports(trimmed["tagged_lines"])
        if out.pop("done", None) != "ok":
            _check_busy(res["output"])
            raise ToolError(_json({"error": "the reports macro did not finish", "timed_out": res["timed_out"], **out,
                                   "errors": trimmed["errors"], "output_tail": trimmed["output"]}))
        others, found = out.pop("others"), out.pop("wanted")
        missing = [n for i, n in enumerate(names or []) if i not in found]
        if missing:
            out["not_found"] = {"names": missing, "other_reports": others}
        return _json(out)
    except Exception as e:
        raise ToolError(_error(e)) from e


@mcp.tool(name="starccm_run_macro", annotations=ToolAnnotations(
    title="Run a Java macro on a running simulation", read_only_hint=False, destructive_hint=True,
    idempotent_hint=False, open_world_hint=False))
async def starccm_run_macro(
    port: Annotated[int, Field(description="Server port from starccm_session_list", ge=1024, le=65535)],
    source: Annotated[str | None, Field(description="Full Java source of the macro: a public class extending "
                                                    "StarMacro, with execute()")] = None,
    macro_path: Annotated[str | None, Field(description="Path (better absolute) of an existing .java "
                                                        "macro, instead of source")] = None,
    expected_sim: Annotated[str | None, Field(description="Run only if this is the name of the simulation open on the "
                                                          "port (checked on the server, just before the macro)")] = None,
    allow_risky: Annotated[bool, Field(description="Allow operations that save, delete, close, run the solver or touch "
                                                   "3D-CAD. Only after the user agreed to that specific action.")] = False,
    background: Annotated[bool, Field(description="Return a job id at once and follow it with starccm_job_status. For "
                                                  "long work: the job survives a cut call or a restart")] = False,
    timeout_s: Annotated[int, Field(description="Ignored with background=True", ge=10, le=7200)] = 600,
    max_chars: Annotated[int, Field(description="Characters of output to return from the end", ge=500, le=100000)] = 12000,
) -> str:
    """Runs a Java macro on the STAR-CCM+ server at localhost:<port> through a batch client. The server, its
    GUI and the open simulation stay running, and the client does not auto-save; on timeout only the batch
    client is killed, so a solver it started may go on.

    Before running, the source is checked against patterns. Refused: Java reflection, class loading,
    System.exit/getenv, Runtime and processes, network and script engines (a reflective read-only macro
    once crashed a parallel server when it reached unloaded 3D-CAD sketches). Refused unless
    allow_risky=True: 3D-CAD access, saveState, deleting or clearing objects and data, closing the
    simulation or loading another one, running the solver, meshing, and writing files. These checks catch mistakes; they are not a
    sandbox, and a macro that runs has the user's full rights.

    Good practice: call starccm_session_info first; verify every class and method with starccm_api_lookup;
    write simple macros like the ones STAR-CCM+ records; print results with sim.println(...), and prefix
    lines with 'MCP|' to get them back in `tagged_lines`. Use absolute paths inside the macro: a relative
    java.io.File starts at the job's folder.
    """
    try:
        if bool(source) == bool(macro_path):
            raise ToolError("Error: give exactly one of `source` or `macro_path`.")
        if macro_path:
            mp = Path(macro_path).absolute()
            if mp.suffix != ".java" or not mp.is_file():
                raise ToolError(f"Error: {macro_path} is not an existing .java file.")
            src = mp.read_text(encoding="utf-8", errors="replace")
            if session.class_name(src) != mp.stem:
                raise ToolError(f"Error: the public class must be named like the file ({mp.stem}).")
        else:
            src = source or ""
        problems = await asyncio.to_thread(session.check_macro, src, allow_risky)
        if problems:
            raise ToolError(_json({"refused": True, "problems": problems}))
        await _check_port(port)
        macro = mp if macro_path else src
        if background:
            job_id = await asyncio.to_thread(jobs.start_macro, port, macro, expected_sim)
            return _json({"job_id": job_id, "state": "running", "next": "starccm_job_status"})
        res = await jobs.run_macro(port, macro, timeout_s, expected_sim)
        problem = res.pop("guard_problem")
        out = _json({**res, **session.trim_output(res["output"], max_chars)})
        if problem:
            raise ToolError(f"Error: {problem}\n{out}")
        return out
    except Exception as e:
        raise ToolError(_error(e)) from e


# structured_output=False: a picture cannot go into the JSON result.
@mcp.tool(name="starccm_image", annotations=_ro("Render a scene or a plot"), structured_output=False)
async def starccm_image(
    port: Annotated[int, Field(description="Server port from starccm_session_list", ge=1024, le=65535)],
    name: Annotated[str, Field(description="Scene or plot name, exactly as in starccm_session_info", min_length=1)],
    width: Annotated[int, Field(ge=200, le=4000)] = 1600,
    height: Annotated[int, Field(ge=200, le=4000)] = 900,
    timeout_s: Annotated[int, Field(ge=30, le=1800)] = 300,
) -> list[Any]:
    """Renders a scene or a plot to PNG and returns the picture and its path. It needs no GUI and no screen, so
    it also works with the computer locked. The view is the one stored in the scene. STAR-CCM+ refuses to
    render on a read-only server."""
    try:
        await _check_port(port)
        d = await asyncio.to_thread(jobs.new_folder)
        png = d / "image.png"
        res = await jobs.run_macro(port, session.image_macro(name, png, width, height), timeout_s, builtin=True, d=d)
        if not png.is_file():
            _check_busy(res["output"])
            trimmed = session.trim_output(res["output"], 2000)
            if "error|readonly" in trimmed["tagged_lines"]:
                raise ToolError("Error: this server is read-only and STAR-CCM+ does not render there. Open the .sim with "
                                "a licence, if the user agrees.")
            raise ToolError(_json({"error": f"no image of '{name}'", "available": trimmed["tagged_lines"],
                                   "errors": trimmed["errors"], "output_tail": trimmed["output"]}))
        return [_json({"path": str(png)}), Image(path=png)]
    except Exception as e:
        raise ToolError(_error(e)) from e


# ---- servers without a GUI, and background jobs -------------------------------------------------------
@mcp.tool(name="starccm_server_start", annotations=ToolAnnotations(
    title="Open a .sim without a GUI", read_only_hint=False, destructive_hint=False, idempotent_hint=False,
    open_world_hint=True))
async def starccm_server_start(
    path: SimPath,
    licence: Annotated[Literal["readonly", "power", "default"], Field(
        description="readonly: look at the simulation without using a licence; it cannot compute reports, render or "
                    "change anything. power: Power Session (Power on Demand reads the key from LM_PROJECT). default: "
                    "the normal licence. The last two use licence time: only after the user agreed")] = "readonly",
    processes: Annotated[int, Field(description="Parallel processes (-np)", ge=1, le=256)] = 1,
    wait_s: Annotated[int, Field(description="Seconds to wait until it is ready", ge=0, le=1500)] = 300,
) -> str:
    """Opens a .sim on a new STAR-CCM+ server with no window and returns its port for starccm_session_info,
    starccm_run_macro and starccm_image. It replaces File > Load in the GUI, and the user can still connect a
    window to it with File > Connect to Server.

    The file is opened as it is: to keep the user's .sim untouched, open a copy, or save to a new path. The
    server keeps its licence until starccm_server_stop, so stop it when the work is done. `state` is ready,
    loading (follow it with starccm_job_status: the port is final once `ready` appears) or failed (see `hint` and
    `log_tail`). STAR-CCM+ 2502 makes it listen on every network interface of the computer."""
    try:
        sim = Path(path)
        if sim.suffix.lower() != ".sim" or not sim.is_absolute() or not sim.is_file():
            raise ToolError(f"Error: {path} is not the absolute path of an existing .sim file.")
        res = await jobs.start_server(sim, licence, processes, wait_s)
        if res["state"] == "failed":
            raise ToolError(_json(res))
        return _json(res)
    except Exception as e:
        raise ToolError(_error(e)) from e


@mcp.tool(name="starccm_server_stop", annotations=ToolAnnotations(
    title="Close a server opened by this MCP", read_only_hint=False, destructive_hint=True, idempotent_hint=False,
    open_world_hint=False))
async def starccm_server_stop(
    port: Annotated[int, Field(description="Port returned by starccm_server_start", ge=1024, le=65535)],
    discard_changes: Annotated[bool, Field(description="Close even if the last macro did not save or a window is connected, "
                                                       "and kill it if it does not answer. Only when there is nothing to "
                                                       "keep or the user agreed")] = False,
) -> str:
    """Closes a server opened with starccm_server_start and frees its licence. It never touches the ones the
    user opened. Unless discard_changes=True, it refuses in two cases: a window or a macro on this computer is
    connected, or, on a server that is not read-only, the output of the last macro did not end with a save. It
    cannot see changes made after that save without printing anything, or from a window that has already
    disconnected: ask the user if they connected one."""
    try:
        if not discard_changes and os.name == "nt":
            sessions = await asyncio.to_thread(session.list_sessions)
            if any(s["clients"] for s in sessions if s["port"] == port):
                raise ToolError(f"Error: a window or a macro is connected to port {port}. Nothing was closed.")
        return _json(await jobs.stop_server(port, discard_changes))
    except Exception as e:
        raise ToolError(_error(e)) from e


@mcp.tool(name="starccm_job_list", annotations=_ro("List background jobs"))
async def starccm_job_list(limit: Annotated[int, Field(ge=1, le=200)] = 20) -> str:
    """Macros and servers started by this MCP, newest first, with their state: running, finished, cancelled or
    lost (it ended without leaving a result, for example when the computer restarted). `unwatched` in a running one
    means that the process that watches it stopped reporting: its output may not be recorded any more, but
    starccm_server_stop or starccm_job_cancel can still end it."""
    try:
        return _json((await asyncio.to_thread(jobs.listing))[:limit])
    except Exception as e:
        raise ToolError(_error(e)) from e


@mcp.tool(name="starccm_job_status", annotations=_ro("Follow a background job"))
async def starccm_job_status(
    job_id: Annotated[str, Field(description="Id returned by the tool that started it")],
    wait_s: Annotated[int, Field(description="Wait up to this long for the job to end", ge=0, le=1500)] = 0,
    max_chars: Annotated[int, Field(description="Characters of output to return from the end", ge=0, le=100000)] = 4000,
) -> str:
    """State, exit code and output so far of a background job. `tagged_lines` are the lines the macro printed
    with the 'MCP|' prefix. `log` is the file with the whole output: starccm_log_summary reads the iteration table
    and the solver events from it. `hint` explains a licence error or a problem with expected_sim."""
    try:
        st = await jobs.wait(job_id, wait_s)
        text = await asyncio.to_thread(jobs.log_text, job_id)
        return _json({**st, **session.trim_output(text, max_chars), "hint": await asyncio.to_thread(jobs.guard_problem, st) or jobs.licence_hint(text)})
    except Exception as e:
        raise ToolError(_error(e)) from e


@mcp.tool(name="starccm_job_cancel", annotations=ToolAnnotations(
    title="Cancel a background macro", read_only_hint=False, destructive_hint=True, idempotent_hint=True,
    open_world_hint=False))
async def starccm_job_cancel(job_id: Annotated[str, Field(description="Id of a macro job")]) -> str:
    """Kills the batch client of a macro job. The server stays open and may finish what it was doing (for
    example, iterating). Close servers with starccm_server_stop."""
    try:
        if jobs.status(job_id)["kind"] != "macro":
            raise ToolError("Error: that job is a server; use starccm_server_stop.")
        await asyncio.to_thread(jobs.cancel, job_id)
        return _json(await jobs.wait(job_id, 20))
    except Exception as e:
        raise ToolError(_error(e)) from e


@mcp.tool(name="starccm_job_clean", annotations=ToolAnnotations(
    title="Delete the folders of old jobs", read_only_hint=False, destructive_hint=True, idempotent_hint=True,
    open_world_hint=False))
async def starccm_job_clean(
    older_than_days: Annotated[float, Field(description="Only jobs without activity for this long (at least one hour)",
                                            ge=0, le=3650)] = 30,
) -> str:
    """Deletes for good the folders of jobs that ended: their logs, the macros passed as `source` and the pictures
    of starccm_image. It keeps running jobs, the macros of a server that is still open and any folder with a file
    that a macro wrote there; `kept` lists those. Copy first any picture that the user wants to keep."""
    try:
        return _json(await asyncio.to_thread(jobs.clean, older_than_days))
    except Exception as e:
        raise ToolError(_error(e)) from e


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
