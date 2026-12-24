from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from .config import ROOT


@lru_cache(maxsize=1)
def demo_products() -> list[dict[str, Any]]:
    path = ROOT / "data" / "products.json"
    return json.loads(path.read_text(encoding="utf-8"))


def compare_demo_products(
    budget: float | None = None,
    occasion: str | None = None,
    keywords: list[str] | None = None,
    limit: int = 4,
) -> list[dict[str, Any]]:
    """Transparent keyword/budget filtering over synthetic classroom products."""
    query_words = [word.casefold() for word in (keywords or []) if word.strip()]
    if occasion and occasion.strip():
        query_words.append(occasion.casefold())
    ranked = []
    for product in demo_products():
        if budget is None:
            budget_status = "not_provided"
        elif product["price"] > budget:
            budget_status = "over_budget"
        else:
            budget_status = "within_budget"
        over_budget = budget_status == "over_budget"
        searchable = " ".join(
            [product["name"], product["fiber"], product["care"], *product["tags"]]
        ).casefold()
        matched = [word for word in query_words if word in searchable]
        score = len(matched)
        if budget is not None and not over_budget:
            score += 1
        ranked.append(
            {
                **product,
                "over_budget": over_budget,
                "budget_status": budget_status,
                "matched_keywords": matched,
                "match_score": score,
            }
        )
    ranked.sort(key=lambda item: (item["over_budget"], -item["match_score"], item["price"]))
    return ranked[: max(0, min(limit, 8))]


def lookup_care_symbol(symbol: str) -> dict[str, str] | None:
    """Return a matching local care-symbol knowledge card by explicit ID/keyword."""
    needle = symbol.strip().casefold()
    if not needle:
        return None
    cards = json.loads((ROOT / "data" / "knowledge.json").read_text(encoding="utf-8"))
    for card in cards:
        haystack = f"{card['id']} {card['title']} {card['text']}".casefold()
        if needle in haystack:
            return card
    return None
