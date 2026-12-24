from __future__ import annotations

import math

import pytest

from garment_quote_agent.knowledge import KnowledgeCard, LocalKnowledgeBase


def test_store_and_rank_vectors(tmp_path):
    store = LocalKnowledgeBase(tmp_path / "app.db")
    store.replace_all(
        [
            (KnowledgeCard("cotton", "棉", "棉纤维说明", "教材摘要"), [1.0, 0.0, 0.0]),
            (KnowledgeCard("care", "洗护", "洗护标签说明", "规则卡"), [0.0, 1.0, 0.0]),
        ]
    )

    results = store.search([0.9, 0.1, 0.0], limit=1)

    assert store.count() == 2
    assert results[0]["id"] == "cotton"
    assert math.isclose(results[0]["score"], 0.9938837346, rel_tol=1e-8)
    assert results[0]["source"] == "教材摘要"


def test_search_ignores_dimension_mismatch(tmp_path):
    store = LocalKnowledgeBase(tmp_path / "app.db")
    store.replace_all(
        [(KnowledgeCard("bad", "wrong", "wrong dimensions", "source"), [1.0, 0.0])]
    )
    assert store.search([1.0, 0.0, 0.0]) == []


def test_empty_or_zero_query_returns_empty(tmp_path):
    store = LocalKnowledgeBase(tmp_path / "app.db")
    store.replace_all(
        [(KnowledgeCard("one", "one", "text", "source"), [1.0, 0.0])]
    )
    assert store.search([]) == []
    assert store.search([0.0, 0.0]) == []
