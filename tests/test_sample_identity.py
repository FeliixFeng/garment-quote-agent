"""Regression: a bundled teaching sample uploaded by hand must be checked by its content.

The picker only offers photos of the bound garment, but the hidden file input
accepts any local image. The server now hashes uploads against the teaching
sample manifest, so renaming shirt_b_back_clean.png and submitting it as A's
back is rejected before any model call, disk write or evidence row.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from garment_quote_agent import main, storage
from garment_quote_agent.rules import evaluate_advice, load_rules
from garment_quote_agent.storage import initialize

RULES = load_rules()
SAMPLES = Path(__file__).resolve().parents[1] / "data" / "samples"


def _obs():
    return {"quality": "clear", "summary": "清晰。", "defects": []}


class FakeGraph:
    def __init__(self):
        self.calls = []

    async def ainvoke(self, state):
        self.calls.append(state)
        gid = state["garment_id"]
        attempt = {"view": state["view"], "garment_id": gid, **_obs()}
        return {"observation": _obs(),
                "advice": evaluate_advice(state["ruleset"], [*state.get("existing_evidence", []), attempt], garment_id=gid)}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    db, files = tmp_path / "i.db", tmp_path / "evidence"
    patched = replace(storage.settings, database_path=db, evidence_dir=files)
    monkeypatch.setattr(storage, "settings", patched)
    monkeypatch.setattr(main, "settings", patched)
    initialize(db)
    fake = FakeGraph()
    monkeypatch.setattr(main, "inspection_graph", fake)
    with TestClient(main.app) as client:
        yield client, fake, files, db


def send(client, case_id, filename, view="back", garment_id="A"):
    return client.post(f"/api/inspections/{case_id}/evidence",
                       data={"view": view, "note": "", "garment_id": garment_id},
                       files={"image": (filename, (SAMPLES / filename).read_bytes(), "image/png")})


def test_manifest_samples_all_have_hash_and_size():
    items = main._sample_metadata()
    assert len(items) == 14
    import hashlib
    for item in items:
        data = (SAMPLES / item["file"]).read_bytes()
        assert item["sha256"] == hashlib.sha256(data).hexdigest()
        assert item["size_bytes"] == len(data)


def test_foreign_teaching_photo_is_rejected_before_model_or_disk(env):
    client, fake, files, _ = env
    case_id = client.post("/api/inspections", json={"garment_id": "A"}).json()["id"]
    ok = send(client, case_id, "shirt_a_front_clean.png", view="front")
    assert ok.status_code == 200 and len(fake.calls) == 1
    stored_before = sorted(p.name for p in files.iterdir())

    # Upload B's back into A's case: content hash proves it is another garment.
    bad = send(client, case_id, "shirt_b_back_clean.png", view="back")
    assert bad.status_code == 409
    detail = bad.json()["detail"]
    assert "不是同一件" in detail and "样衣 B" in detail and "样衣 A" in detail
    assert len(fake.calls) == 1
    assert sorted(p.name for p in files.iterdir()) == stored_before
    state = client.get(f"/api/inspections/{case_id}").json()
    assert state["status"] == "collecting"
    assert [e["view"] for e in state["evidence"]] == ["front"]
    assert state["advice"]["advice"] == "awaiting_evidence"
    assert client.post(f"/api/inspections/{case_id}/confirm",
                       json={"decision": "release", "confirmer": "甲", "reason": "强行"}).status_code == 409


def test_same_garment_wrong_view_is_rejected(env):
    client, fake, files, _ = env
    case_id = client.post("/api/inspections", json={"garment_id": "A"}).json()["id"]
    # A front uploaded as the back view: same garment, wrong view.
    bad = send(client, case_id, "shirt_a_front_clean.png", view="back")
    assert bad.status_code == 409
    assert "不是本案卷当前选择的" in bad.json()["detail"]
    assert fake.calls == [] and not list(files.iterdir())
    assert client.get(f"/api/inspections/{case_id}").json()["evidence"] == []


def test_correct_sample_still_accepted_and_renamed_foreign_file_still_rejected(env):
    client, fake, _, _ = env
    case_id = client.post("/api/inspections", json={"garment_id": "A"}).json()["id"]
    assert send(client, case_id, "shirt_a_front_clean.png", view="front").status_code == 200
    # Even if the caller renames the file, the hash identifies B's back.
    renamed = client.post(f"/api/inspections/{case_id}/evidence",
                          data={"view": "back", "note": "", "garment_id": "A"},
                          files={"image": ("totally-a-back.png", (SAMPLES / "shirt_b_back_clean.png").read_bytes(), "image/png")})
    assert renamed.status_code == 409 and "样衣 B" in renamed.json()["detail"]
    ok = send(client, case_id, "shirt_a_back_clean.png", view="back")
    assert ok.status_code == 200
    done = ok.json()["case"]
    assert done["status"] == "awaiting_confirmation" and done["advice"]["advice"] == "release"
    assert done["advice"]["identity_ok"] is True
    assert all(e["garment_id"] == "A" for e in done["evidence"])


def test_unknown_photo_content_is_not_blocked_by_sample_gate(env):
    client, fake, _, _ = env
    case_id = client.post("/api/inspections", json={"garment_id": "A"}).json()["id"]
    png = b"\x89PNG\r\n\x1a\n" + b"operator's own real photo bytes"
    res = client.post(f"/api/inspections/{case_id}/evidence",
                      data={"view": "front", "note": "", "garment_id": "A"},
                      files={"image": ("my-photo.png", png, "image/png")})
    assert res.status_code == 200 and len(fake.calls) == 1
