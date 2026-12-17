# starccm-mcp
# © 2026 RHerAle
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms under section 7 of the GPL apply: see NOTICE.
"""Search of the user guide, on made-up pages."""
import pytest

from starccm_mcp import docs


@pytest.fixture(autouse=True)
def manual(monkeypatch):
    pages = [{"id": "A", "title": "Alpha wall", "text": "alpha beta"},
             {"id": "B", "title": "Other", "text": "alpha beta gamma"},
             {"id": "C", "title": "None", "text": "delta"}]
    monkeypatch.setattr(docs, "_manual", lambda: pages)


def ids(query, **kw):
    return [h["id"] for h in docs.search_manual(query, **kw)["results"]]


def test_pages_with_every_word_come_alone():
    assert ids("alpha gamma") == ["B"] and ids("beta alpha") == ["A", "B"]
    assert "missing" not in docs.search_manual("alpha gamma")["results"][0]


def test_without_a_full_match_the_closest_pages_come_with_what_they_lack():
    res = docs.search_manual("alpha beta gamma epsilon")
    assert res["total"] == 1 and res["results"][0]["id"] == "B" and res["results"][0]["missing"] == ["epsilon"]
    assert ids("zeta") == [] and ids("zet.", regex=True) == []
