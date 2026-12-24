from __future__ import annotations

import json
from pathlib import Path

import httpx

from .config import settings
from .knowledge import KnowledgeCard, LocalKnowledgeBase
from .services import embed_texts


async def ingest_seed_knowledge(db_path: Path) -> int:
    source = Path(__file__).resolve().parents[2] / "data" / "knowledge.json"
    cards = [KnowledgeCard(**item) for item in json.loads(source.read_text(encoding="utf-8"))]
    vectors = await embed_texts([f"{card.title}\n{card.text}" for card in cards])
    store = LocalKnowledgeBase(db_path)
    store.replace_all(list(zip(cards, vectors)))
    return store.count()


async def search_knowledge(db_path: Path, query: str, limit: int = 3) -> list[dict]:
    store = LocalKnowledgeBase(db_path)
    if store.count() == 0:
        await ingest_seed_knowledge(db_path)
    query_vector = (await embed_texts([query]))[0]
    return store.search(query_vector, limit=limit)
