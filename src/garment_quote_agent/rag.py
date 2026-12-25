"""Versioned rule-card retrieval, kept separate from deterministic disposition."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .knowledge import KnowledgeCard, LocalKnowledgeBase
from .config import settings
from .services import embed_texts


async def sync_rule_knowledge(db_path: Path, ruleset: dict[str, Any]) -> int:
    """Index only teaching rule cards derived from the same rules JSON."""
    source = f"{ruleset['ruleset']['label']} · 项目教学规则卡（非正式标准）· {settings.embedding_model}"
    cards = [KnowledgeCard(id=item["id"], title=item["title"], text=item["text"], source=source)
             for item in ruleset["knowledge"]]
    store = LocalKnowledgeBase(db_path)
    with store._connect() as db:
        existing = db.execute("SELECT id,title,text,source FROM knowledge ORDER BY id").fetchall()
    if existing == [(c.id, c.title, c.text, source) for c in sorted(cards, key=lambda c: c.id)]:
        return store.count()
    vectors = await embed_texts([f"{card.title}\n{card.text}" for card in cards])
    store.replace_all(list(zip(cards, vectors)))
    return store.count()


async def search_rule_knowledge(
    db_path: Path, query: str, ruleset: dict[str, Any], limit: int = 3,
) -> list[dict[str, Any]]:
    """Return auxiliary card matches; callers must not use scores as verdicts."""
    await sync_rule_knowledge(db_path, ruleset)
    query_vector = (await embed_texts([query]))[0]
    return LocalKnowledgeBase(db_path).search(query_vector, limit=limit)
