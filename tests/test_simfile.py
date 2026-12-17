# starccm-mcp
# © 2026 RHerAle
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms under section 7 of the GPL apply: see NOTICE.
import pytest
from conftest import STATE, build_sim

from starccm_mcp import simfile


def test_overview(sim_path):
    o = simfile.overview(simfile.open_sim(str(sim_path)))
    assert o["simulation"] == "demo"
    assert o["saved_with"] == "2502.0001 (20.02.008)"
    assert o["parallel"] is True
    assert o["current_iteration"] == 3
    assert o["volume_mesh"]["cells"] == 1234
    assert o["regions"] == ["fluid"]
    assert o["monitors"] == ["CD Monitor", "Continuity", "Energy", "Tke", "CL Monitor"]
    crit = o["stopping_criteria"][0]
    assert crit["used"] is True and crit["satisfied"] is False
    assert crit["settings"]["MaximumNumberSteps"]["value"] == 1000.0
    assert o["save_history"] == ["Sun Nov  8 2026\n\nSaved Simulation as demo.sim"]


def test_parameters(sim_path):
    assert simfile.parameters(simfile.open_sim(str(sim_path))) == [
        {"name": "M", "type": "ScalarGlobalParameter", "value": 0.7, "units": ""}]


def test_boundaries(sim_path):
    (b,) = simfile.boundaries(simfile.open_sim(str(sim_path)))
    assert (b["region"], b["name"], b["type"]) == ("fluid", "inlet", "FreeStreamBoundary")
    assert b["options_selected_index"] == {"FlowDirectionOption": 1}
    assert b["values"]["MachNumberProfile"] == {"method": "ConstantScalarProfileMethod", "value": 0.7, "units": "",
                                                "definition": "${M}"}
    assert simfile.boundaries(simfile.open_sim(str(sim_path)), region="other") == []


def test_monitor_series(sim_path):
    sim = simfile.open_sim(str(sim_path))
    assert simfile.monitors(sim)[0]["report"] == "CD"
    s = simfile.monitor_series(sim, "cd monitor", last=2)
    assert s["x"] == [2.0, 3.0]
    assert s["y_raw"]["YAxisData"] == [0.25, 0.125]
    with pytest.raises(KeyError):
        simfile.monitor_series(sim, "nope")


def test_residuals_raw_and_normalized(sim_path):
    """The .sim stores raw residuals; with auto normalization the plot divides them by the stored factor."""
    sim = simfile.open_sim(str(sim_path))
    mons = {m["name"]: m for m in simfile.monitors(sim)}
    cont = mons["Continuity"]
    assert (cont["current_value_raw"], cont["normalization"], cont["normalization_factor"]) == (0.125, "auto", 0.5)
    assert cont["current_value_normalized"] == 0.25
    s = simfile.monitor_series(sim, "Continuity", last=3)
    assert s["y_raw"]["YAxisData"] == [0.5, 0.25, 0.125]
    assert s["y_normalized"]["YAxisData"] == [1.0, 0.5, 0.25]
    # Labelled only: factor not set yet, manual, off, and a monitor with no normalization fields.
    for name, kind in (("Energy", "auto"), ("Tke", "manual"), ("CL Monitor", "off"), ("CD Monitor", None)):
        m = mons[name]
        assert (m["normalization"], m["normalization_factor"], m["current_value_normalized"]) == (kind, None, None)
        assert simfile.monitor_series(sim, name)["y_normalized"] is None
    assert mons["Energy"]["current_value_raw"] == 0.125


def test_find_and_settings(sim_path):
    sim = simfile.open_sim(str(sim_path))
    hits = simfile.find(sim, "^CD$")
    assert [h["record"] for h in hits["items"]] == [21]
    assert hits["items"][0]["parent"] == "MonitorManager"
    settings = sim.settings(21, 1)
    assert settings["ReferenceVelocity"] == {"value": 10.0, "units": "m/s", "definition": "${V}"}


def test_counts_are_not_references(sim_path):
    sim = simfile.open_sim(str(sim_path))
    assert sim.settings(27, 1)["CellCount"] == 1234


def test_plain_ints_are_not_references(sim_path):
    """Integers written without L stay numbers even when they equal a record number; L fields still resolve."""
    sim = simfile.open_sim(str(sim_path))
    asym = sim.settings(29, 1)
    assert asym["NumberSamples"] == 23  # record 23 is the StarLog
    assert asym["SteppingCriterionSatisfiedIteration"] == 3
    assert asym["MaxWidth"] == {"value": 0.0001, "units": ""}
    amg = sim.settings(31, 1)
    assert (amg["MaxCycles"], amg["Agglomeration"], amg["GroupSize"]) == (23, 25, 2)
    assert amg["CycleOption"] == {"option": "AMGCycleOption", "selected_index": 0}
    gs = sim.settings(33, 1)
    assert (gs["MaxGSIterations"], gs["MaxGSLevels"]) == (21, 10)
    assert sim.settings(34, 1)["NCyclesHistory"] == [2, 2, 2]


def test_l_integers_that_are_counts_or_references(tmp_path):
    """StartIteration with L is a reference, unlike a count, even one that equals a record number."""
    amg = next(i for i, s in enumerate(STATE) if "AMGLinearSolver" in s)
    state = [*STATE]
    state[amg] = state[amg].replace("'GroupSize': 2", "'StartIteration': 25L, 'FaceCount': 25L")
    got = simfile.open_sim(str(build_sim(tmp_path / "c.sim", state))).settings(31, 1)
    assert (got["StartIteration"], got["FaceCount"]) == ({"value": 1000.0, "units": ""}, 25)


def test_overview_criterion_keeps_plain_ints(sim_path):
    o = simfile.overview(simfile.open_sim(str(sim_path)))
    (crit,) = [c for c in o["stopping_criteria"] if c["name"] == "CD Criterion"]
    asym = crit["settings"]["CriterionType"]
    assert asym["object"] == "[MonitorIterationStoppingCriterionAsymptoticType #29]"
    assert (asym["NumberSamples"], asym["SteppingCriterionSatisfiedIteration"]) == (23, 3)
    assert set(crit["settings"]) == {"CriterionType", "Monitor"}  # not the settings of the types that are not in use
    assert crit["settings"]["Monitor"].startswith("CD Monitor")


def test_boundary_type_on_the_boundary_record(sim_2210_path):
    """Layout seen in 2020.2.1, 2021.1.1 and 2210: BoundaryType on the Boundary, no StageableConditionType."""
    (b,) = simfile.boundaries(simfile.open_sim(str(sim_2210_path)))
    assert (b["region"], b["name"], b["type"]) == ("fluid", "inlet", "FreeStreamBoundary")
    assert b["values"]["MachNumberProfile"]["value"] == 0.7


def test_monitor_history_on_the_monitor_record(sim_2210_path):
    """Layout seen in 2021.1.1 and 2210: the monitor's own YAxisData points at the array, no MultiYAxisData."""
    sim = simfile.open_sim(str(sim_2210_path))
    s = simfile.monitor_series(sim, "CD Monitor")
    assert (s["x"], s["y_raw"]) == ([1.0, 2.0, 3.0], {"YAxisData": [0.5, 0.25, 0.125]})
    c = simfile.monitor_series(sim, "Continuity", last=2)
    assert (c["y_raw"], c["y_normalized"]) == ({"YAxisData": [0.25, 0.125]}, {"YAxisData": [0.5, 0.25]})


def test_not_a_sim(tmp_path):
    p = tmp_path / "x.sim"
    p.write_text("hello")
    with pytest.raises(ValueError):
        simfile.open_sim(str(p))
