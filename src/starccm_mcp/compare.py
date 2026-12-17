# starccm-mcp
# © 2026 RHerAle
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms under section 7 of the GPL apply: see NOTICE.
"""Compares the setup of two .sim files.

Objects are paired by their path: the names from the simulation down to the object, following `Parent`. Siblings with
the same name are numbered in file order. An object whose chain of parents does not reach the simulation has no path:
it is compared as part of the objects that point at it, two levels deep and without its run state and numbering. The
links of a record with its tables (_LINKS) are skipped.

Differences that are not setup (results, scenes, numbering) are counted by reason in `not_shown`. The reasons were
chosen by looking at pairs of files saved by 2502 whose changes were known, and at two pairs saved by different versions
(2210 and 2502, 2502 and 2510).
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from .simfile import SimFile, not_a_ref, overview

# Fields that link a record with its tables. The path or the quantity already tells what matters in them.
_LINKS = {"Parent", "NameManager", "Manager", "ClientServerObjectGroupManager", "ChildManager", "GlobalData", "MetaData",
          "FunctionExpression", "ClassName", "PresentationName", "StagedObjectMap", "StageMap", "ExpressionMap",
          "AssemblyCode", "ObjectId"}
# What the solver, the mesher and the CAD kernel write while they work.
_RUN_STATE = re.compile(
    r"Sampled\w+|\w*SatisfiedIteration|IsSatisfied|CurrentValue|CurrentIteration\w*|CurrentTimeLevel|DisplayText|"
    r"\w*(Cpu|Elapsed)Time|TotalNumberOfCycles|CFLHistory|NCyclesHistory|MaxProbedSamples|Log|\w*TimeStamp|\w*TimeCard|"
    r"LastExecutionStats|FeaturePkCheckMarkId|FeatureExecutionVersion|TransferTime|Evaluated\w+|EventIterations|"
    r"FirstEvaluation|ErrorDescription|(Interior|Original)?FaceCount|(Cell|Vertex|(Special)?Edge|Triangle)Count|Iteration|"
    r"NumberOfRestoredPartitions|"
    r"AutoSaveSuffixCache|ValidationStatus|InitialValueValid|XAxisData|YAxisData|Multi\w+Data")
_INTERNAL = re.compile(
    r"Index|Seniority|Priority|HolderID|Next\w*(Index|Id)|Cur\w*IndexCount|CurrentId|Ids|\w*HandleIds|CadId|ParasolidId|"
    r"LastPrimitiveId|PrimitiveStatus|TotalNamedFaces|Model(String|Partition)\w*|ImportPartitionBuffer\w*|StagedClassNames|"
    r"KnotLocations|DimensionsVector|InactiveObjects|PkAttributeManager|\w+Attributes|className|data(Key|Size)|"
    r"CadModelBodyMgrTopoIdsState|WeakDependency|\w+NameManager|BodyHandles|AvailableOptionsVector")
_DISPLAY_SECTIONS = {"SceneManager", "ViewManager", "AnnotationManager", "PlotManager", "LayoutManager",
                     "ObjectViewManager", "SolutionViewManager", "EnvironmentMapManager"}
_DISPLAY = {"IsVisible", "AllAxisReferences", "GlobalRange", "PrintedMonitors"}
_MESH_SECTIONS = {"RepresentationManager", "SimulationMeshPartDescriptionSourceManager", "DerivedDataManager",
                  "PartitionConfigManager"}
_MESH_CLASSES = {"ShellSurfaceMesh", "BoundaryCircumferentialBin"}
_INTERNAL_SECTIONS = {"MaterialDataBaseManager", "ConditionTypeManager", "CadManager", "ManagerManager", "UnitsManager"}
_INTERNAL_CLASSES = {"MetaData", "CadObjectRepository"}
_SOLVER_LISTS = {"Domain", "FullDomain", "Models", "AllModels"}  # in a solver, they follow from the models of the continua
# Sections that come first in the answer.
_FIRST = ("GlobalParameterManager", "ContinuumManager", "RegionManager", "InterfaceManager", "MotionManager",
          "ReferenceFrameManager", "MeshOperationManager", "SolidModelManager", "SimulationPartManager", "SolverManager",
          "SolverStoppingCriterionManager", "FieldFunctionManager", "ReportManager")


def _hidden(tree: _Tree, path: tuple, f: str = "") -> str | None:
    """Why a difference in the field f of an object, or in the whole object, is not setup. None if it is."""
    section, cls = path[0], tree.sim.cls(tree.objects[path])
    if section in _DISPLAY_SECTIONS or f in _DISPLAY:
        return "scenes, plots and views"
    if section in _MESH_SECTIONS or cls in _MESH_CLASSES:
        return "mesh built from the setup"
    if section == "StarLog" or cls == "SimulationIterator" or _RUN_STATE.fullmatch(f) or (
            f == "NormalizationFactor" and cls == "MonitorNormalizationAutoType"):
        return "results and run state"
    if section == "FieldFunctionManager" and len(path) > 1 and tree.sim.cls(tree.objects[path[:2]]) != "UserFieldFunction":
        return "field functions that STAR-CCM+ creates"
    if section in _INTERNAL_SECTIONS or cls in _INTERNAL_CLASSES or _INTERNAL.fullmatch(f) or (
            cls.endswith("Solver") and f in _SOLVER_LISTS):
        return "numbering and internal data"
    return None


def _is_quantity(d: dict) -> bool:
    return ("Value" in d or "Vector" in d) and ("Units" in d or "Definition" in d or "DimensionsVector" in d)


class _Tree:
    """Objects of a file by path."""

    def __init__(self, sim: SimFile, show_all: bool = False):
        self.sim, self.show_all = sim, show_all
        self.paths: dict[int, tuple] = {}
        self.objects: dict[tuple, int] = {}
        children: dict[int, list[int]] = {}
        for r in sorted(r for ids in sim.by_class.values() for r in ids):
            parent = sim.rec(r).get("Parent")
            if sim.is_ref(parent) and parent != r:
                children.setdefault(int(parent), []).append(r)
        queue = sim.ids("Simulation")[:1]
        self.paths.update((r, ()) for r in queue)
        for r in queue:  # it grows with the children of each object
            fields = {int(v): k for k, v in reversed(sim.rec(r).items())
                      if k not in _LINKS and not not_a_ref(k) and sim.is_ref(v)}
            for child in children.get(r, []):
                if child in self.paths:
                    continue
                # An object without a name takes that of the setting of its parent that points at it.
                name = sim.rec(child).get("PresentationName") or fields.get(child) or sim.name(child)
                path, n = (*self.paths[r], str(name)), 1
                while path in self.objects:
                    n += 1
                    path = (*self.paths[r], f"{name} #{n}")
                self.objects[path], self.paths[child] = child, path
                queue.append(child)

    def label(self, path: tuple) -> str:
        """Path to show, without the managers in the middle nor the wrappers of a quantity at the end."""
        while len(path) > 2 and path[-1] in ("Quantity", "Method"):
            path = path[:-1]
        return " > ".join(p for i, p in enumerate(path) if i in (0, len(path) - 1)
                          or not self.sim.cls(self.objects[path[:i + 1]]).endswith("Manager"))

    def _value(self, key: str, v: Any, owner: int, depth: int = 2) -> Any:
        """A field as plain data: references become paths and, outside the tree, the contents of the object."""
        if isinstance(v, list):
            return [self._value(key, x, owner, depth) for x in v]
        if isinstance(v, dict):
            return {str(k): self._value(str(k), x, owner, depth) for k, x in v.items()}
        if not self.sim.is_ref(v) or not_a_ref(key):
            return v
        if self.paths.get(int(v)):
            return self.label(self.paths[int(v)])
        if depth == 0 or v == owner:
            return None
        return {k: self._value(k, x, owner, depth - 1) for k, x in self.sim.rec(v).items()
                if k not in _LINKS and (self.show_all or not _RUN_STATE.fullmatch(k) and not _INTERNAL.fullmatch(k))}

    def settings(self, r: int) -> dict[str, Any]:
        sim, d = self.sim, self.sim.rec(r)
        if _is_quantity(d):
            return {"value": sim.quantity(r)}
        out: dict[str, Any] = {"class": sim.cls(r)}
        for k, v in d.items():
            if k in _LINKS:
                continue
            if k in ("Keys", "Objects") and isinstance(v, list):  # its children have their own path; the rest, chosen objects
                v = [x for x in v if sim.is_ref(x) and sim.rec(x).get("Parent") != r]
                if not v:
                    continue
            elif sim.is_ref(v) and not not_a_ref(k) and sim.rec(v).get("Parent") == r:
                continue  # compared on its own path
            out[k] = self._value(k, v, r)
        return out


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _same(a: Any, b: Any) -> bool:
    """Equal, or different only in the rounding of a float."""
    if _number(a) and _number(b):
        return a == b or math.isclose(a, b, rel_tol=1e-9)
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        if all(map(_number, (*a, *b))):
            tiny = 1e-9 * max(map(abs, (*a, *b)), default=0)
            return all(math.isclose(x, y, rel_tol=1e-9, abs_tol=tiny) for x, y in zip(a, b))
        return all(map(_same, a, b))
    if isinstance(a, dict) and isinstance(b, dict) and a.keys() == b.keys():
        return all(_same(a[k], b[k]) for k in a)
    return a == b


def _reduce(a: Any, b: Any) -> tuple[Any, Any]:
    """Only what differs of two groups of fields or of two lists of objects."""
    if isinstance(a, dict) and isinstance(b, dict) and "units" not in a:
        pairs = {k: _reduce(a.get(k), b.get(k)) for k in (*a, *(k for k in b if k not in a)) if not _same(a.get(k), b.get(k))}
        return {k: p[0] for k, p in pairs.items()}, {k: p[1] for k, p in pairs.items()}
    if isinstance(a, list) and isinstance(b, list) and all(isinstance(x, str) for x in (*a, *b)):
        return list((Counter(a) - Counter(b)).elements()), list((Counter(b) - Counter(a)).elements())
    return a, b


def _empty(v: Any) -> bool:
    return v == [] or isinstance(v, dict) and all(map(_empty, v.values()))


def _short(v: Any) -> Any:
    text = str(v)
    return v if len(text) <= 400 else text[:300] + f"... ({len(text)} characters)"


def _file(sim: SimFile) -> dict:
    o = overview(sim, 0)
    return {k: o[k] for k in ("file", "simulation", "saved_with", "current_iteration", "volume_mesh")}


def compare(sim_a: SimFile, sim_b: SimFile, pattern: str | None = None, show_all: bool = False, limit: int = 60,
            offset: int = 0) -> dict:
    a, b = _Tree(sim_a, show_all), _Tree(sim_b, show_all)
    pat = re.compile(pattern, re.I) if pattern else None
    files = _file(sim_a), _file(sim_b)
    other_version = files[0]["saved_with"] != files[1]["saved_with"]
    hidden: Counter = Counter()
    rows: dict[str, list[tuple[str, dict]]] = {k: [] for k in ("changed", "recalculated", "only_in_a", "only_in_b")}

    def add(key: str, path: tuple, label: str, field: str, why: str | None, row: dict) -> None:
        if pat and not pat.search(f"{label} {field}"):
            return
        if why and not show_all:
            hidden[why] += 1
        else:
            rows[key].append((path[0], {"object": label, **row}))

    for path, ra in a.objects.items():
        rb = b.objects.get(path)
        if (rb is None or sim_a.cls(ra) == "FunctionExpression"  # the definition is in its parent too
                or _is_quantity(sim_a.rec(sim_a.rec(ra).get("Parent")))):
            continue
        x, y = a.settings(ra), b.settings(rb)
        cls, label = sim_a.cls(ra), a.label(path)
        for k in (*x, *(k for k in y if k not in x)):
            va, vb = x.get(k), y.get(k)
            if other_version and "class" in x and "class" in y and isinstance(va, dict) and isinstance(vb, dict):
                va, vb = {f: v for f, v in va.items() if f in vb}, {f: v for f, v in vb.items() if f in va}
            if _same(va, vb):
                continue
            why = _hidden(a, path, k)
            if not why and k != "class" and x.get("class") != y.get("class"):
                why = "fields of an object that is now of another class"
            if not why and other_version and not (k in x and k in y):
                why = "fields that only one of the two versions writes"
            ra_, rb_ = _reduce(va, vb)
            if not why and _empty(ra_) and _empty(rb_):
                why, ra_, rb_ = "order of a list", va, vb
            if ("class" not in x and "class" not in y and va.get("definition")  # two quantities: see settings()
                    and (va["definition"], va["units"]) == (vb.get("definition"), vb["units"])):
                add("recalculated", path, label, k, why, {"definition": va["definition"], "units": va["units"],
                                                          "a": va["value"], "b": vb["value"]})
            else:
                add("changed", path, label, k, why, {"class": cls, "setting": k, "a": _short(ra_), "b": _short(rb_),
                                                     "record_a": ra, "record_b": rb})
    for key, t, other in (("only_in_a", a, b), ("only_in_b", b, a)):
        inside: dict[tuple, int] = {}  # objects that are missing in the other file, without those below them
        for path in t.objects:  # a parent always comes before its children
            if path in other.objects:
                continue
            top = next((path[:n] for n in range(1, len(path)) if path[:n] in inside), path)
            inside[top] = inside.get(top, -1) + 1
        for path, n in inside.items():
            r = t.objects[path]
            add(key, path, t.label(path), "", _hidden(t, path),
                {"class": t.sim.cls(r), "record": r, "objects_inside": n})

    out: dict[str, Any] = {"a": files[0], "b": files[1], "total": {k: len(v) for k, v in rows.items()}}
    for key, found in rows.items():
        found.sort(key=lambda row: _FIRST.index(row[0]) if row[0] in _FIRST else len(_FIRST))
        out[key] = [row for _, row in found[offset: offset + limit]]
    out["has_more"] = any(len(v) > offset + limit for v in rows.values())
    out["not_shown"] = dict(hidden.most_common())
    unread = sum("_raw" in d for s in (sim_a, sim_b) for d in s.records if d)
    if unread:
        out["unreadable_records"] = unread
    if other_version:
        out["note"] = "Saved by different versions of STAR-CCM+: only_in_a and only_in_b also list objects that only one of them creates."
    return out
