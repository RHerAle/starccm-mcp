# starccm-mcp
# © 2026 RHerAle
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms under section 7 of the GPL apply: see NOTICE.
"""Finds running STAR-CCM+ servers, checks macros before they run and holds the built-in ones.

A batch client started with `starccm+ -host localhost:<port> -batch Macro.java` connects to a server that is
already running, runs the macro and exits (see jobs.py).

Why the checks below exist: a read-only macro that called getters by reflection reached 3D-CAD sketch
objects on a parallel server whose CAD model was not loaded, and the server died with
"Non-recoverable ... isSerialCritical", taking the user's open simulation with it.

What the checks are NOT: a sandbox. They read the source with regular expressions to catch an assistant's
mistakes before they reach a live session. A determined author can get past them, and a macro that runs has
the full rights of the user and of the STAR-CCM+ server. Never run macros from sources you do not trust.
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
from pathlib import Path

PORT_RANGE = range(47827, 48000)

_D = r" ?\. ?"  # a dot, maybe with a space around it (comments are blanked and whitespace collapsed first)

# Refused even with allow_risky: they crashed a server or reach outside STAR-CCM+. STAR-CCM+'s own
# Profile.getMethod(Class) is not reflection and stays allowed.
BLOCKED = [
    (rf"\bjava{_D}lang{_D}reflect\b|\bMethodHandles?\b|\bVarHandle\b",
     "Java reflection (a reflective read-only macro crashed a parallel server)"),
    (rf"\bgetClass ?\( ?\){_D}get(Declared)?(Method|Field|Constructor)s?\b"
     rf"|\bclass{_D}get(Declared)?(Method|Field|Constructor)s?\b|{_D}getDeclared(Method|Field|Constructor)s?\b"
     rf"|:: ?get(Declared)?(Method|Field|Constructor)s?\b|\bjava{_D}beans\b",
     "reflective member lookup or invocation by name"),
    (rf"{_D}(invoke|invokeExact|invokeWithArguments|setAccessible) ?\(", "reflective call"),
    (rf"\bClass{_D}forName\b|\bClassLoader\b|{_D}loadClass ?\(|\bServiceLoader\b|\bSystem{_D}load(Library)?\b",
     "dynamic class or native library loading"),
    (rf"\bSystem{_D}(exit|getenv|getProperties)\b|\bimport static java{_D}lang{_D}System\b"
     rf"|\bRuntime\b|\bProcess(Builder|Handle)\b|\bDesktop\b",
     "process control, environment variables or operating-system commands"),
    (rf"\bjavax?{_D}net\b|\bURL\b|\bURI\b|\bSocket\w*|\bHttpClient\b|\bjava{_D}rmi\b|\bjavax{_D}(naming|management)\b",
     "network or remote access"),
    (rf"\bjavax{_D}script\b|\bScriptEngine\w*", "script engines"),
    (r"[^\x20-\x7e]", "non-ASCII or control characters outside strings and comments (they can hide identifiers)"),
]
# Allowed only with allow_risky=True, after the user has agreed to that specific action.
RISKY = [
    (rf"\bstar{_D}cadmodeler\b|\bCadModel\b|\bSketch\w*|getSketchPrimitiveManager",
     "3D-CAD access: on a parallel server whose CAD model is not loaded this can kill the server"),
    (rf"\b(sim\w*|simulation\w*|getActiveSimulation ?\( ?\)|getSimulation ?\( ?\)){_D}(close|kill)\w* ?\(",
     "closes the simulation"),
    (r"\bsaveState\b", "writes a .sim file (it can overwrite the user's file)"),
    (r"\bloadState(ReadOnly)?\b", "replaces the open simulation"),
    (rf"{_D}clear[A-Z]\w* ?\(|:: ?clear[A-Z]\w*|\bSolution{_D}Clear\b|\binitializeSolution\b",
     "clears or reinitialises solution or mesh data"),
    (rf"{_D}(remove|delete)\w* ?\(|:: ?(remove|delete)\w*",
     "deletes objects (or files, or list items: check which)"),
    (rf"{_D}(run|step|runAutomation) ?\(|:: ?(run|step)\b", "runs the solver (uses licence time) or another task"),
    (rf"\bgenerate(Volume|Surface)Mesh\b|{_D}execute ?\(",
     "regenerates the mesh or runs an operation (can take long and use a lot of memory)"),
    (rf"\bFiles{_D}(write\w*|delete\w*|move|copy|create\w*|newBufferedWriter|newOutputStream|set\w+)\b"
     rf"|\bFile(Output|Writer)\w*|\bPrintWriter\b|\bRandomAccessFile\b|{_D}renameTo ?\(",
     "writes, moves or deletes files on disk"),
    (rf"{_D}(export\w*|printAndWait|saveToTemplate) ?\(", "writes files through STAR-CCM+ (exports, images, templates)"),
]

# Java turns \uXXXX escapes into characters before anything else, even inside comments, so the check does too.
# A backslash only starts an escape when it is preceded by an even number of backslashes.
_UNICODE = re.compile(r"(?<!\\)((?:\\\\)*)\\u+([0-9a-fA-F]{4})")
# Line comments end at LF or CR, as in Java.
_STRIP = re.compile(r'"""[\s\S]*?"""|"(?:\\.|[^"\\\n\r])*"|\'(?:\\.|[^\'\\\n\r])*\'|//[^\n\r]*|/\*[\s\S]*?\*/')


def _decode_unicode(source: str) -> str:
    return _UNICODE.sub(lambda m: m.group(1) + chr(int(m.group(2), 16)), source)


def _code(source: str) -> str:
    """Source as the compiler sees it: escapes decoded, comments blanked, strings emptied, whitespace collapsed
    (so the patterns stay linear)."""
    s = _STRIP.sub(lambda m: '""' if m.group(0)[0] in "\"'" else " ", _decode_unicode(source.lstrip("﻿")))
    return re.sub(r"[ \t\n\r\f\v]+", " ", s)


def check_macro(source: str, allow_risky: bool = False) -> list[str]:
    """Problems that stop the macro from running (empty list means it may run). A seatbelt, not a sandbox."""
    code = _code(source)
    problems = [f"blocked: {why}" for pat, why in BLOCKED if re.search(pat, code)]
    if not allow_risky:
        problems += [f"needs allow_risky=True: {why}" for pat, why in RISKY if re.search(pat, code)]
    if not re.search(r"\bextends\s+StarMacro\b", code):
        problems.append("the macro must contain a public class that extends StarMacro")
    return problems


def class_name(source: str) -> str:
    m = re.search(r"\bpublic\s+(?:final\s+)?class\s+(\w+)", _code(source))
    if not m:
        raise ValueError("No 'public class <Name>' found in the macro.")
    return m.group(1)


_PS_SESSIONS = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$out = @()
$seen = @{}
foreach ($c in Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue) {
  if ($c.LocalPort -lt %(lo)d -or $c.LocalPort -ge %(hi)d -or $seen[$c.LocalPort]) { continue }
  $p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
  if (-not $p -or $p.ProcessName -notmatch 'star') { continue }
  $seen[$c.LocalPort] = 1
  $ids = Get-NetTCPConnection -State Established -RemotePort $c.LocalPort -ErrorAction SilentlyContinue |
         Where-Object { $_.OwningProcess -ne $c.OwningProcess } | Select-Object -ExpandProperty OwningProcess -Unique
  $cl = @(foreach ($id in $ids) { $q = Get-Process -Id $id -ErrorAction SilentlyContinue
          if ($q) { [pscustomobject]@{ pid = $id; process = $q.ProcessName; window_title = $q.MainWindowTitle } } })
  $out += [pscustomobject]@{ port = $c.LocalPort; server_pid = $c.OwningProcess; server_process = $p.ProcessName;
                             started = $p.StartTime.ToString('s'); clients = $cl }
}
ConvertTo-Json -InputObject @($out) -Depth 4
"""


def list_sessions() -> list[dict]:
    if os.name != "nt":
        raise NotImplementedError("Listing sessions is only implemented on Windows. Pass the port explicitly.")
    script = _PS_SESSIONS % {"lo": PORT_RANGE.start, "hi": PORT_RANGE.stop}
    # stdin=DEVNULL: the child must not read the MCP server's own stdin (the JSON-RPC stream).
    res = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], stdin=subprocess.DEVNULL,
                         capture_output=True, encoding="utf-8", errors="replace", timeout=60)
    data = json.loads(res.stdout) if res.stdout.strip() else []
    for s in data:
        s["clients"] = s.get("clients") or []
        titles = [c.get("window_title") or "" for c in s["clients"]]
        sim = next((t.split(" - Simcenter STAR-CCM+")[0] for t in titles if "STAR-CCM+" in t), None)
        s["simulation_from_window_title"] = sim
    return data


def write_macro(source: str, folder: Path) -> Path:
    f = folder / f"{class_name(source)}.java"
    f.write_text(source, encoding="utf-8")
    return f


def trim_output(text: str, max_chars: int) -> dict:
    lines = text.splitlines()
    errors = [s for s in lines if re.search(r"(?i)\b(error|exception)\b", s) and "INFO" not in s][:30]
    mcp_lines = [s[4:] for s in lines if s.startswith("MCP|")]
    body = text if len(text) <= max_chars else "...[truncated]...\n" + text[len(text) - max_chars:]
    return {"errors": errors, "tagged_lines": mcp_lines, "output": body}


def java_string(text: str) -> str:
    """A Java string literal, in ASCII."""
    return json.dumps(text)


# Last in every -batch list: without it the client asks the server to auto-save when it ends.
DETACH_MACRO = """
import star.base.neo.ServerConnection;
import star.common.*;

public class StarccmMcpDetach extends StarMacro {
  public void execute() { getActiveSimulation().close(ServerConnection.CloseOption.Disconnect); }
}
"""


def guard_macro(expected: str) -> str:
    """Disconnects when another simulation is open, so that the macros after it do not run (see jobs.py)."""
    return """
import star.base.neo.ServerConnection;
import star.common.*;

public class StarccmMcpGuard extends StarMacro {
  public void execute() {
    Simulation sim = getActiveSimulation();
    if (sim.getPresentationName().equals(EXPECTED)) { sim.println("MCP|guard|ok"); return; }
    sim.println("MCP|guard|other|" + sim.getPresentationName());
    sim.close(ServerConnection.CloseOption.Disconnect);
  }
}
""".replace("EXPECTED", java_string(expected))


STOP_MACRO = """
import star.base.neo.ServerConnection;
import star.common.*;

public class StarccmMcpStop extends StarMacro {
  public void execute() {
    getActiveSimulation().close(ServerConnection.CloseOption.ForceClose);
  }
}
"""


def image_macro(name: str, png: Path, width: int, height: int) -> str:
    """Renders a scene, or a plot when no scene has that name."""
    values = {"NAME": java_string(name), "PNG": java_string(str(png)), "WIDTH": str(width), "HEIGHT": str(height)}
    return re.sub(r"\b(NAME|PNG|WIDTH|HEIGHT)\b", lambda m: values[m.group(1)], """
import java.io.File;
import star.common.*;
import star.vis.*;

public class StarccmMcpImage extends StarMacro {
  public void execute() {
    Simulation sim = getActiveSimulation();
    if (sim.isReadOnly()) { sim.println("MCP|error|readonly"); return; }
    for (Scene s : sim.getSceneManager().getScenes()) {
      if (!s.getPresentationName().equals(NAME)) continue;
      s.printAndWait(new File(PNG), 1, WIDTH, HEIGHT);
      return;
    }
    for (StarPlot p : sim.getPlotManager().getObjects()) {
      if (!p.getPresentationName().equals(NAME)) continue;
      p.encode(PNG, "png", WIDTH, HEIGHT);
      return;
    }
    for (Scene s : sim.getSceneManager().getScenes()) sim.println("MCP|scene|" + s.getPresentationName());
    for (StarPlot p : sim.getPlotManager().getObjects()) sim.println("MCP|plot|" + p.getPresentationName());
  }
}
""")


INFO_MACRO = r"""
import star.common.*;
import star.base.report.*;
import star.vis.*;

public class StarccmMcpInfo extends StarMacro {
  private Simulation sim;
  private void p(String k, String v) { sim.println("MCP|" + k + "|" + v); }
  public void execute() {
    sim = getActiveSimulation();
    p("simulation", sim.getPresentationName());
    p("session_path", sim.getSessionPath());
    p("workers", String.valueOf(sim.getNumberOfWorkers()));
    p("iteration", String.valueOf(sim.getSimulationIterator().getCurrentIteration()));
    for (Region r : sim.getRegionManager().getRegions()) {
      p("region", r.getPresentationName());
      for (Boundary b : r.getBoundaryManager().getBoundaries())
        p("boundary", r.getPresentationName() + "|" + b.getPresentationName() + "|" + b.getBoundaryType().getPresentationName());
    }
    for (Object o : sim.getContinuumManager().getObjects()) {
      if (!(o instanceof PhysicsContinuum)) continue;
      PhysicsContinuum c = (PhysicsContinuum) o;
      StringBuilder m = new StringBuilder();
      for (Object x : c.getModelManager().getObjects()) m.append(((Model) x).getPresentationName()).append(";");
      p("continuum", c.getPresentationName() + "|" + m);
    }
    for (Object o : sim.get(GlobalParameterManager.class).getObjects()) {
      if (!(o instanceof ScalarGlobalParameter)) continue;
      ScalarGlobalParameter g = (ScalarGlobalParameter) o;
      ScalarPhysicalQuantity q = g.getQuantity();
      p("parameter", g.getPresentationName() + "|" + q.getDefinition() + "|" + q.getRawValue() + "|" + q.getUnits().getPresentationName());
    }
    for (Object o : sim.getReportManager().getObjects()) p("report", ((Report) o).getPresentationName());
    for (Monitor mo : sim.getMonitorManager().getMonitors()) p("monitor", mo.getPresentationName());
    for (Scene s : sim.getSceneManager().getScenes()) p("scene", s.getPresentationName());
    for (StarPlot s : sim.getPlotManager().getObjects()) p("plot", s.getPresentationName());
    p("read_only", String.valueOf(sim.isReadOnly()));
    p("done", "ok");
  }
}
"""


def parse_info(tagged: list[str]) -> dict:
    info: dict = {"regions": [], "boundaries": [], "continua": [], "parameters": [], "reports": [], "monitors": [],
                  "scenes": [], "plots": []}
    for line in tagged:
        key, _, val = line.partition("|")
        parts = val.split("|")
        if key in ("simulation", "session_path", "workers", "iteration", "read_only", "done"):
            info[key] = val
        elif key == "region":
            info["regions"].append(val)
        elif key == "boundary" and len(parts) == 3:
            info["boundaries"].append({"region": parts[0], "name": parts[1], "type": parts[2]})
        elif key == "continuum":
            info["continua"].append({"name": parts[0], "models": [m for m in parts[1].split(";") if m] if len(parts) > 1 else []})
        elif key == "parameter" and len(parts) == 4:
            info["parameters"].append({"name": parts[0], "definition": parts[1], "value": parts[2], "units": parts[3]})
        elif key in ("report", "monitor", "scene", "plot"):
            info[key + "s"].append(val)
    return info


def reports_macro(names: list[str]) -> str:
    """Value of each report and the last sample that each of its monitors stored, both in the units of the report."""
    return """
import star.base.report.*;
import star.common.*;

public class StarccmMcpReports extends StarMacro {
  private Simulation sim;
  private void p(String k, String v) { sim.println("MCP|" + k + "|" + v.replace("\\r", " ").replace("\\n", " ")); }
  private double inUnits(Report r, double si) {
    return r.getIsDeltaValue() ? r.getUnits().convertDeltaOutput(si) : r.getUnits().convertOutput(si);
  }
  public void execute() {
    sim = getActiveSimulation();
    String[] wanted = {NAMES};
    boolean readOnly = sim.isReadOnly();
    p("simulation", sim.getPresentationName());
    p("iteration", String.valueOf(sim.getSimulationIterator().getCurrentIteration()));
    p("read_only", String.valueOf(readOnly));
    IterationMonitor iterations = sim.getMonitorManager().getIterationMonitor();
    for (Object o : sim.getReportManager().getObjects()) {
      Report r = (Report) o;
      boolean use = wanted.length == 0;
      for (int i = 0; i < wanted.length; i++) {
        if (!wanted[i].equalsIgnoreCase(r.getPresentationName())) continue;
        use = true;
        p("wanted", String.valueOf(i));  // by number, because the names in the output can be masked
      }
      p(use ? "report" : "other", r.getPresentationName());
      if (!use) continue;
      p("class", r.getClass().getSimpleName());
      try { p("units", r.getUnits().getPresentationName()); } catch (Exception e) { p("error", "units: " + e); }
      if (!readOnly) {
        try { p("value", String.valueOf(r.getReportMonitorValue())); } catch (Exception e) { p("error", "value: " + e); }
      }
      for (Monitor m : sim.getMonitorManager().getMonitors()) {
        if (!(m instanceof ReportMonitor) || ((ReportMonitor) m).getReport() != r) continue;
        ReportMonitor q = (ReportMonitor) m;
        p("monitor", q.getPresentationName());
        try {
          MonitorData d = q.getAllSamples(iterations);
          double[] x = d.getXValues(), y = d.getYValues();
          p("samples", String.valueOf(y.length));
          if (y.length == 0 || x.length != y.length) continue;
          p("last_iteration", String.valueOf((long) x[x.length - 1]));
          if (q.isNormalized()) p("last_normalized", String.valueOf(y[y.length - 1]));
          else p("last_value", String.valueOf(inUnits(r, y[y.length - 1])));
        } catch (Exception e) { p("error", "monitor: " + e); }
      }
    }
    p("done", "ok");
  }
}
""".replace("NAMES", ", ".join(map(java_string, names)))


def _float(text: str) -> float | str:
    """A number, or the text when JSON has no number for it (NaN, Infinity)."""
    v = float(text)
    return v if math.isfinite(v) else text


def parse_reports(tagged: list[str]) -> dict:
    reports: list[dict] = []
    out: dict = {"simulation": None, "iteration": None, "read_only": None, "reports": reports, "others": [],
                 "wanted": []}
    for line in tagged:
        key, _, val = line.partition("|")
        if key in ("simulation", "read_only", "done"):
            out[key] = val == "true" if key == "read_only" else val
        elif key == "iteration":
            out[key] = int(val)
        elif key == "other":
            out["others"].append(val)
        elif key == "wanted":
            out["wanted"].append(int(val))
        elif key == "report":
            report = {"name": val, "value": None, "monitors": []}
            reports.append(report)
            target = report
        elif not reports:
            continue  # lines of the guard macro
        elif key == "monitor":
            target = {"name": val}
            report["monitors"].append(target)
        elif key in ("class", "units"):
            report[key] = val
        elif key == "value":
            report[key] = _float(val)
        elif key in ("samples", "last_iteration"):
            target[key] = int(val)
        elif key in ("last_value", "last_normalized"):
            target[key] = _float(val)
        elif key == "error":
            report.setdefault("errors", []).append(val)
    return out
