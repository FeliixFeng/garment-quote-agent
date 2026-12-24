from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from .config import settings


def connect(path: Path | None = None) -> sqlite3.Connection:
    target = path or settings.database_path
    target.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(target)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA busy_timeout = 3000")
    return db


def _json_list(value: str | None) -> list[dict[str, Any]]:
    """Read an optional JSON list column; old records predate this field."""
    try:
        parsed = json.loads(value or "[]")
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def initialize(path: Path | None = None) -> None:
    with connect(path) as db:
        db.execute(
            """CREATE TABLE IF NOT EXISTS consultations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_text TEXT NOT NULL,
                assistant_text TEXT NOT NULL,
                image_name TEXT,
                knowledge_json TEXT NOT NULL DEFAULT '[]',
                products_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        db.execute(
            """CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        columns = {row["name"] for row in db.execute("PRAGMA table_info(consultations)")}
        if "session_id" not in columns:
            db.execute("ALTER TABLE consultations ADD COLUMN session_id TEXT")
        if "turn_index" not in columns:
            db.execute("ALTER TABLE consultations ADD COLUMN turn_index INTEGER NOT NULL DEFAULT 1")
        if "products_json" not in columns:
            # Historical answers stay readable with an empty comparison-catalog list.
            db.execute("ALTER TABLE consultations ADD COLUMN products_json TEXT NOT NULL DEFAULT '[]'")
        # Preserve existing one-shot history by migrating each legacy record into its own session.
        rows = db.execute(
            "SELECT id,user_text FROM consultations WHERE session_id IS NULL ORDER BY id"
        ).fetchall()
        for row in rows:
            session_id = uuid.uuid4().hex
            title = row["user_text"].strip()[:80] or "历史咨询"
            db.execute("INSERT INTO sessions(id,title) VALUES(?,?)", (session_id, title))
            db.execute(
                "UPDATE consultations SET session_id = ?, turn_index = 1 WHERE id = ?",
                (session_id, row["id"]),
            )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_consultations_session ON consultations(session_id, id)"
        )


def create_session(title: str = "新咨询") -> dict[str, Any]:
    session_id = uuid.uuid4().hex
    with connect() as db:
        db.execute(
            "INSERT INTO sessions(id,title) VALUES(?,?)",
            (session_id, (title.strip() or "新咨询")[:80]),
        )
        row = db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return dict(row)


def list_sessions(limit: int = 100, query: str = "") -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 200))
    needle = f"%{query.strip()}%"
    with connect() as db:
        rows = db.execute(
            """SELECT s.id, s.title, s.created_at, s.updated_at,
                      COUNT(c.id) AS message_count,
                      (SELECT c2.image_name FROM consultations c2
                       WHERE c2.session_id = s.id AND c2.image_name IS NOT NULL
                       ORDER BY c2.id DESC LIMIT 1) AS image_name
               FROM sessions s LEFT JOIN consultations c ON c.session_id = s.id
               WHERE (? = '%%' OR s.title LIKE ? OR EXISTS (
                   SELECT 1 FROM consultations cx WHERE cx.session_id = s.id AND cx.user_text LIKE ?
               ))
               GROUP BY s.id ORDER BY s.updated_at DESC, s.rowid DESC LIMIT ?""",
            (needle, needle, needle, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def get_session(session_id: str) -> dict[str, Any] | None:
    with connect() as db:
        row = db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return dict(row) if row else None


def rename_session(session_id: str, title: str) -> bool:
    with connect() as db:
        cursor = db.execute(
            "UPDATE sessions SET title = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (title.strip()[:80], session_id),
        )
    return cursor.rowcount > 0


def delete_session(session_id: str) -> bool:
    with connect() as db:
        db.execute("DELETE FROM consultations WHERE session_id = ?", (session_id,))
        cursor = db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
    return cursor.rowcount > 0


def session_messages(session_id: str) -> list[dict[str, Any]]:
    with connect() as db:
        rows = db.execute(
            "SELECT id,user_text,assistant_text,image_name,knowledge_json,products_json,created_at,turn_index "
            "FROM consultations WHERE session_id = ? ORDER BY id ASC",
            (session_id,),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "user_text": row["user_text"],
            "assistant_text": row["assistant_text"],
            "image_name": row["image_name"],
            "knowledge": json.loads(row["knowledge_json"]), "products": _json_list(row["products_json"]),
            "created_at": row["created_at"],
            "turn_index": row["turn_index"],
        }
        for row in rows
    ]


def save_consultation(
    user_text: str,
    assistant_text: str,
    image_name: str | None,
    knowledge: list[dict[str, Any]],
    session_id: str,
    products: list[dict[str, Any]] | None = None,
) -> int:
    with connect() as db:
        if db.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone() is None:
            raise ValueError("咨询会话不存在")
        turn_index = int(
            db.execute(
                "SELECT COALESCE(MAX(turn_index), 0) + 1 FROM consultations WHERE session_id = ?",
                (session_id,),
            ).fetchone()[0]
        )
        cursor = db.execute(
            "INSERT INTO consultations(user_text,assistant_text,image_name,knowledge_json,products_json,session_id,turn_index) "
            "VALUES(?,?,?,?,?,?,?)",
            (user_text, assistant_text, image_name, json.dumps(knowledge, ensure_ascii=False),
             json.dumps(products or [], ensure_ascii=False), session_id, turn_index),
        )
        db.execute("UPDATE sessions SET updated_at = CURRENT_TIMESTAMP WHERE id = ?", (session_id,))
        return int(cursor.lastrowid)


def get_consultation(consultation_id: int) -> dict[str, Any] | None:
    with connect() as db:
        row = db.execute(
            "SELECT id,user_text,assistant_text,image_name,knowledge_json,products_json,created_at,session_id,turn_index "
            "FROM consultations WHERE id = ?",
            (consultation_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"], "user_text": row["user_text"], "assistant_text": row["assistant_text"],
        "image_name": row["image_name"], "knowledge": json.loads(row["knowledge_json"]), "products": _json_list(row["products_json"]),
        "created_at": row["created_at"], "session_id": row["session_id"], "turn_index": row["turn_index"],
    }


def recent_consultations(limit: int = 12) -> list[dict[str, Any]]:
    limit = max(1, min(int(limit), 100))
    with connect() as db:
        rows = db.execute(
            "SELECT id,user_text,assistant_text,image_name,knowledge_json,products_json,created_at,session_id,turn_index "
            "FROM consultations ORDER BY id DESC LIMIT ?", (limit,),
        ).fetchall()
    return [
        {
            "id": row["id"], "user_text": row["user_text"], "assistant_text": row["assistant_text"],
            "image_name": row["image_name"], "knowledge": json.loads(row["knowledge_json"]), "products": _json_list(row["products_json"]),
            "created_at": row["created_at"], "session_id": row["session_id"], "turn_index": row["turn_index"],
        }
        for row in rows
    ]
