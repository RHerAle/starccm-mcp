# starccm-mcp
# © 2026 RHerAle
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms under section 7 of the GPL apply: see NOTICE.
"""Option labels come from the int constants of the option class, not from the order of <Option>.Type.

The javadoc pages here are invented: same markup as the generated reference, made-up labels and values.
"""
import asyncio
import json

import pytest

from starccm_mcp import docs, paths, server

SIG = ('<div class="member-signature"><span class="annotations"><a href="x.html">@StarField</a>("{label}")\n'
       '</span><span class="modifiers">public static final</span>&nbsp;<span class="return-type">'
       '<a href="FlowDirectionOption.Type.html">FlowDirectionOption.Type</a></span>&nbsp;'
       '<span class="element-name">{name}</span></div>\n')
CONST = ('<div class="col-first even-row-color"><code id="star.flow.FlowDirectionOption.{name}">'
         'public&nbsp;static&nbsp;final&nbsp;int</code></div>\n'
         '<div class="col-second even-row-color"><code><a href="star/flow/FlowDirectionOption.html#{name}">{name}</a>'
         '</code></div>\n<div class="col-last even-row-color"><code>{value}</code></div>\n')
# Declaration order Alpha, Beta, Gamma, Delta; stored values A=0, C=1, B=2; D has no int constant.
DECL = [("Alpha", "A"), ("Beta", "B"), ("Gamma", "C"), ("Delta", "D")]
INTS = {"A": 0, "C": 1, "B": 2}


@pytest.fixture
def javadoc(tmp_path, monkeypatch):
    root = tmp_path / "html"
    (root / "star" / "flow").mkdir(parents=True)
    monkeypatch.setattr(paths, "javadoc_dir", lambda: root)
    monkeypatch.setattr(paths, "install_dir", lambda: tmp_path / "STAR-CCM+test")
    monkeypatch.setattr(paths, "cache_dir", lambda: tmp_path)
    monkeypatch.setattr(docs, "_JAVADOC", None)
    monkeypatch.setattr(docs, "_INT_CONSTANTS", None, raising=False)

    def write(decl=DECL, ints=INTS):
        (root / "star" / "flow" / "FlowDirectionOption.Type.html").write_text(
            "".join(SIG.format(label=lab, name=n) for lab, n in decl), encoding="utf-8")
        (root / "constant-values.html").write_text(
            "".join(CONST.format(name=n, value=v) for n, v in ints.items()), encoding="utf-8")
    return write


def test_labels_follow_int_constants(javadoc):
    javadoc()
    assert docs.option_names("FlowDirectionOption") == {0: "Alpha", 1: "Gamma", 2: "Beta"}


def test_shared_value_gets_no_label(javadoc):
    javadoc(ints={"A": 0, "B": 1, "C": 1})
    assert docs.option_names("FlowDirectionOption") == {0: "Alpha"}


def test_no_int_constants_no_labels(javadoc):
    javadoc(ints={})
    assert docs.option_names("FlowDirectionOption") is None


def test_boundaries_label_by_stored_value(javadoc, sim_path):
    javadoc()  # the demo .sim stores FlowDirectionOption 'Selected': 1
    out = json.loads(asyncio.run(server.starccm_sim_boundaries(str(sim_path))))
    assert out[0]["options"]["FlowDirectionOption"] == "Gamma"


def test_boundaries_index_without_constant(javadoc, sim_path):
    javadoc(ints={"A": 0, "B": 2})
    out = json.loads(asyncio.run(server.starccm_sim_boundaries(str(sim_path))))
    assert out[0]["options"]["FlowDirectionOption"] == "index 1"
