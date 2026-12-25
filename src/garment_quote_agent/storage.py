"""SQLite persistence for inspection cases, failed/valid attempts and receipts.

One case is bound to exactly one physical teaching garment (``garment_id``).
Only photos carrying that same garment identity may be recorded in the case.

The inspection DB is intentionally new (`inspection.db`). Old consultation data
in `app.db` is left untouched and is never imported into inspection records.
"""
from __future__ import annotations

import json
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import settings
from .rules import evaluate_advice, validate_observation


class CaseNotFound(LookupError):
    pass


class CaseConflict(RuntimeError):
    pass


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: Path | None = None) -> sqlite3.Connection:
    target = path or settings.database_path
    target.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(target, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA busy_timeout = 10000")
    return db


def initialize(path: Path | None = None) -> None:
    with connect(path) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS inspections (
            id TEXT PRIMARY KEY,
            case_no TEXT NOT NULL UNIQUE,
            garment_id TEXT NOT NULL,
            ruleset_json TEXT NOT NULL,
            status TEXT NOT NULL,
            advice_json TEXT,
            confirmation_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS evidence (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inspection_id TEXT NOT NULL REFERENCES inspections(id),
            garment_id TEXT NOT NULL,
            view TEXT NOT NULL CHECK(view IN ('front','back')),
            quality TEXT NOT NULL CHECK(quality IN ('clear','blurry','partial','unclear')),
            summary TEXT NOT NULL,
            defects_json TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            original_name TEXT NOT NULL,
            stored_name TEXT NOT NULL,
            mime TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            sha256 TEXT NOT NULL,
            observation_model TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_evidence_case ON evidence(inspection_id, id)")
        db.execute("""CREATE TABLE IF NOT EXISTS reports (
            report_no TEXT PRIMARY KEY,
            inspection_id TEXT NOT NULL UNIQUE REFERENCES inspections(id),
            payload_json TEXT NOT NULL,
            archived_at TEXT NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_inspections_updated ON inspections(updated_at DESC)")
        # Older inspection DBs predate garment binding. They are never silently
        # treated as same-garment evidence: every legacy row gets an orphan mark
        # and stays blocked from confirmation until reviewed/migrated explicitly.
        columns = {r["name"] for r in db.execute("PRAGMA table_info(inspections)")}
        evidence_columns = {r["name"] for r in db.execute("PRAGMA table_info(evidence)")}
        if "garment_id" not in evidence_columns:
            # Legacy photo rows never recorded which physical garment they came from.
            db.execute("ALTER TABLE evidence ADD COLUMN garment_id TEXT NOT NULL DEFAULT 'legacy-unbound'")
        if "garment_id" not in columns:
            db.execute("ALTER TABLE inspections ADD COLUMN garment_id TEXT NOT NULL DEFAULT ''")
            db.execute("UPDATE inspections SET garment_id='legacy-unbound'")
            db.execute("""UPDATE inspections SET status='manual_review',
                advice_json=json_set(COALESCE(advice_json,'{}'),
                    '$.advice','manual_review','$.label','转人工现场复核',
                    '$.summary','历史案卷未绑定样衣，正背面同件关系无法核对。转人工现场复核，不能在工作台确认出单。',
                    '$.next_step','由质检员核对实物或按企业流程处理。',
                    '$.can_confirm',json('false'),
                    '$.identity_ok',json('false'),
                    '$.identity_message','历史案卷（旧版无样衣绑定记录）不能证明正背面来自同一件成衣。')
                WHERE status IN ('collecting','awaiting_confirmation')""")


def _loads(raw: str | None) -> Any:
    return json.loads(raw) if raw else None


def _evidence_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"], "garment_id": row["garment_id"], "view": row["view"], "quality": row["quality"],
        "summary": row["summary"], "defects": json.loads(row["defects_json"]),
        "note": row["note"], "original_name": row["original_name"],
        "stored_name": row["stored_name"], "mime": row["mime"], "size_bytes": row["size_bytes"],
        "sha256": row["sha256"], "observation_model": row["observation_model"],
        "created_at": row["created_at"],
        "image_url": f"/api/inspections/{row['inspection_id']}/evidence/{row['id']}/image",
    }


def _case_from_row(db: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    report = db.execute("SELECT report_no FROM reports WHERE inspection_id=?", (row["id"],)).fetchone()
    rows = db.execute("SELECT * FROM evidence WHERE inspection_id=? ORDER BY id", (row["id"],)).fetchall()
    return {
        "id": row["id"], "case_no": row["case_no"], "garment_id": row["garment_id"],
        "status": row["status"], "ruleset": json.loads(row["ruleset_json"]),
        "advice": _loads(row["advice_json"]), "confirmation": _loads(row["confirmation_json"]),
        "evidence": [_evidence_row(e) for e in rows],
        "report_no": report["report_no"] if report else None,
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    }


def get_case(case_id: str, path: Path | None = None) -> dict[str, Any] | None:
    with connect(path) as db:
        row = db.execute("SELECT * FROM inspections WHERE id=?", (case_id,)).fetchone()
        return _case_from_row(db, row) if row else None


def get_by_case_no(case_no: str, path: Path | None = None) -> dict[str, Any] | None:
    with connect(path) as db:
        row = db.execute("SELECT * FROM inspections WHERE case_no=?", (case_no,)).fetchone()
        return _case_from_row(db, row) if row else None


class GarmentIdentityError(ValueError):
    """Raised when a case is not bound to a real teaching garment or a photo's garment differs."""


GARMENT_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"

def garment_code(garment_id: str) -> str:
    """Teaching label printed on the inner neck label: ``SH-101-A`` etc."""
    return f"SH-101-{garment_id.upper()}"


def validate_garment_id(garment_id: Any) -> str:
    if not isinstance(garment_id, str) or not garment_id or garment_id != garment_id.strip():
        raise GarmentIdentityError("必须为此案卷绑定一件具体样衣（例如 A、B、T），不能只绑定到款号。")
    if len(garment_id) > 12 or any(c not in GARMENT_LETTERS for c in garment_id.upper()):
        raise GarmentIdentityError("样衣件号无效：应为单个字母 A–Z（不含易混的 I、O）或合法件号。")
    return garment_id.upper()


def create_case(ruleset: dict[str, Any], garment_id: str, path: Path | None = None) -> dict[str, Any]:
    """Create a case bound to one physical garment. A batch/style number is never enough."""
    garment = validate_garment_id(garment_id)
    now = utcnow()
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    with connect(path) as db:
        for _ in range(5):
            case_id = secrets.token_hex(6)
            case_no = f"ZJ-{day}-{case_id[:6].upper()}"
            try:
                db.execute(
                    "INSERT INTO inspections(id,case_no,garment_id,ruleset_json,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                    (case_id, case_no, garment, json.dumps(ruleset, ensure_ascii=False), "collecting", now, now),
                )
                break
            except sqlite3.IntegrityError as exc:
                if "case_no" not in str(exc):
                    raise
        else:
            raise RuntimeError("无法生成唯一检验编号")
        return _case_from_row(db, db.execute("SELECT * FROM inspections WHERE id=?", (case_id,)).fetchone())


def record_attempt(
    case_id: str, view: str, observation: dict[str, Any], *, ruleset: dict[str, Any],
    metadata: dict[str, Any], garment_id: str | None = None, retrieval: dict[str, Any] | None = None,
    path: Path | None = None,
) -> tuple[dict[str, Any], int]:
    """Atomically add an attempt only to a collecting case and a missing view.

    ``garment_id`` is the garment identity declared for the submitted photo
    (from the teaching sample it came from, or the operator's binding for a
    local photo). It must equal the garment the case is bound to; a mismatch is
    rejected BEFORE any evidence row is written, so a wrong-garment photo can
    never complete coverage or make the case confirmable.

    Rules are re-evaluated from the persisted evidence inside the transaction.
    The model's observation never writes a final disposition or report.
    """
    now = utcnow()
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM inspections WHERE id=?", (case_id,)).fetchone()
        if row is None:
            raise CaseNotFound(case_id)
        if row["status"] == "archived":
            raise CaseConflict("该检验已归档出单，不能追加照片或重新判定。")
        if row["status"] != "collecting":
            raise CaseConflict("当前已形成判定建议，不能追加或替换照片；请质检员核对确认，或按人工现场复核流程处理。")
        bound = row["garment_id"]
        submitted = (garment_id or "").strip().upper() if isinstance(garment_id, str) else ""
        if not bound or bound == "legacy-unbound" or not bound:
            raise CaseConflict("该案卷未绑定具体样衣，无法核对正面与背面是否同一件；请新建并绑定样衣的案卷。")
        if not submitted:
            raise GarmentIdentityError(f"请声明照片所属的成衣件号（本案卷绑定样衣 {bound}），无法确认同一件的照片不能入库。")
        if submitted != bound.upper():
            raise GarmentIdentityError(
                f"正背面必须来自同一件样衣：本案卷绑定样衣 {bound}（内领标 {garment_code(bound)}），"
                f"但所提交照片属于样衣 {submitted}。该照片未入库、不计入有效证据，也不能进入人工确认；"
                f"请补拍样衣 {bound} 对应视角的照片，或另建案卷重新绑定样衣 {submitted}。"
            )
        # Re-validate at the persistence boundary too: unusable photos cannot carry
        # guessed defects into the case, even if a caller bypassed the LLM validator.
        observation = validate_observation(observation)
        if db.execute("SELECT 1 FROM evidence WHERE inspection_id=? AND view=? AND quality='clear'", (case_id, view)).fetchone():
            raise CaseConflict("该视角已有清晰有效照片，不重复采集；请补拍尚缺的视角。")
        if observation["quality"] != "clear" and db.execute(
            "SELECT 1 FROM evidence WHERE inspection_id=? AND view=? AND quality!='clear'", (case_id, view)
        ).fetchone():
            raise CaseConflict("该视角已有一次质量不足的照片，请先重拍新照片；同一照片不会重复入库。")
        cursor = db.execute(
            """INSERT INTO evidence(inspection_id,garment_id,view,quality,summary,defects_json,note,original_name,stored_name,
               mime,size_bytes,sha256,observation_model,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (case_id, submitted, view, observation["quality"], observation["summary"],
             json.dumps(observation["defects"], ensure_ascii=False), metadata.get("note", ""),
             metadata["original_name"], metadata["stored_name"], metadata["mime"], metadata["size_bytes"],
             metadata["sha256"], metadata.get("observation_model", ""), now),
        )
        attempt_id = int(cursor.lastrowid)
        evidence = [dict(r) | {"defects": json.loads(r["defects_json"])} for r in db.execute(
            "SELECT * FROM evidence WHERE inspection_id=? ORDER BY id", (case_id,)).fetchall()]
        advice = evaluate_advice(ruleset, evidence, garment_id=bound)
        if not advice.get("identity_ok", True):
            # Defensive: every persisted row already matched the bound garment.
            raise CaseConflict("正背面证据未通过同件校验，不能形成可确认出单的建议。")
        # Retrieval is supplementary and never changes the advice. Use it only
        # if the graph computed it for this exact deterministic verdict.
        if retrieval:
            if retrieval.get("for_advice") == advice["advice"]:
                advice["retrieval"] = {k: v for k, v in retrieval.items() if k != "for_advice"}
            else:
                advice["retrieval"] = {"status": "degraded", "cards": [], "message": "规则卡检索未对应本次结论；仅展示本地确定性规则依据。"}
        if advice["advice"] in ("awaiting_evidence", "manual_review"):
            status = advice["advice"].replace("awaiting_evidence", "collecting")
        else:
            status = "awaiting_confirmation"
        db.execute("UPDATE inspections SET status=?, advice_json=?, updated_at=? WHERE id=?",
                   (status, json.dumps(advice, ensure_ascii=False), now, case_id))
        result = _case_from_row(db, db.execute("SELECT * FROM inspections WHERE id=?", (case_id,)).fetchone())
        db.commit()
        return result, attempt_id


def list_cases(*, query: str = "", status: str = "", limit: int = 100, path: Path | None = None) -> dict[str, Any]:
    limit = max(1, min(int(limit), 200))
    needle = f"%{query.strip()}%"
    with connect(path) as db:
        counts = {key: 0 for key in ("collecting", "manual_review", "awaiting_confirmation", "archived")}
        for r in db.execute("SELECT status, COUNT(*) AS n FROM inspections GROUP BY status"):
            counts[r["status"]] = r["n"]
        # Initial counts are global. Filtered result count is returned as `total`.
        rows = db.execute(
            """SELECT i.id, i.case_no, i.garment_id, i.status, i.created_at, i.updated_at, i.advice_json, i.confirmation_json,
                      i.ruleset_json, r.report_no,
                      (SELECT COUNT(*) FROM evidence e WHERE e.inspection_id=i.id AND e.quality='clear') AS valid_count,
                      (SELECT COUNT(*) FROM evidence e WHERE e.inspection_id=i.id) AS attempts
               FROM inspections i LEFT JOIN reports r ON r.inspection_id=i.id
               WHERE (?='' OR i.status=?) AND (i.case_no LIKE ? OR
                     i.garment_id LIKE ? OR COALESCE(i.confirmation_json,'') LIKE ? OR COALESCE(r.report_no,'') LIKE ?)
               ORDER BY i.updated_at DESC, i.rowid DESC LIMIT ?""",
            (status, status, needle, needle, needle, needle, limit),
        ).fetchall()
    items = []
    for row in rows:
        rules = json.loads(row["ruleset_json"])
        advice = _loads(row["advice_json"]) or {}
        confirmation = _loads(row["confirmation_json"])
        items.append({
            "id": row["id"], "case_no": row["case_no"], "garment_id": row["garment_id"],
            "garment_code": garment_code(row["garment_id"]) if row["garment_id"] not in ("", "legacy-unbound") else None,
            "status": row["status"],
            "created_at": row["created_at"], "updated_at": row["updated_at"],
            "order": rules["order"], "advice": advice.get("advice"), "advice_label": advice.get("label"),
            "summary": advice.get("summary", "已受理，等待提交第一张取证照片。"),
            "valid_count": row["valid_count"], "attempts": row["attempts"],
            "confirmation": confirmation, "report_no": row["report_no"],
        })
    return {"items": items, "total": len(items), "counts": counts}


def confirm_case(
    case_id: str, *, decision: str, confirmer: str, reason: str, path: Path | None = None,
) -> dict[str, Any]:
    """Archive exactly once. Storage and DB constraints are the last line of defense."""
    from .rules import DECISIONS, needs_confirmation_reason, present_case

    now = utcnow()
    with connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM inspections WHERE id=?", (case_id,)).fetchone()
        if row is None:
            raise CaseNotFound(case_id)
        if row["status"] == "archived":
            raise CaseConflict("该检验已确认归档，处置单不可改写或重复确认。")
        case = _case_from_row(db, row)
        advice = case["advice"] or {}
        if row["status"] == "collecting" or advice.get("advice") == "awaiting_evidence":
            raise CaseConflict("证据尚未齐全，待补证状态不能确认出单。")
        if row["status"] == "manual_review" or advice.get("advice") == "manual_review":
            raise CaseConflict("该案卷需转人工现场复核，当前工作台不能直接确认出单。")
        if row["status"] != "awaiting_confirmation" or not advice.get("can_confirm"):
            raise CaseConflict("当前证据尚未形成可确认的建议，不能出单。")
        if not advice.get("identity_ok") or not row["garment_id"] or row["garment_id"] == "legacy-unbound":
            raise CaseConflict("正背面同件校验未通过或案卷未绑定样衣，不能确认出单；请转人工现场复核或新建绑定样衣的案卷。")
        if decision not in DECISIONS:
            raise ValueError("实际处置只能是返工、降级或放行。")
        name, explanation = confirmer.strip(), reason.strip()
        if not name:
            raise ValueError("请填写确认人姓名。")
        special = needs_confirmation_reason(advice["advice"], decision, explanation)
        if special:
            raise ValueError(special)
        if not explanation:
            raise ValueError("请填写核对情况或处置理由；人工改判和降级须另写清依据。")
        if len(name) > 40 or len(explanation) > 600:
            raise ValueError("确认人姓名不超过 40 字，理由不超过 600 字。")
        report_no = "ZJQC-" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + secrets.token_hex(3).upper()
        while db.execute("SELECT 1 FROM reports WHERE report_no=?", (report_no,)).fetchone():
            report_no = "ZJQC-" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + secrets.token_hex(3).upper()
        confirmation = {
            "confirmer": name, "decision": decision, "reason": explanation,
            "confirmed_at": now, "changed_from_advice": decision != advice["advice"],
            "decision_label": next(x["label"] for x in case["ruleset"]["dispositions"] if x["id"] == decision),
        }
        # Persist the complete named snapshot. Archived rendering reads ONLY the report payload.
        base = dict(case)
        base["status"] = "archived"
        base["confirmation"] = confirmation
        base["advice"] = advice
        base["report_no"] = report_no
        base["updated_at"] = now
        payload = present_case(base, archived=True)
        payload["archived_at"] = now
        db.execute("INSERT INTO reports(report_no,inspection_id,payload_json,archived_at) VALUES(?,?,?,?)",
                   (report_no, case_id, json.dumps(payload, ensure_ascii=False), now))
        db.execute("UPDATE inspections SET status='archived', confirmation_json=?, updated_at=? WHERE id=?",
                   (json.dumps(confirmation, ensure_ascii=False), now, case_id))
        db.commit()
    return {"report_no": report_no, "case": get_case(case_id, path=path)}


def get_report(report_no: str, path: Path | None = None) -> dict[str, Any] | None:
    with connect(path) as db:
        row = db.execute("SELECT payload_json FROM reports WHERE report_no=?", (report_no,)).fetchone()
    return json.loads(row["payload_json"]) if row else None


def get_evidence_file_info(case_id: str, evidence_id: int, path: Path | None = None) -> dict[str, Any] | None:
    with connect(path) as db:
        row = db.execute("SELECT * FROM evidence WHERE inspection_id=? AND id=?", (case_id, evidence_id)).fetchone()
    return dict(row) if row else None
