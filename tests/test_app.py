from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from garment_quote_agent import inspection, main, storage
from garment_quote_agent.rules import evaluate_advice, load_rules
from garment_quote_agent.services import ModelServiceError

PNG = b"\x89PNG\r\n\x1a\n" + b"fake-image-for-offline-route-tests"
RULES = load_rules()


def observation(note: str) -> dict:
    if note == "blurry":
        return {"quality": "blurry", "summary": "正面失焦", "defects": []}
    if note == "stain":
        return {"quality": "clear", "summary": "前胸明显深色斑渍。", "defects": [
            {"type": "stain", "zone": "primary", "severity": "major", "description": "前胸中部明显深色污渍"}]}
    if note == "minor":
        return {"quality": "clear", "summary": "后片下摆附近一处浅淡印迹。", "defects": [
            {"type": "stain", "zone": "secondary", "severity": "minor", "description": "后片下摆附近浅小印"}]}
    if note == "other":
        return {"quality": "clear", "summary": "右肩可见无法归类的异常。", "defects": [
            {"type": "other", "zone": "primary", "severity": "unknown", "description": "右肩可见不明异常"}]}
    if note == "thread":
        return {"quality": "clear", "summary": "左袖口外露浮线。", "defects": [
            {"type": "loose_thread", "zone": "secondary", "severity": "minor", "description": "左袖口外露浮线"}]}
    return {"quality": "clear", "summary": "未见规则列明的可见异常。", "defects": []}


class FakeGraph:
    def __init__(self):
        self.calls = []

    async def ainvoke(self, state):
        self.calls.append(state)
        obs = observation(state.get("note", ""))
        gid = state.get("garment_id")
        attempt = {"view": state["view"], "garment_id": gid or "", **obs}
        advice = evaluate_advice(state["ruleset"], [*state.get("existing_evidence", []), attempt], garment_id=gid)
        verdict = advice["advice"]
        if verdict in {"rework", "downgrade", "release"}:
            retrieval = {"status": "ready", "for_advice": verdict, "cards": [
                {"id": "CARD-STAIN", "title": "污渍处置规则卡", "text": "教学规则说明", "source": "项目教学规则", "score": 0.9}]}
        elif verdict == "manual_review":
            retrieval = {"status": "not_needed", "cards": [], "for_advice": verdict, "message": "转人工复核，不取规则卡。"}
        else:
            retrieval = {"status": "not_needed", "cards": [], "for_advice": verdict, "message": "待补证，不取规则卡。"}
        return {"observation": obs, "advice": advice, "retrieval": retrieval}


@pytest.fixture()
def api(tmp_path, monkeypatch):
    db, files = tmp_path / "inspection.db", tmp_path / "evidence"
    patched = replace(storage.settings, database_path=db, evidence_dir=files)
    monkeypatch.setattr(storage, "settings", patched)
    monkeypatch.setattr(main, "settings", patched)
    fake = FakeGraph()
    monkeypatch.setattr(main, "inspection_graph", fake)
    with TestClient(main.app) as client:
        yield client, fake, db, files


def create(client, garment_id: str = "A") -> str:
    response = client.post("/api/inspections", json={"garment_id": garment_id})
    assert response.status_code == 201
    return response.json()["id"]


def submit(client, case_id: str, view: str = "front", note: str = "none", data: bytes = PNG,
           mime: str = "image/png", name: str = "sample.png", text_note: str | None = None,
           garment_id: str = "A"):
    return client.post(f"/api/inspections/{case_id}/evidence",
                       data={"view": view, "note": note if text_note is None else text_note,
                             "garment_id": garment_id},
                       files={"image": (name, data, mime)})


def test_create_lists_draft_and_blocks_early_confirmation(api):
    client, fake, _, _ = api
    case_id = create(client)
    detail = client.get(f"/api/inspections/{case_id}").json()
    assert detail["status"] == "collecting" and detail["actual_decision"] is None
    assert detail["advice"]["advice"] == "awaiting_evidence" and detail["advice"]["can_confirm"] is False
    assert detail["advice"]["missing_views"] == ["front", "back"]
    assert detail["report_no"] is None and detail["evidence"] == []
    response = client.post(f"/api/inspections/{case_id}/confirm",
                           json={"decision": "release", "confirmer": "质检员", "reason": "先出单"})
    assert response.status_code == 409
    listed = client.get("/api/inspections").json()
    assert listed["total"] == 1 and listed["counts"]["collecting"] == 1 and listed["counts"]["archived"] == 0
    assert listed["items"][0]["id"] == case_id and listed["items"][0]["report_no"] is None
    assert fake.calls == []
    assert detail["garment_id"] == "A" and detail["garment_code"] == "SH-101-A" and detail["identity_ok"] is True
    assert detail["evidence"] == []
    order = client.get("/api/order").json()
    assert order["ruleset"]["id"] == "ZJ-QC-01" and len(order["rules"]) == 10
    assert order["rules"][0]["id"] == "ID-01"


def test_release_flow_is_human_confirmed_and_archived_read_only(api):
    client, fake, db, files = api
    case_id = create(client)
    first = submit(client, case_id, note="none", name="正面 原图.png")
    assert first.status_code == 200
    body = first.json()
    assert body["case"]["status"] == "collecting"
    assert body["case"]["advice"]["advice"] == "awaiting_evidence"
    assert "EVI-01" in body["case"]["advice"]["rule_ids"]
    assert body["attempt"]["view"] == "front" and body["attempt"]["quality"] == "clear"
    assert body["attempt"]["original_name"] == "正面 原图.png"
    assert len(list(files.iterdir())) == 1 and len(fake.calls) == 1
    # A clear view cannot be collected twice; the second request never hits the model.
    duplicate = submit(client, case_id, note="none")
    assert duplicate.status_code == 409 and len(fake.calls) == 1
    img = client.get(body["attempt"]["image_url"])
    assert img.status_code == 200 and img.content == PNG and img.headers["content-type"] == "image/png"
    second = submit(client, case_id, "back", note="none")
    assert second.status_code == 200
    case = second.json()["case"]
    assert case["status"] == "awaiting_confirmation"
    assert case["advice"]["advice"] == "release" and case["advice"]["rule_ids"] == ["REL-01"]
    assert case["advice"]["can_confirm"] is True and len(case["evidence"]) == 2
    assert case["advice"]["retrieval"]["status"] == "ready" and case["advice"]["retrieval"]["cards"][0]["id"] == "CARD-STAIN"
    # The model recommendation alone makes no report.
    assert client.get("/api/inspections").json()["counts"]["awaiting_confirmation"] == 1
    # Schema guards, missing reason, whitespace-only confirmer, unknown decision.
    assert client.post(f"/api/inspections/{case_id}/confirm", json={"decision": "release", "confirmer": "周质检", "reason": ""}).status_code == 422
    assert client.post(f"/api/inspections/{case_id}/confirm", json={"decision": "release", "confirmer": "   ", "reason": "已核对实物"}).status_code == 422
    assert client.post(f"/api/inspections/{case_id}/confirm", json={"decision": "scrap", "confirmer": "周质检", "reason": "已核对实物"}).status_code == 422
    done = client.post(f"/api/inspections/{case_id}/confirm", json={"decision": "release", "confirmer": "周质检", "reason": "实物与照片均可核对，同意放行。"})
    assert done.status_code == 200
    order = done.json()
    report_no = order["report_no"]
    assert report_no.startswith("ZJQC-") and order["case"]["status"] == "archived"
    assert order["case"]["actual_decision"] == "release" and order["case"]["confirmation"]["confirmer"] == "周质检"
    report = client.get(f"/api/reports/{report_no}").json()
    assert report["status"] == "archived" and report["actual_label"] == "放行"
    assert report["confirmation"]["changed_from_advice"] is False and report["confirmation"]["reason"].startswith("实物与照片")
    assert report["advice"]["rule_ids"] == ["REL-01"] and len(report["evidence"]) == 2
    assert report["archived_at"] and report["handoff"]
    assert report["evidence"][1]["image_url"].startswith(f"/api/inspections/{case_id}/evidence/")
    # Archive is immutable through every write endpoint.
    assert client.post(f"/api/inspections/{case_id}/confirm", json={"decision": "release", "confirmer": "另一人", "reason": "重复确认"}).status_code == 409
    assert submit(client, case_id, note="stain").status_code == 409
    assert client.get(f"/api/reports/{report_no}").json() == report
    listed = client.get("/api/inspections").json()
    assert listed["counts"]["archived"] == 1 and listed["counts"]["awaiting_confirmation"] == 0
    assert listed["items"][0]["report_no"] == report_no
    assert client.get("/api/inspections", params={"q": "不存在"}).json()["total"] == 0
    assert client.get("/api/inspections", params={"q": "周质检"}).json()["total"] == 1
    assert client.get("/api/inspections", params={"status": "archived"}).json()["total"] == 1
    assert client.get("/api/inspections", params={"status": "nonsense"}).status_code == 422


def test_manual_override_requires_reason_and_keeps_both_decisions(api):
    client, _, _, _ = api
    case_id = create(client)
    first = submit(client, case_id, note="stain").json()["case"]
    assert first["status"] == "collecting" and first["advice"]["advice"] == "awaiting_evidence"
    assert first["advice"]["can_confirm"] is False
    case = submit(client, case_id, "back", note="none").json()["case"]
    assert case["advice"]["advice"] == "rework" and case["advice"]["rule_ids"] == ["STAIN-01"]
    assert "污渍" in case["evidence"][0]["defects"][0]["type_label"] and case["evidence"][0]["defects"][0]["severity"] == "major"
    assert client.post(f"/api/inspections/{case_id}/confirm", json={"decision": "release", "confirmer": "周质检", "reason": " "}).status_code == 422
    done = client.post(f"/api/inspections/{case_id}/confirm", json={"decision": "release", "confirmer": "周质检", "reason": "现场复看为可擦除表面浮灰，已实测无印迹。"}).json()
    report = client.get(f"/api/reports/{done['report_no']}").json()
    assert report["advice"]["advice"] == "rework" and report["actual_decision"] == "release"
    assert report["confirmation"]["changed_from_advice"] is True
    assert report["confirmation"]["reason"] == "现场复看为可擦除表面浮灰，已实测无印迹。"
    assert report["actual_label"] == "放行" and report["handoff"]
    assert report["next_step"] == next(x["next"] for x in report["dispositions"] if x["id"] == "release")


def test_downgrade_requires_approval_basis_even_when_adopting(api):
    client, _, _, _ = api
    case_id = create(client)
    submit(client, case_id, note="none")
    case = submit(client, case_id, "back", note="minor").json()["case"]
    assert case["advice"]["advice"] == "downgrade" and case["advice"]["rule_ids"] == ["DOWN-01"]
    assert "污渍" in case["evidence"][1]["defects"][0]["type_label"] and case["evidence"][1]["defects"][0]["severity"] == "minor"
    assert client.post(f"/api/inspections/{case_id}/confirm", json={"decision": "downgrade", "confirmer": "周质检", "reason": "  "}).status_code == 422
    done = client.post(f"/api/inspections/{case_id}/confirm", json={"decision": "downgrade", "confirmer": "周质检", "reason": "质量负责人批准转员工内购，业务已确认接收。"})
    assert done.status_code == 200
    report = client.get(f"/api/reports/{done.json()['report_no']}").json()
    assert report["actual_decision"] == "downgrade" and report["confirmation"]["changed_from_advice"] is False
    assert report["advice"]["rule_ids"] == ["DOWN-01"] and "员工内购" in report["confirmation"]["reason"]
    item = next(x for x in report["dispositions"] if x["id"] == "downgrade")
    assert report["handoff"] == item["handoff"] and report["next_step"] == item["next"]


def test_blurry_evidence_is_retained_but_never_counts_as_clear(api):
    client, fake, _, files = api
    case_id = create(client)
    refused = submit(client, case_id, note="blurry").json()
    case = refused["case"]
    assert case["status"] == "collecting" and case["advice"]["can_confirm"] is False
    assert case["advice"]["advice"] == "awaiting_evidence"
    assert {"IMG-01", "EVI-01"}.issubset(case["advice"]["rule_ids"])
    assert case["evidence"][0]["quality"] == "blurry" and case["evidence"][0]["quality_label"] == "模糊"
    assert case["evidence"][0]["defects"] == []
    assert client.get(refused["attempt"]["image_url"]).content == PNG
    assert client.post(f"/api/inspections/{case_id}/confirm", json={"decision": "release", "confirmer": "周质检", "reason": "强行放行"}).status_code == 409
    # Retake same view with clear evidence; failed attempt remains in the case.
    clear = submit(client, case_id, note="none").json()["case"]
    assert len(clear["evidence"]) == 2 and clear["status"] == "collecting"
    assert clear["advice"]["missing_views"] == ["back"]
    # Blurry back still does not complete coverage.
    back = submit(client, case_id, "back", note="blurry").json()["case"]
    assert back["status"] == "collecting" and len(back["evidence"]) == 3
    assert back["advice"]["missing_views"] == ["back"] and not back["advice"]["can_confirm"]
    assert len(fake.calls) == 3 and len(list(files.iterdir())) == 3
    assert client.get(f"/api/inspections/{case_id}").json()["evidence"][0]["quality"] == "blurry"


def test_other_defect_goes_to_manual_review_and_cannot_be_confirmed(api):
    client, _, _, files = api
    case_id = create(client)
    submit(client, case_id, note="none")
    case = submit(client, case_id, "back", note="other").json()["case"]
    assert case["status"] == "manual_review" and case["advice"]["advice"] == "manual_review"
    assert case["advice"]["rule_ids"] == ["MAN-01"] and case["advice"]["can_confirm"] is False
    assert case["actual_decision"] is None
    # A not-needed retrieval for this exact verdict is attached, never a mismatched card.
    assert case["advice"]["retrieval"]["status"] == "not_needed" and case["advice"]["retrieval"]["cards"] == []
    assert "for_advice" not in case["advice"]["retrieval"]
    assert client.post(f"/api/inspections/{case_id}/confirm", json={"decision": "rework", "confirmer": "周质检", "reason": "直接返工"}).status_code == 409
    assert submit(client, case_id, "front", note="none").status_code == 409
    assert client.get("/api/inspections").json()["counts"]["manual_review"] == 1
    assert len(list(files.iterdir())) == 2 and client.get("/api/inspections").json()["counts"]["archived"] == 0


def test_upload_and_lookup_guards_do_not_persist_rejected_files(api):
    client, fake, _, files = api
    case_id = create(client)
    assert submit(client, case_id, "side", note="none").status_code == 400
    assert submit(client, case_id, note="none", data=b"", mime="image/png").status_code == 400
    assert submit(client, case_id, note="none", data=b"not an image", mime="image/png").status_code == 400
    assert submit(client, case_id, note="none", data=b"%PDF-1.7", mime="application/pdf").status_code == 400
    assert submit(client, case_id, note="none", text_note="字" * 401).status_code == 400
    assert submit(client, case_id, note="none", data=b"\x89PNG\r\n\x1a\n" + b"x" * (8 * 1024 * 1024)).status_code == 413
    assert fake.calls == [] and list(files.glob("*")) == []
    assert client.get("/api/inspections/does-not-exist").status_code == 404
    assert client.get("/api/reports/ZJQC-UNKNOWN").status_code == 404
    assert client.get(f"/api/inspections/{case_id}/evidence/999/image").status_code == 404
    assert client.post("/api/inspections/does-not-exist/confirm", json={"decision": "release", "confirmer": "甲", "reason": "测试"}).status_code == 404
    assert client.get("/api/samples").json()["items"]
    assert client.get("/api/samples/no-such-sample/image").status_code == 404
    # A configured sample can be previewed as an actual image.
    sample = client.get("/api/samples/a-front/image")
    assert sample.status_code == 200 and sample.headers["content-type"] == "image/png"


def test_model_failure_returns_502_and_leaves_case_and_disk_unchanged(api, monkeypatch):
    client, _, _, files = api
    case_id = create(client)

    class BrokenGraph:
        async def ainvoke(self, state):
            raise ModelServiceError("照片观察请求失败：TimeoutError")

    monkeypatch.setattr(main, "inspection_graph", BrokenGraph())
    response = submit(client, case_id, note="stain")
    assert response.status_code == 502 and "照片观察请求失败" in response.json()["detail"]
    assert client.get(f"/api/inspections/{case_id}").json()["evidence"] == []
    assert list(Path(files).glob("*")) == []


def test_stale_retrieval_is_not_attached_to_new_advice(tmp_path):
    storage.initialize(tmp_path / "inspection.db")
    case = storage.create_case(RULES, "A", tmp_path / "inspection.db")
    meta = {"stored_name": "x.png", "original_name": "x.png", "mime": "image/png", "size_bytes": 1, "sha256": "x"}
    storage.record_attempt(case["id"], "front", observation("none"), ruleset=RULES, metadata=meta, garment_id="A", path=tmp_path / "inspection.db")
    updated, _ = storage.record_attempt(case["id"], "back", observation("none"), ruleset=RULES, metadata=meta,
                                        garment_id="A",
                                        retrieval={"status": "ready", "for_advice": "rework", "cards": [{"id": "STALE"}]}, path=tmp_path / "inspection.db")
    assert updated["advice"]["advice"] == "release" and updated["advice"]["retrieval"]["status"] == "degraded"
    assert updated["advice"]["retrieval"]["cards"] == []


def test_bad_observation_is_rejected_even_if_it_bypasses_model_layer(tmp_path):
    from garment_quote_agent.rules import ObservationError
    path = tmp_path / "inspection.db"
    storage.initialize(path)
    case = storage.create_case(RULES, "A", path)
    meta = {"stored_name": "x.png", "original_name": "x.png", "mime": "image/png", "size_bytes": 1, "sha256": "x"}
    with pytest.raises(ObservationError):
        storage.record_attempt(case["id"], "front", {"quality": "unknown", "summary": "x", "defects": []}, ruleset=RULES, metadata=meta, garment_id="A", path=path)
    with pytest.raises(ObservationError):
        storage.record_attempt(case["id"], "front", {"quality": "clear", "summary": "x", "defects": [
            {"type": "made_up", "zone": "primary", "severity": "major", "description": "x"}]}, ruleset=RULES, metadata=meta, garment_id="A", path=path)
    assert storage.get_case(case["id"], path=path)["evidence"] == []


def test_frontend_entry_and_spa_fallback_served(api):
    client, _, _, _ = api
    response = client.get("/inspection/any-client-route")
    assert response.status_code == 200 and '<div id="app"></div>' in response.text
    assert client.get("/api/unknown-route").status_code == 404
