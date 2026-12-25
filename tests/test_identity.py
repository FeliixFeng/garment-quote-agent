"""Same-garment binding: a style number is never enough to combine front/back photos."""
from __future__ import annotations

import asyncio
import json
import sqlite3
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from garment_quote_agent import inspection, main, storage
from garment_quote_agent.rules import evaluate_advice, load_rules
from garment_quote_agent.storage import (
    CaseConflict, GarmentIdentityError, confirm_case, create_case, get_case, initialize,
    record_attempt,
)

RULES = load_rules()
PNG = b"\x89PNG\r\n\x1a\n" + b"identity-test-image"


@pytest.fixture(autouse=True)
def _fresh_storage(tmp_path, monkeypatch):
    db = tmp_path / "default.db"
    patched = replace(storage.settings, database_path=db, evidence_dir=tmp_path / "default-evidence")
    monkeypatch.setattr(storage, "settings", patched)
    monkeypatch.setattr(main, "settings", patched)
    initialize(db)
    yield db


def obs(quality="clear", defects=(), summary="清晰可见。"):
    return {"quality": quality, "summary": summary, "defects": list(defects)}


def meta(name="x.png"):
    return {"note": "", "original_name": name, "stored_name": name, "mime": "image/png",
            "size_bytes": 1, "sha256": "x"}


def test_create_requires_a_concrete_garment_and_normalizes_case():
    with pytest.raises(GarmentIdentityError):
        create_case(RULES, "")
    with pytest.raises(GarmentIdentityError):
        create_case(RULES, "SH-101")
    with pytest.raises(GarmentIdentityError):
        create_case(RULES, "  ")
    with pytest.raises(GarmentIdentityError):
        create_case(RULES, "A ")
    with pytest.raises(GarmentIdentityError):
        create_case(RULES, "AI")
    case = create_case(RULES, "a")
    assert case["garment_id"] == "A" and case["status"] == "collecting"


def test_evidence_requires_match_and_blocks_before_model_or_disk(tmp_path, monkeypatch):
    db, files = tmp_path / "i.db", tmp_path / "evidence"
    patched = replace(storage.settings, database_path=db, evidence_dir=files)
    monkeypatch.setattr(storage, "settings", patched)
    monkeypatch.setattr(main, "settings", patched)
    calls = []

    class Fake:
        async def ainvoke(self, state):
            calls.append(state)
            gid = state["garment_id"]
            attempt = {"view": state["view"], "garment_id": gid, **obs()}
            return {"observation": obs(),
                    "advice": evaluate_advice(state["ruleset"], [*state["existing_evidence"], attempt], garment_id=gid)}

    monkeypatch.setattr(main, "inspection_graph", Fake())
    with TestClient(main.app) as client:
        assert client.post("/api/inspections", json={}).status_code == 422
        assert client.post("/api/inspections", json={"garment_id": ""}).status_code == 422
        assert client.post("/api/inspections", json={"garment_id": "SH-101"}).status_code == 422
        case_id = client.post("/api/inspections", json={"garment_id": "A"}).json()["id"]
        assert client.post("/api/inspections", json={"garment_id": "O"}).status_code == 422

        # No declaration at all: form validation rejects.
        assert client.post(f"/api/inspections/{case_id}/evidence",
                           data={"view": "front", "note": "none"},
                           files={"image": ("a.png", PNG, "image/png")}).status_code == 422
        # Declared B for an A case: rejected before any model call or file write.
        wrong = client.post(f"/api/inspections/{case_id}/evidence",
                            data={"view": "front", "note": "none", "garment_id": "B"},
                            files={"image": ("b.png", PNG, "image/png")})
        assert wrong.status_code == 409 and "同一件样衣" in wrong.json()["detail"]
        assert "A" in wrong.json()["detail"] and "B" in wrong.json()["detail"]
        assert calls == [] and not list(files.iterdir())
        assert client.get(f"/api/inspections/{case_id}").json()["evidence"] == []

        # Correct front A accepted (lowercase declaration normalizes).
        ok = client.post(f"/api/inspections/{case_id}/evidence",
                         data={"view": "front", "note": "none", "garment_id": "a"},
                         files={"image": ("a.png", PNG, "image/png")})
        assert ok.status_code == 200
        attempt = ok.json()["attempt"]
        assert attempt["garment_id"] == "A" and attempt["garment_code"] == "SH-101-A"
        assert len(calls) == 1 and calls[0]["garment_id"] == "A"

        # A different garment's back view fills the missing view but is rejected.
        wrong_back = client.post(f"/api/inspections/{case_id}/evidence",
                                 data={"view": "back", "note": "none", "garment_id": "T"},
                                 files={"image": ("t.png", PNG, "image/png")})
        assert wrong_back.status_code == 409
        assert len(calls) == 1 and len(list(files.iterdir())) == 1
        detail = client.get(f"/api/inspections/{case_id}").json()
        assert detail["status"] == "collecting" and len(detail["evidence"]) == 1
        assert detail["advice"]["advice"] == "awaiting_evidence"
        assert client.post(f"/api/inspections/{case_id}/confirm",
                           json={"decision": "release", "confirmer": "甲", "reason": "强行"}).status_code == 409

        # Correct back A completes; the suggestion is confirmable only after human sign-off.
        back = client.post(f"/api/inspections/{case_id}/evidence",
                           data={"view": "back", "note": "none", "garment_id": "A"},
                           files={"image": ("a2.png", PNG, "image/png")})
        assert back.status_code == 200
        done = back.json()["case"]
        assert done["status"] == "awaiting_confirmation" and done["advice"]["can_confirm"] is True
        assert done["advice"]["identity_ok"] is True and done["advice"]["identity_message"].endswith("SH-101-A）。")
        assert done["identity_ok"] is True and done["garment_code"] == "SH-101-A"
        assert [e["garment_id"] for e in done["evidence"]] == ["A", "A"]
        assert len(list(files.iterdir())) == 2
        assert client.get("/api/samples").json()["items"]


def test_samples_carry_garment_ids_and_grouped_pairs():
    items = main._sample_metadata()
    assert items and all(item.get("garment_id") and item["garment_code"] == f"SH-101-{item['garment_id']}" for item in items)
    pairs = {}
    for item in items:
        pairs.setdefault(item["garment_id"], set()).add(item["view"])
    for gid in ("A", "B", "T", "C", "R", "D", "X"):
        assert pairs[gid] == {"front", "back"}, gid
    assert len({item["file"] for item in items}) == len(items)


def test_rule_engine_identity_is_a_hard_gate(tmp_path):
    # Direct evaluation: a mismatched row never yields a disposition even if defects look severe.
    severe = {"type": "tear_or_hole", "zone": "primary", "severity": "major", "description": "撕裂"}
    mixed = [{"view": "front", "garment_id": "A", **obs(defects=[severe])},
             {"view": "back", "garment_id": "B", **obs()}]
    advice = evaluate_advice(RULES, mixed, garment_id="A")
    assert advice["advice"] == "manual_review" and advice["rule_ids"] == ["ID-01"]
    assert advice["identity_ok"] is False and advice["can_confirm"] is False
    assert advice["evidence_complete"] is False and advice["missing_views"] == []
    assert advice["retrieval"]["status"] == "not_needed" and advice["retrieval"]["cards"] == []
    # No binding at all with rows present is also a hard gate.
    unbound = evaluate_advice(RULES, [{"view": "front", **obs()}, {"view": "back", **obs()}], garment_id="")
    assert unbound["advice"] == "manual_review" and unbound["identity_ok"] is False
    assert unbound["can_confirm"] is False
    # A single mismatched (even blurry) attempt poisons the gate.
    blur_mixed = [{"view": "front", "garment_id": "A", **obs()},
                  {"view": "back", "garment_id": "T", **obs()}]
    assert evaluate_advice(RULES, blur_mixed, garment_id="A")["identity_ok"] is False
    # Matching ids yield the normal rule result, with identity flagged ok.
    good = [{"view": "front", "garment_id": "A", **obs()}, {"view": "back", "garment_id": "A", **obs()}]
    ok = evaluate_advice(RULES, good, garment_id="a")
    assert ok["advice"] == "release" and ok["identity_ok"] is True and ok["rule_ids"] == ["REL-01"]
    # A missing view still withholds any advice; identity status is reported, not an early disposition.
    partial = evaluate_advice(RULES, [{"view": "front", "garment_id": "A", **obs()}], garment_id="A")
    assert partial["advice"] == "awaiting_evidence" and partial["identity_ok"] is True
    # Pure table-level tests without any identity remain rule-only (backward-compatible).
    classic = evaluate_advice(RULES, [{"view": "front", **obs()}, {"view": "back", **obs()}])
    assert classic["advice"] == "release"


def test_storage_rejects_missing_or_foreign_declaration_without_writing(tmp_path):
    path = tmp_path / "i.db"
    initialize(path)
    case = create_case(RULES, "A", path)
    for bad in (None, "", "   ", "B", "T"):
        with pytest.raises(GarmentIdentityError):
            record_attempt(case["id"], "front", obs(), ruleset=RULES, metadata=meta(), garment_id=bad, path=path)
        assert get_case(case["id"], path=path)["evidence"] == []
    # Even an unusable photo declared as another garment is not retained.
    blurry = obs(quality="blurry", summary="失焦")
    with pytest.raises(GarmentIdentityError):
        record_attempt(case["id"], "front", blurry, ruleset=RULES, metadata=meta(), garment_id="B", path=path)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0] == 0
    updated, _ = record_attempt(case["id"], "front", blurry, ruleset=RULES, metadata=meta(), garment_id="A", path=path)
    assert updated["evidence"][0]["garment_id"] == "A" and updated["status"] == "collecting"
    with pytest.raises(GarmentIdentityError):
        record_attempt(case["id"], "front", obs(), ruleset=RULES, metadata=meta("y.png"), garment_id="B", path=path)
    updated, _ = record_attempt(case["id"], "front", obs(), ruleset=RULES, metadata=meta("y.png"), garment_id="A", path=path)
    assert updated["status"] == "collecting" and updated["advice"]["identity_ok"] is True
    assert [e["quality"] for e in updated["evidence"]] == ["blurry", "clear"]


def test_graph_rules_node_carries_garment_into_attempt():
    state = {"view": "front", "garment_id": "A", "ruleset": RULES,
             "observation": obs(), "existing_evidence": []}
    result = asyncio.run(inspection.rules_node(state))
    assert result["advice"]["advice"] == "awaiting_evidence"
    assert result["advice"]["identity_ok"] is True
    bad_state = dict(state, garment_id="")
    bad = asyncio.run(inspection.rules_node(bad_state))
    assert bad["advice"]["advice"] == "manual_review" and bad["advice"]["rule_ids"] == ["ID-01"]


def _legacy_db(path):
    """Create a pre-binding database: inspections without garment_id, evidence without garment_id."""
    initialize(path)
    case = create_case(RULES, "A", path)
    record_attempt(case["id"], "front", obs(), ruleset=RULES, metadata=meta("f.png"), garment_id="A", path=path)
    record_attempt(case["id"], "back", obs(), ruleset=RULES, metadata=meta("b.png"), garment_id="A", path=path)
    rules_json = json.dumps(RULES, ensure_ascii=False)
    advice = {"advice": "release", "label": "建议放行", "summary": "旧规则结论", "rule_ids": ["REL-01"], "rules": [],
              "can_confirm": True, "evidence_complete": True, "missing_views": []}
    # Rebuild as the pre-binding schema (no garment_id on either table).
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=OFF")
        for table in ("reports", "evidence", "inspections"):
            db.execute(f"DROP TABLE {table}")
        db.executescript("""
            CREATE TABLE inspections (
                id TEXT PRIMARY KEY, case_no TEXT NOT NULL UNIQUE, ruleset_json TEXT NOT NULL,
                status TEXT NOT NULL, advice_json TEXT, confirmation_json TEXT,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
            CREATE TABLE evidence (
                id INTEGER PRIMARY KEY AUTOINCREMENT, inspection_id TEXT NOT NULL REFERENCES inspections(id),
                view TEXT NOT NULL CHECK(view IN ('front','back')),
                quality TEXT NOT NULL CHECK(quality IN ('clear','blurry','partial','unclear')),
                summary TEXT NOT NULL, defects_json TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
                original_name TEXT NOT NULL, stored_name TEXT NOT NULL, mime TEXT NOT NULL,
                size_bytes INTEGER NOT NULL, sha256 TEXT NOT NULL, observation_model TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL);
            CREATE TABLE reports (
                report_no TEXT PRIMARY KEY, inspection_id TEXT NOT NULL UNIQUE REFERENCES inspections(id),
                payload_json TEXT NOT NULL, archived_at TEXT NOT NULL);
        """)
        db.execute("INSERT INTO inspections VALUES(?,?,?,?,?,?,?,?)",
                   (case["id"], case["case_no"], rules_json, "awaiting_confirmation", json.dumps(advice, ensure_ascii=False), None,
                    "2026-12-25T00:00:00Z", "2026-12-25T00:00:00Z"))
        for view, summary, stored in (("front", "旧库正面", "f.png"), ("back", "旧库背面", "b.png")):
            db.execute("INSERT INTO evidence(inspection_id,view,quality,summary,defects_json,note,original_name,stored_name,mime,size_bytes,sha256,observation_model,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (case["id"], view, "clear", summary, "[]", "", stored, stored, "image/png", 1, "x", "mock", "2026-12-25T00:00:00Z"))
    return case["id"]


def test_legacy_database_migrates_to_identity_gate_without_forging_binding(tmp_path):
    path = tmp_path / "legacy.db"
    case_id = _legacy_db(path)
    initialize(path)  # migration in place
    with sqlite3.connect(path) as db:
        cols = {r[1] for r in db.execute("PRAGMA table_info(inspections)")}
        evcols = {r[1] for r in db.execute("PRAGMA table_info(evidence)")}
        ids = [r[0] for r in db.execute("SELECT garment_id FROM evidence")]
    assert "garment_id" in cols and "garment_id" in evcols
    assert ids == ["legacy-unbound", "legacy-unbound"]
    from garment_quote_agent.rules import present_case
    case = present_case(get_case(case_id, path=path))
    assert case["garment_id"] == "legacy-unbound" and case["garment_code"] is None
    assert case["identity_ok"] is False
    assert case["status"] == "manual_review" and case["advice"]["advice"] == "manual_review"
    assert case["advice"]["rule_ids"] == ["ID-01"] and case["advice"]["can_confirm"] is False
    assert case["actual_decision"] is None and case["advice"]["identity_message"].startswith("历史案卷未绑定")
    with pytest.raises(CaseConflict):
        confirm_case(case_id, decision="release", confirmer="甲", reason="旧库强行出单", path=path)
    with pytest.raises(CaseConflict):
        record_attempt(case_id, "front", obs(), ruleset=RULES, metadata=meta(), garment_id="A", path=path)
    listed = storage.list_cases(path=path)
    assert listed["counts"]["manual_review"] == 1 and listed["items"][0]["garment_code"] is None
    # A fresh bound case in the same migrated database remains fully usable.
    fresh = create_case(RULES, "B", path)
    record_attempt(fresh["id"], "front", obs(), ruleset=RULES, metadata=meta("n1.png"), garment_id="B", path=path)
    done, _ = record_attempt(fresh["id"], "back", obs(), ruleset=RULES, metadata=meta("n2.png"), garment_id="B", path=path)
    assert done["status"] == "awaiting_confirmation" and done["advice"]["can_confirm"] is True
    assert confirm_case(fresh["id"], decision="release", confirmer="甲", reason="正背面均为样衣 B，核对无误。", path=path)["report_no"].startswith("ZJQC-")


def test_legacy_archived_report_snapshot_is_not_rewritten_by_migration(tmp_path):
    path = tmp_path / "legacy_archived.db"
    case_id = _legacy_db(path)
    # Manually create a historical archived row + snapshot as the old version would have written.
    snapshot = {"report_no": "ZJQC-OLD-000001", "status": "archived", "garment_id": "legacy-unbound",
                "advice": {"advice": "release", "rule_ids": ["REL-01"]}, "actual_decision": "release"}
    with sqlite3.connect(path) as db:
        db.execute("UPDATE inspections SET status='archived' WHERE id=?", (case_id,))
        db.execute("INSERT INTO reports(report_no,inspection_id,payload_json,archived_at) VALUES(?,?,?,?)",
                   ("ZJQC-OLD-000001", case_id, json.dumps(snapshot, ensure_ascii=False), "2026-12-25T00:00:00Z"))
    initialize(path)
    assert storage.get_report("ZJQC-OLD-000001", path=path) == snapshot
    assert storage.get_case(case_id, path=path)["status"] == "archived"
