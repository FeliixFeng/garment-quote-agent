from fastapi.testclient import TestClient

from garment_quote_agent import main


def test_home_serves_built_frontend(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "FRONTEND_DIR", tmp_path)
    (tmp_path / "index.html").write_text('<div id="app">织见</div>', encoding="utf-8")
    monkeypatch.setattr(main, "initialize", lambda: None)
    with TestClient(main.app) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert 'id="app"' in response.text
    assert "织见" in response.text


def test_history_routes_list_and_detail(monkeypatch):
    monkeypatch.setattr(main, "initialize", lambda: None)
    sample = {
        "id": 7,
        "user_text": "这件衬衫怎么洗",
        "assistant_text": "请先看洗护标签。",
        "image_name": None,
        "knowledge": [],
        "created_at": "2026-12-24 12:00:00",
    }
    monkeypatch.setattr(main, "recent_consultations", lambda limit=12: [sample])
    monkeypatch.setattr(main, "get_consultation", lambda item_id: sample if item_id == 7 else None)
    with TestClient(main.app) as client:
        listed = client.get("/api/history?limit=100")
        detail = client.get("/api/history/7")
        missing = client.get("/api/history/999")
        deep_link = client.get("/history/7")
    assert listed.status_code == 200
    assert listed.json()["items"][0]["id"] == 7
    assert detail.json()["assistant_text"] == "请先看洗护标签。"
    assert missing.status_code == 404
    assert deep_link.status_code == 200
    assert 'id="app"' in deep_link.text


def test_consult_returns_json_and_saves_history(monkeypatch):
    history = []
    sample_session = {"id": "session-1", "title": "帮我看看怎么洗"}
    monkeypatch.setattr(main, "initialize", lambda: None)
    monkeypatch.setattr(main, "create_session", lambda title: sample_session)
    monkeypatch.setattr(main, "get_session", lambda session_id: sample_session if session_id == "session-1" else None)
    monkeypatch.setattr(main, "session_messages", lambda session_id: [])

    def fake_save(user_text, assistant_text, image_name, knowledge, session_id):
        history.append({"user_text": user_text, "assistant_text": assistant_text, "knowledge": knowledge, "session_id": session_id})
        return 1

    class FakeGraph:
        async def ainvoke(self, state, config):
            assert state["message"] == "帮我看看怎么洗"
            assert state["history"] == []
            assert config["configurable"]["thread_id"] == "session-1"
            return {"answer": "请遵循衣物标签。", "knowledge": [{"id": "care", "title": "洗护标签", "text": "遵循标签", "source": "测试"}], "products": [], "needs_clarification": False}

    monkeypatch.setattr(main, "consultation_graph", FakeGraph())
    monkeypatch.setattr(main, "build_consultation_graph", lambda checkpointer=None: FakeGraph())
    monkeypatch.setattr(main, "save_consultation", fake_save)

    with TestClient(main.app) as client:
        response = client.post("/api/consult", data={"message": "帮我看看怎么洗"})
    assert response.status_code == 200
    assert response.json()["answer"] == "请遵循衣物标签。"
    assert response.json()["knowledge"][0]["id"] == "care"
    assert response.json()["session_id"] == "session-1"
    assert history[0]["user_text"] == "帮我看看怎么洗"
    assert history[0]["session_id"] == "session-1"


def test_consult_accepts_test_image_without_persisting_bytes(monkeypatch):
    session = {"id": "image-session", "title": "图片测试"}
    captured = {}
    monkeypatch.setattr(main, "create_session", lambda title: session)
    monkeypatch.setattr(main, "get_session", lambda session_id: session if session_id == session["id"] else None)
    monkeypatch.setattr(main, "session_messages", lambda session_id: [])

    class FakeGraph:
        async def ainvoke(self, state, config):
            captured.update(state)
            return {"answer": "看到了合成测试卡片。", "knowledge": [], "products": [], "needs_clarification": False}

    monkeypatch.setattr(main, "consultation_graph", FakeGraph())
    monkeypatch.setattr(main, "save_consultation", lambda *args, **kwargs: 1)
    fixture = main.PACKAGE_DIR.parents[1] / "data" / "test-fixtures" / "01-readable-composition.png"

    with TestClient(main.app) as client:
        response = client.post(
            "/api/consult",
            data={"message": "请读出图片信息"},
            files={"image": (fixture.name, fixture.read_bytes(), "image/png")},
        )

    assert response.status_code == 200
    assert captured["image"] == fixture.read_bytes()
    assert captured["mime_type"] == "image/png"
    assert response.json()["image_name"] == fixture.name
    assert "image" not in response.json()


def test_invalid_image_type_is_rejected(monkeypatch):
    monkeypatch.setattr(main, "initialize", lambda: None)
    with TestClient(main.app) as client:
        response = client.post(
            "/api/consult",
            data={"message": "看一下"},
            files={"image": ("bad.txt", b"not an image", "text/plain")},
        )
    assert response.status_code == 400
    assert "图片格式仅支持" in response.json()["detail"]
