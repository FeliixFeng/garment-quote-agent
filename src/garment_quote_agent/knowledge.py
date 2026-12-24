from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class KnowledgeCard:
    id: str
    title: str
    text: str
    source: str


class LocalKnowledgeBase:
    """Tiny SQLite-backed exact vector search; no external vector database."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS knowledge (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    text TEXT NOT NULL,
                    source TEXT NOT NULL,
                    embedding TEXT NOT NULL
                )"""
            )

    def _connect(self):
        import sqlite3

        return sqlite3.connect(self.db_path)

    def replace_all(self, rows: list[tuple[KnowledgeCard, list[float]]]) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM knowledge")
            db.executemany(
                "INSERT INTO knowledge(id,title,text,source,embedding) VALUES(?,?,?,?,?)",
                [
                    (card.id, card.title, card.text, card.source, json.dumps(vector))
                    for card, vector in rows
                ],
            )

    def count(self) -> int:
        with self._connect() as db:
            return db.execute("SELECT COUNT(*) FROM knowledge").fetchone()[0]

    def search(self, query_vector: list[float], limit: int = 3) -> list[dict[str, Any]]:
        if not query_vector:
            return []
        if not all(math.isfinite(x) for x in query_vector):
            raise ValueError("query embedding must contain finite values")
        query_norm = math.sqrt(sum(x * x for x in query_vector))
        if query_norm == 0:
            return []
        with self._connect() as db:
            rows = db.execute(
                "SELECT id,title,text,source,embedding FROM knowledge"
            ).fetchall()
        scored = []
        for card_id, title, text, source, raw_vector in rows:
            vector = json.loads(raw_vector)
            if len(vector) != len(query_vector):
                continue
            norm = math.sqrt(sum(x * x for x in vector))
            if norm == 0:
                continue
            score = sum(a * b for a, b in zip(query_vector, vector)) / (query_norm * norm)
            scored.append(
                {"id": card_id, "title": title, "text": text, "source": source, "score": score}
            )
        return sorted(scored, key=lambda item: item["score"], reverse=True)[:limit]
