# starccm-mcp
# © 2026 RHerAle
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms under section 7 of the GPL apply: see NOTICE.
"""Comparison of two synthetic .sim files whose differences are known."""
import asyncio
import json

import pytest
from conftest import build_sim

from starccm_mcp import compare, server
from starccm_mcp.simfile import SimFile

VERSION = "{'ClassName': 'StarVersion', 'PresentationVersion': '2502.0001', 'ReleaseNumber': '20.02.008'}"
BASE = [
    "{'ClassName': 'star.common.Simulation', 'name': 'wing'}",  # 1
    "{'ClassName': 'star.common.GlobalParameterManager', 'Parent': 1L, 'Keys': [3L]}",  # 2
    "{'ClassName': 'star.common.ScalarGlobalParameter', 'PresentationName': 'Speed', 'Parent': 2L, 'Quantity': 4L}",  # 3
    "{'ClassName': 'star.common.ScalarPhysicalQuantity', 'Parent': 3L, 'Value': 50.0, 'Units': 5L, "
    "'FunctionExpression': 6L}",  # 4
    "{'ClassName': 'star.common.Units', 'PresentationName': 'm/s'}",  # 5
    "{'ClassName': 'star.common.FunctionExpression', 'Parent': 4L, 'Definition': ''}",  # 6
    "{'ClassName': 'star.common.RegionManager', 'Parent': 1L, 'Keys': [8L]}",  # 7
    "{'ClassName': 'star.common.Region', 'PresentationName': 'Air', 'Parent': 7L, 'BoundaryManager': 9L}",  # 8
    "{'ClassName': 'star.common.BoundaryManager', 'Parent': 8L, 'Keys': [10L, 11L]}",  # 9
    "{'ClassName': 'star.common.Boundary', 'PresentationName': 'inlet', 'Parent': 9L, 'FaceCount': 12L, "
    "'VelocityProfile': 12L, 'Parts': 22L}",  # 10
    "{'ClassName': 'star.common.Boundary', 'PresentationName': 'wall', 'Parent': 9L, 'FaceCount': 40L}",  # 11
    "{'ClassName': 'star.common.VelocityProfile', 'Parent': 10L, 'Method': 13L}",  # 12
    "{'ClassName': 'star.common.ConstantScalarProfileMethod', 'Parent': 12L, 'Quantity': 14L}",  # 13
    "{'ClassName': 'star.common.ScalarPhysicalQuantity', 'Parent': 13L, 'Definition': '${Speed}', 'Value': 50.0, "
    "'Units': 5L}",  # 14
    "{'ClassName': 'star.common.ContinuumManager', 'Parent': 1L, 'Keys': [16L]}",  # 15
    "{'ClassName': 'star.common.PhysicsContinuum', 'PresentationName': 'Physics 1', 'Parent': 15L}",  # 16
    "{'ClassName': 'star.flow.SegregatedFlowModel', 'PresentationName': 'Segregated Flow', 'Parent': 16L, "
    "'UpwindOption': 18L, 'Seniority': 4, 'Gradients': 19L}",  # 17
    "{'ClassName': 'star.flow.FlowUpwindOption', 'Parent': 17L, 'Selected': 1}",  # 18
    "{'ClassName': 'star.common.Gradients', 'Limiter': 0.25, 'dataKey': 900L}",  # 19: no parent
    "{'ClassName': 'star.vis.SceneManager', 'Parent': 1L}",  # 20
    "{'ClassName': 'star.vis.Scene', 'PresentationName': 'Mesh', 'Parent': 20L, 'ExportWidth': 800}",  # 21
    "{'ClassName': 'star.common.PartGroup', 'Parent': 10L, 'Keys': [8L, 16L]}",  # 22
    "{'ClassName': 'star.common.SimulationIterator', 'Parent': 1L, 'CurrentIteration': 100}",  # 23
    "{'ClassName': 'star.common.SegregatedSolver', 'Parent': 17L, 'Relaxation': [0.5, 0.0], 'Models': [17L]}",  # 24
]


def sim(tmp_path, name, *changes, extra=(), version=VERSION):
    """BASE after replacing text in some records; changes are (record number, old, new)."""
    lines = list(BASE)
    for r, old, new in changes:
        assert old in lines[r - 1]
        lines[r - 1] = lines[r - 1].replace(old, new)
    return SimFile(build_sim(tmp_path / f"{name}.sim", [version, "", version, *lines, *extra]))


def run(tmp_path, *changes, extra=(), version=VERSION, **kw):
    return compare.compare(sim(tmp_path, "a"), sim(tmp_path, "b", *changes, extra=extra, version=version), **kw)


def rows(out, key="changed"):
    return [(row["object"], row.get("setting"), row.get("a"), row.get("b")) for row in out[key]]


def test_a_file_is_equal_to_itself(tmp_path):
    out = run(tmp_path)
    assert set(out["total"].values()) == {0} and out["not_shown"] == {} and "note" not in out


def test_parameter_and_the_value_that_follows_from_it(tmp_path):
    out = run(tmp_path, (4, "50.0", "60.0"), (14, "50.0", "60.0"))
    assert rows(out) == [("GlobalParameterManager > Speed", "value", {"value": 50.0, "units": "m/s"},
                          {"value": 60.0, "units": "m/s"})]
    assert out["recalculated"] == [{"object": "RegionManager > Air > inlet > VelocityProfile", "definition": "${Speed}",
                                    "units": "m/s", "a": 50.0, "b": 60.0}]


def test_a_new_expression_is_a_change(tmp_path):
    out = run(tmp_path, (14, "${Speed}", "2*${Speed}"))
    assert rows(out)[0][2:] == ({"value": 50.0, "units": "m/s", "definition": "${Speed}"},
                                {"value": 50.0, "units": "m/s", "definition": "2*${Speed}"})


def test_objects_in_one_file_come_with_what_they_hold(tmp_path):
    out = run(tmp_path, extra=[
        "{'ClassName': 'star.turbulence.TurbulentModel', 'PresentationName': 'Turbulent', 'Parent': 16L}",
        "{'ClassName': 'star.turbulence.Intensity', 'Parent': 25L}",
        "{'ClassName': 'star.common.Boundary', 'PresentationName': 'wall', 'Parent': 9L}"])
    assert out["only_in_b"] == [
        {"object": "ContinuumManager > Physics 1 > Turbulent", "class": "TurbulentModel", "record": 25, "objects_inside": 1},
        {"object": "RegionManager > Air > wall #2", "class": "Boundary", "record": 27, "objects_inside": 0}]
    assert out["only_in_a"] == [] and out["total"]["only_in_b"] == 2


def test_results_scenes_and_numbering_are_counted_not_shown(tmp_path):
    changes = [(10, "'FaceCount': 12L", "'FaceCount': 13L"), (17, "'Seniority': 4", "'Seniority': 9"),
               (19, "900L", "950L"), (21, "800", "900"), (23, "100", "200"), (24, "[17L]", "[]")]
    out = run(tmp_path, *changes)
    assert rows(out) == []
    assert out["not_shown"] == {"results and run state": 2, "numbering and internal data": 2, "scenes, plots and views": 1}
    everything = run(tmp_path, *changes, show_all=True)
    assert everything["not_shown"] == {} and everything["total"]["changed"] == 6


def test_an_object_without_parent_is_compared_where_it_is_used(tmp_path):
    out = run(tmp_path, (19, "0.25", "0.5"))
    assert rows(out) == [("ContinuumManager > Physics 1 > Segregated Flow", "Gradients", {"Limiter": 0.25}, {"Limiter": 0.5})]


def test_only_the_items_of_a_list_that_differ(tmp_path):
    out = run(tmp_path, (22, "[8L, 16L]", "[8L, 11L]"))
    assert rows(out) == [("RegionManager > Air > inlet > Parts", "Keys", ["ContinuumManager > Physics 1"],
                          ["RegionManager > Air > wall"])]
    assert run(tmp_path, (22, "[8L, 16L]", "[16L, 8L]"))["not_shown"] == {"order of a list": 1}


def test_an_item_repeated_in_a_list_is_not_its_order(tmp_path):
    assert rows(run(tmp_path, (22, "[8L, 16L]", "[8L, 16L, 16L]"))) == [
        ("RegionManager > Air > inlet > Parts", "Keys", [], ["ContinuumManager > Physics 1"])]


def test_other_units_with_the_same_expression_are_a_change(tmp_path):
    km = "{'ClassName': 'star.common.Units', 'PresentationName': 'km/h'}"
    out = run(tmp_path, (14, "'Units': 5L", "'Units': 25L"), extra=[km])
    assert out["recalculated"] == [] and [(r["a"]["units"], r["b"]["units"]) for r in out["changed"]] == [("m/s", "km/h")]


@pytest.mark.parametrize("field, shown", [("AutomaticSurfaceRepairMinimumIsolatedSurfaceFaceCount", 1), ("FaceCount", 0),
                                          ("value", 1)])
def test_a_count_that_the_user_sets_is_not_a_result(tmp_path, field, shown):
    out = compare.compare(sim(tmp_path, "c", (11, "'FaceCount': 40L", f"'{field}': 40")),
                          sim(tmp_path, "d", (11, "'FaceCount': 40L", f"'{field}': 41")))
    assert len(out["changed"]) == shown


def test_a_field_called_value_is_not_a_quantity(tmp_path):
    a, b = (sim(tmp_path, n, (11, "'FaceCount': 40L", f"'value': {{'definition': 'x', 'k': {k}}}")) for n, k in (("a", 1), ("b", 2)))
    assert rows(compare.compare(a, b)) == [("RegionManager > Air > wall", "value", {"k": 1}, {"k": 2})]


@pytest.mark.parametrize("swap", [False, True])
def test_a_quantity_against_a_field_called_value(tmp_path, swap):
    other = (14, "'Definition': '${Speed}', 'Value': 50.0, 'Units': 5L", "'value': {'definition': '${Speed}', 'k': 1}")
    pair = [sim(tmp_path, "a"), sim(tmp_path, "b", other)]
    out = compare.compare(*(pair[::-1] if swap else pair), show_all=True)
    assert out["recalculated"] == [] and "value" in {r["setting"] for r in out["changed"]}


@pytest.mark.parametrize("field", ["Foo", "value"])
def test_a_key_that_only_one_version_writes(tmp_path, field):
    a = sim(tmp_path, "a", (11, "'FaceCount': 40L", f"'{field}': {{'k': 1}}"))
    b = sim(tmp_path, "b", (11, "'FaceCount': 40L", f"'{field}': {{'k': 1, 'new': 7}}"), version=VERSION.replace("2502", "2510"))
    assert rows(compare.compare(a, b)) == []


def test_an_object_under_one_without_parent_is_compared_where_it_is_used(tmp_path):
    extra = ["{'ClassName': 'star.common.Outer', 'Inner': 26L}", "{'ClassName': 'star.common.Inner', 'Parent': 25L, 'Limit': 1}"]
    use = (17, "'Seniority': 4", "'Extra': 25L")
    out = compare.compare(sim(tmp_path, "a", use, extra=extra), sim(tmp_path, "b", use, extra=[extra[0], extra[1].replace("1}", "2}")]))
    assert rows(out) == [("ContinuumManager > Physics 1 > Segregated Flow", "Extra", {"Inner": {"Limit": 1}}, {"Inner": {"Limit": 2}})]


def test_field_functions_of_the_user_are_setup(tmp_path):
    def functions(cls, selected):
        return ["{'ClassName': 'star.common.FieldFunctionManager', 'Parent': 1L}",
                f"{{'ClassName': 'star.common.{cls}', 'PresentationName': 'f', 'Parent': 25L, 'Definition': '{selected}'}}",
                f"{{'ClassName': 'star.common.FieldFunctionTypeOption', 'Parent': 26L, 'Selected': {selected}}}",
                f"{{'ClassName': 'star.common.FunctionExpression', 'Parent': 26L, 'Definition': '{selected}'}}"]
    for cls, shown in (("UserFieldFunction", ["Definition", "Selected"]), ("PrimitiveFieldFunction", [])):
        out = compare.compare(sim(tmp_path, "a", extra=functions(cls, 0)), sim(tmp_path, "b", extra=functions(cls, 1)))
        assert [r["setting"] for r in out["changed"]] == shown
        assert out["not_shown"] == ({} if shown else {"field functions that STAR-CCM+ creates": 2})


def test_records_that_cannot_be_read_are_counted(tmp_path):
    assert run(tmp_path, (21, "800", "oops"))["unreadable_records"] == 1


def test_rounding_is_not_a_change(tmp_path):
    assert rows(run(tmp_path, (24, "[0.5, 0.0]", "[0.5000000000000001, 3e-17]"))) == []
    assert len(rows(run(tmp_path, (24, "[0.5, 0.0]", "[0.5, 0.001]")))) == 1


def test_another_class_is_one_row(tmp_path):
    out = run(tmp_path, (12, "VelocityProfile', ", "MassFlowProfile', 'Extra': 1, "))
    assert [r[1:] for r in rows(out)] == [("class", "VelocityProfile", "MassFlowProfile")]
    assert out["not_shown"] == {"fields of an object that is now of another class": 1}


def test_fields_of_another_version(tmp_path):
    out = run(tmp_path, (11, "'FaceCount'", "'NewField': 1, 'FaceCount'"), version=VERSION.replace("2502", "2510"))
    assert rows(out) == [] and out["not_shown"] == {"fields that only one of the two versions writes": 1}
    assert "different versions" in out["note"]


def test_pattern_limit_and_offset(tmp_path):
    changes = [(4, "50.0", "60.0"), (18, "'Selected': 1", "'Selected': 2"), (24, "0.5", "0.7")]
    assert [r[0] for r in rows(run(tmp_path, *changes, pattern="physics.*option"))] == [
        "ContinuumManager > Physics 1 > Segregated Flow > UpwindOption"]
    pages = [run(tmp_path, *changes, limit=1, offset=i) for i in range(3)]
    assert [p["has_more"] for p in pages] == [True, True, False]
    assert len({str(rows(p)) for p in pages}) == 3


def test_tool_names_the_options(tmp_path, monkeypatch):
    monkeypatch.setattr(server.docs, "option_names", lambda cls: {1: "FIRST_ORDER"} if cls == "FlowUpwindOption" else None)
    a, b = sim(tmp_path, "a").path, sim(tmp_path, "b", (18, "'Selected': 1", "'Selected': 2")).path
    row, = json.loads(asyncio.run(server.starccm_sim_compare(a, b)))["changed"]
    assert (row["a"], row["a_option"], row["b"], row["b_option"]) == (1, "FIRST_ORDER", 2, "index 2")


def test_missing_file_is_an_error(tmp_path):
    with pytest.raises(server.ToolError, match="No such file"):
        asyncio.run(server.starccm_sim_compare(sim(tmp_path, "a").path, str(tmp_path / "none.sim")))
