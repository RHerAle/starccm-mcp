# starccm-mcp
# © 2026 RHerAle
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms under section 7 of the GPL apply: see NOTICE.
"""Builds a tiny synthetic .sim with the same layout STAR-CCM+ 2502 writes, so tests need no real files."""
import struct

import pytest

STATE = [
    # record -2 and 0: version records
    "{'ClassName': 'StarVersion', 'PresentationVersion': '2502.0001', 'ReleaseNumber': '20.02.008'}",
    "",
    "{'ClassName': 'StarVersion', 'PresentationVersion': '2502.0001', 'ReleaseNumber': '20.02.008'}",
    "{'ClassName': 'star.common.Simulation', 'name': 'demo', 'parallel': true, 'TaskManager': 0L}",  # 1
    "{'ClassName': 'star.common.SimulationIterator', 'CurrentIteration': 3L}",  # 2
    "{'ClassName': 'star.common.Region', 'PresentationName': 'fluid'}",  # 3
    "{'ClassName': 'star.common.Boundary', 'PresentationName': 'inlet', 'Region': 3L, "
    "'StageableConditionType': 5L, 'Objects': 7L}",  # 4
    "{'ClassName': 'star.common.StageableConditionType', 'BoundaryType': 6L}",  # 5
    "{'ClassName': 'star.flow.FreeStreamBoundary'}",  # 6
    "{'ClassName': 'star.common.ConditionManager', 'Keys': [8L]}",  # 7
    "{'ClassName': 'star.common.ValueManager', 'Keys': [9L, 10L]}",  # 8
    "{'ClassName': 'star.flow.FlowDirectionOption', 'Selected': 1, 'AvailableOptionsVector': [0, 1, 2]}",  # 9
    "{'ClassName': 'star.flow.MachNumberProfile', 'Method': 11L}",  # 10
    "{'ClassName': 'star.common.ConstantScalarProfileMethod', 'Quantity': 12L}",  # 11
    "{'ClassName': 'star.common.ScalarPhysicalQuantity', 'Definition': '${M}', 'Value': 0.7, 'Units': 0L}",  # 12
    "{'ClassName': 'star.common.ScalarGlobalParameter', 'PresentationName': 'M', 'Quantity': 14L}",  # 13
    "{'ClassName': 'star.common.ScalarPhysicalQuantity', 'Value': 0.7, 'Units': 0L}",  # 14
    "{'ClassName': 'star.common.Units', 'PresentationName': 'm/s'}",  # 15
    "{'ClassName': 'star.base.report.MonitorManager', 'Keys': [17L, 35L, 38L, 40L, 42L]}",  # 16
    "{'ClassName': 'star.base.report.ReportMonitor', 'PresentationName': 'CD Monitor', 'XAxisData': 18L, "
    "'MultiYAxisData': 19L, 'Report': 21L}",  # 17
    "{'ClassName': 'MasterArray<Float8>', 'dataKey': XKEYL, 'size': 3L}",  # 18
    "{'ClassName': 'YAxisValues', 'keys': ['YAxisData'], 'values': [20L]}",  # 19
    "{'ClassName': 'MasterArray<Float8>', 'dataKey': YKEYL, 'size': 3L}",  # 20
    "{'ClassName': 'star.flow.ForceCoefficientReport', 'PresentationName': 'CD', 'ReferenceVelocity': 22L, "
    "'Parent': 16L}",  # 21
    "{'ClassName': 'star.common.ScalarPhysicalQuantity', 'Definition': '${V}', 'Value': 10.0, 'Units': 15L}",  # 22
    "{'ClassName': 'star.common.StarLog', 'Log': '\\n----------------------------------------\\nSun Nov  8 2026"
    "\\n\\nSaved Simulation as demo.sim\\n'}",  # 23
    "{'ClassName': 'star.common.StepStoppingCriterion', 'PresentationName': 'Maximum Steps', 'IsUsed': true, "
    "'IsSatisfied': false, 'MaximumNumberSteps': 25L}",  # 24
    "{'ClassName': 'star.common.IntegerValue', 'Quantity': 26L}",  # 25
    "{'ClassName': 'star.common.ScalarPhysicalQuantity', 'Value': 1000.0, 'Units': 0L}",  # 26
    "{'ClassName': 'star.common.FvRepresentation', 'PresentationName': 'Volume Mesh', 'CellCount': 1234L, "
    "'InteriorFaceCount': 5L, 'VertexCount': 6L}",  # 27
    # Integers written without L are plain values, even when they equal a record number (23 is the StarLog,
    # 25 an IntegerValue, 21 the CD report, 2 the SimulationIterator, 3 the Region).
    "{'ClassName': 'star.common.MonitorIterationStoppingCriterion', 'PresentationName': 'CD Criterion', "
    "'IsUsed': true, 'IsSatisfied': false, 'CriterionType': 29L, 'CriterionMinLimitType': 30L, 'Monitor': 17L}",  # 28
    "{'ClassName': 'star.common.MonitorIterationStoppingCriterionAsymptoticType', 'MaxWidth': 30L, "
    "'Normalized': true, 'NumberSamples': 23, 'StartIteration': 0, 'SteppingCriterionSatisfiedIteration': 3}",  # 29
    "{'ClassName': 'star.common.ScalarPhysicalQuantity', 'Value': 0.0001, 'Units': 0L}",  # 30
    "{'ClassName': 'star.common.AMGLinearSolver', 'Agglomeration': 25, 'CycleOption': 32L, 'GroupSize': 2, "
    "'MaxCycles': 23}",  # 31
    "{'ClassName': 'star.common.AMGCycleOption', 'Selected': 0}",  # 32
    "{'ClassName': 'star.common.GridSequencingInit', 'IsEnabled': false, 'MaxGSIterations': 21, "
    "'MaxGSLevels': 10, 'Parent': 31L}",  # 33
    "{'ClassName': 'star.coupledflow.AutomaticCourantNumberControl', 'NCyclesHistory': [2, 2, 2]}",  # 34
    # Residual monitors store raw values; NormalizeFactor points at the normalization in use. They share the
    # history arrays 18 and 20 (raw y = 0.5, 0.25, 0.125).
    "{'ClassName': 'star.common.ResidualMonitor', 'PresentationName': 'Continuity', 'CurrentValue': 0.125, "
    "'XAxisData': 18L, 'MultiYAxisData': 19L, 'NormalizeFactor': 36L, 'NormalizeAutoFactor': 36L, "
    "'NormalizeOption': 37L}",  # 35
    "{'ClassName': 'star.base.report.MonitorNormalizationAutoType', 'MaxProbedSamples': 5, "
    "'NormalizationFactor': 0.5, 'NormalizationIndex': 5}",  # 36
    "{'ClassName': 'star.common.MonitorNormalizeOption', 'Selected': 1}",  # 37
    # Auto normalization whose factor is not set yet (seen in a 2210 file with no stored samples).
    "{'ClassName': 'star.common.ResidualMonitor', 'PresentationName': 'Energy', 'CurrentValue': 0.125, "
    "'XAxisData': 18L, 'MultiYAxisData': 19L, 'NormalizeFactor': 39L}",  # 38
    "{'ClassName': 'star.base.report.MonitorNormalizationAutoType', 'MaxProbedSamples': 0, "
    "'NormalizationFactor': 1.0, 'NormalizationIndex': 5}",  # 39
    "{'ClassName': 'star.common.ResidualMonitor', 'PresentationName': 'Tke', 'CurrentValue': 0.125, "
    "'XAxisData': 18L, 'MultiYAxisData': 19L, 'NormalizeFactor': 41L}",  # 40
    "{'ClassName': 'star.base.report.MonitorNormalizationManualType', 'NormalizationFactor': 2.0}",  # 41
    "{'ClassName': 'star.base.report.ReportMonitor', 'PresentationName': 'CL Monitor', 'XAxisData': 18L, "
    "'MultiYAxisData': 19L, 'NormalizeFactor': 43L}",  # 42
    "{'ClassName': 'star.base.report.MonitorNormalizationOffType'}",  # 43
]

# Layout of files whose StarVersion is 2210 (also seen in 2021.1.1 and 2020.2.1): the Boundary record holds
# BoundaryType itself and has no StageableConditionType. In 2210 and 2021.1.1 a monitor has no MultiYAxisData: its
# own YAxisData points at the history array.
STATE_2210 = [
    "{'ClassName': 'StarVersion', 'PresentationVersion': '2210', 'ReleaseNumber': '17.06.007'}",
    "",
    "{'ClassName': 'StarVersion', 'PresentationVersion': '2210', 'ReleaseNumber': '17.06.007'}",
    *STATE[3:6],
    "{'AllowPerPartValues': false, 'BoundaryType': 6L, 'ClassName': 'star.common.Boundary', 'Index': 18, "
    "'Objects': 7L, 'PresentationName': 'inlet', 'Region': 3L, 'Topology': 0}",  # 4
    *(s.replace("'MultiYAxisData': 19L", "'YAxisData': 20L") for s in STATE[7:]),
]


def build_sim(path, state=STATE):
    head_len = len(b"{'Binary': '', 'ClassName': 'STAR', 'StatePosition': 0000000000L, 'Version': 3}\n")
    arr = lambda vals: (b"{'ClassName': 'Array', 'Type': 'Float8', 'nElements': %dL, 'sizeof<T>': 8}\n" % len(vals)
                        + struct.pack(f"<{len(vals)}d", *vals))
    ax, ay = arr([1.0, 2.0, 3.0]), arr([0.5, 0.25, 0.125])
    xkey, ykey = head_len, head_len + len(ax)
    state = "\n".join(state).replace("XKEY", str(xkey)).replace("YKEY", str(ykey)).encode()
    pos = head_len + len(ax) + len(ay)
    head = b"{'Binary': '', 'ClassName': 'STAR', 'StatePosition': %010dL, 'Version': 3}\n" % pos
    assert len(head) == head_len
    path.write_bytes(head + ax + ay + state + b"\n")
    return path


@pytest.fixture
def sim_path(tmp_path):
    return build_sim(tmp_path / "demo.sim")


@pytest.fixture
def sim_2210_path(tmp_path):
    return build_sim(tmp_path / "demo-2210.sim", STATE_2210)
