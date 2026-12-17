# starccm-mcp
# © 2026 RHerAle
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms under section 7 of the GPL apply: see NOTICE.
"""The guide and the README cover every tool, and the files for publishing agree with each other."""
import asyncio
import json
import re
from pathlib import Path

import pytest

from starccm_mcp import server

ROOT = Path(__file__).parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")
GUIDE = (ROOT / "docs" / "guide.md").read_text(encoding="utf-8")
TOOLS = {t.name: list(t.input_schema.get("properties", {})) for t in asyncio.run(server.mcp.list_tools())}


@pytest.mark.parametrize("tool", TOOLS)
def test_each_tool_is_documented(tool):
    assert f"`{tool}`" in README
    section = re.search(rf"^### `{tool}`\n(.*?)(?=^##)", GUIDE, re.M | re.S)
    assert section, f"{tool} has no section in docs/guide.md"
    rows = "\n".join(line.split("|")[1] for line in section.group(1).splitlines() if line.startswith("|"))
    assert [p for p in TOOLS[tool] if f"`{p}`" not in rows] == []


def test_the_documents_name_only_tools_that_exist():
    named = set(re.findall(r"\bstarccm_(?:sim|log|docs|api|session|run|server|job|image)\w*\b(?!\*)", README + GUIDE))
    assert {n for n in named if not n.endswith("_")} == set(TOOLS)


def test_links_inside_the_guide():
    anchors = {re.sub(r"[^\w\- ]", "", h.lower()).strip().replace(" ", "-") for h in re.findall(r"^#+ (.*)$", GUIDE, re.M)}
    assert set(re.findall(r"\]\(#([^)]+)\)", GUIDE)) <= anchors


def test_links_of_the_readme_work_on_pypi():
    """PyPI shows the README too, and there a relative link leads nowhere."""
    assert re.findall(r"\]\((?!https?://|#)[^)]*\)", README) == []


def test_files_for_publishing_agree():
    """What the release workflow and the MCP registry check: same version, and the server name in the README."""
    version = re.search(r'^version = "(.*)"$', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)
    registry = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
    assert [registry["version"], registry["packages"][0]["version"]] == [version, version]
    assert f"<!-- mcp-name: {registry['name']} -->" in README
    assert len(registry["description"]) <= 100
