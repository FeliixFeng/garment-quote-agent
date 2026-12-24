from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from garment_quote_agent import main
from garment_quote_agent.services import ModelServiceError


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

    def fake_save(user_text, assistant_text, image_name, knowledge, session_id, products=None):
        history.append({"user_text": user_text, "assistant_text": assistant_text, "knowledge": knowledge, "session_id": session_id, "products": products})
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
    assert history[0]["products"] == []


def test_consult_saves_the_same_products_it_returns(monkeypatch):
    session = {"id": "catalog-session", "title": "对比商品"}
    returned_catalog = [{"id": "demo-shirt-cotton", "name": "基础棉质衬衫", "price": 199.0, "source": "项目合成商品卡"}]
    saved = {}
    monkeypatch.setattr(main, "initialize", lambda: None)
    monkeypatch.setattr(main, "get_session", lambda session_id: session if session_id == session["id"] else None)
    monkeypatch.setattr(main, "session_messages", lambda session_id: [])

    class FakeGraph:
        async def ainvoke(self, state, config):
            return {"answer": "请对照成分与预算。", "knowledge": [], "products": returned_catalog}

    def capture_save(*args, **kwargs):
        saved.update(kwargs)
        return 1

    monkeypatch.setattr(main, "consultation_graph", FakeGraph())
    monkeypatch.setattr(main, "save_consultation", capture_save)
    with TestClient(main.app) as client:
        response = client.post("/api/consult", data={"message": "预算三百元，推荐一件棉衬衫", "session_id": session["id"]})

    assert response.status_code == 200
    assert response.json()["products"] == returned_catalog
    assert saved == {"session_id": session["id"], "products": returned_catalog}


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


def test_clarification_route_skips_products(monkeypatch):
    monkeypatch.setattr(main, "initialize", lambda: None)
    captured = {}

    async def fake_search(db_path, query, limit=3):
        captured["query"] = query
        return []

    async def fake_model(text, **kwargs):
        return "[NEED_INFO]请补充吊牌上的成分标签。"

    monkeypatch.setattr(main, "search_knowledge", fake_search)
    monkeypatch.setattr(main, "analyze_consultation", fake_model)
    result = asyncio.run(main.consultation_graph.ainvoke({"message": "这件衣服该怎么洗？"}))
    assert result["needs_clarification"] is True
    assert result["answer"] == "请补充吊牌上的成分标签。"
    assert result["knowledge"] == []
    assert result.get("products", []) == []
    assert captured["query"] == "这件衣服该怎么洗？"


def test_compare_products_node_uses_budget_without_model(monkeypatch):
    monkeypatch.setattr(main, "initialize", lambda: None)

    async def fake_search(db_path, query, limit=3):
        return []

    async def fake_model(text, **kwargs):
        return "请按预算与成分标签综合比较。"

    monkeypatch.setattr(main, "search_knowledge", fake_search)
    monkeypatch.setattr(main, "analyze_consultation", fake_model)
    result = asyncio.run(
        main.consultation_graph.ainvoke(
            {"message": "预算不超过230元，想买一件通勤棉衬衫，请推荐商品。"}
        )
    )
    assert result["needs_clarification"] is False
    assert result["answer"].startswith("请按预算与成分标签综合比较。")
    assert "不代表真实在售商品" in result["answer"]
    assert len(result["products"]) == 4
    assert all(product["source"] == "项目合成商品卡，不代表真实商品" for product in result["products"])
    flags = {product["id"]: product["over_budget"] for product in result["products"]}
    assert flags["demo-shirt-cotton"] is False and flags["demo-shirt-blend"] is False
    assert all(flags[product_id] for product_id in ("demo-shirt-viscose", "demo-shirt-linen"))
    assert result["products"][0]["match_score"] == 4  # 通勤、棉、衬衫、预算内


def test_compare_products_node_skips_popular_but_unrelated_message(monkeypatch):
    monkeypatch.setattr(main, "initialize", lambda: None)

    async def fake_search(db_path, query, limit=3):
        return []

    async def fake_model(text, **kwargs):
        return "通勤穿的棉衬衫请按照吊牌洗护，并留意透气性。"

    monkeypatch.setattr(main, "search_knowledge", fake_search)
    monkeypatch.setattr(main, "analyze_consultation", fake_model)
    result = asyncio.run(main.consultation_graph.ainvoke({"message": "通勤穿的棉衬衫怎么洗？"}))
    assert result["products"] == []
    assert result["answer"] == "通勤穿的棉衬衫请按照吊牌洗护，并留意透气性。"


def _consult_with_stub_model(monkeypatch, message: str):
    monkeypatch.setattr(main, "initialize", lambda: None)
    stub_answer = "这是针对原问题的普通答复。"

    async def fake_search(db_path, query, limit=3):
        return []

    async def fake_model(text, **kwargs):
        return stub_answer

    monkeypatch.setattr(main, "search_knowledge", fake_search)
    monkeypatch.setattr(main, "analyze_consultation", fake_model)
    return asyncio.run(main.consultation_graph.ainvoke({"message": message}))


def test_ordinary_questions_do_not_trigger_products(monkeypatch):
    ordinary_messages = [
        "请读出图片里的成分比例和商品类别。",
        "夏天通勤穿棉质衬衫会不会闷？请给出有依据的选购提醒。",
        "通勤穿的棉衬衫怎么洗？",
        "比较一下棉和涤纶哪个透气。",
        "棉衬衫和涤纶衬衫哪个更透气？",
        "比较一下棉衬衫和涤纶衬衫的透气性。",
        "推荐一种适合棉衬衫的洗涤剂。",
        "推荐一种洗棉衬衫的方法。",
        "推荐一个衬衫品牌。",
        "预算300元，推荐一下使用什么软件。",
        "预算300元，通勤用的耳机哪款好？",
        "推荐一下怎么洗棉衬衫。",
        "预算230元，通勤衬衫怎么洗？",
        "衬衫预算230元，怎么洗？",
        "棉衬衫最高洗涤温度30度。",
        "这件衬衫的预算编制表在哪个部门？",
        "预算表里记录了通勤衬衫的采购数量。",
    ]
    for message in ordinary_messages:
        result = _consult_with_stub_model(monkeypatch, message)
        assert result["products"] == [], message
        assert result["answer"] == "这是针对原问题的普通答复。", message


def test_negated_recommendation_does_not_trigger_products(monkeypatch):
    result = _consult_with_stub_model(
        monkeypatch, "不用给我推荐商品，只告诉我这件棉衬衫怎么洗。"
    )
    assert result["products"] == []
    assert "不代表真实在售商品" not in result["answer"]


def test_explicit_product_request_without_budget_is_unrated(monkeypatch):
    for message in (
        "想买一件通勤穿的棉衬衫，请推荐商品。",
        "通勤衬衫想比较棉和混纺，哪款好？",
        "推荐一件通勤衬衫。",
        "推荐300元左右的通勤棉衬衫。",
        "推荐一件好清洗的通勤衬衫。",
    ):
        result = _consult_with_stub_model(monkeypatch, message)
        assert len(result["products"]) == 4, message
        assert all(product["budget_status"] == "not_provided" for product in result["products"])
        assert all(product["over_budget"] is False for product in result["products"])
        assert "合成演示商品" in result["answer"] and "不代表真实在售商品" in result["answer"]
        assert "未提供预算" in result["answer"]
        assert "预算内" not in result["answer"] and "超出预算" not in result["answer"]


def test_budget_scenario_triggers_without_explicit_recommendation(monkeypatch):
    for message in (
        "通勤穿的衬衫，预算不超过230元。",
        "预算230元，不想买太贵的通勤棉衬衫，请推荐商品。",
        "不要推荐贵的，只要通勤棉衬衫，预算230元。",
    ):
        result = _consult_with_stub_model(monkeypatch, message)
        assert len(result["products"]) == 4, message
        statuses = {product["id"]: product["budget_status"] for product in result["products"]}
        assert statuses["demo-shirt-cotton"] == "within_budget"
        assert statuses["demo-shirt-blend"] == "within_budget"
        assert statuses["demo-shirt-viscose"] == "over_budget"
        assert statuses["demo-shirt-linen"] == "over_budget"
        assert "预算内" in result["answer"] and "超出预算" in result["answer"]
        assert "未提供预算" not in result["answer"]


def test_recommendation_outside_budget_scene_requires_a_garment_cue():
    from garment_quote_agent.main import _product_search_request

    assert _product_search_request("帮我推荐一部好看的电影") == (False, None)
    assert _product_search_request("推荐一个衬衫品牌") == (False, None)
    assert _product_search_request("推荐一种洗棉衬衫的方法") == (False, None)
    assert _product_search_request("推荐一下衬衫的搭配") == (False, None)
    assert _product_search_request("预算300元，推荐一下使用什么软件") == (False, None)
    assert _product_search_request("帮我推荐一件通勤衬衫") == (True, None)
    assert _product_search_request("推荐一件好清洗的通勤衬衫") == (True, None)
    assert _product_search_request("通勤衬衫，预算不超过230元") == (True, 230.0)


def test_demo_catalog_marks_all_budget_states():
    from garment_quote_agent.catalog import compare_demo_products

    assert all(item["budget_status"] == "not_provided" for item in compare_demo_products())
    within = compare_demo_products(budget=300)
    assert {item["budget_status"] for item in within} == {"within_budget", "over_budget"}
    assert all(item["over_budget"] == (item["budget_status"] == "over_budget") for item in within)


def test_retrieval_failure_allows_chat_without_fabricated_knowledge(monkeypatch):
    monkeypatch.setattr(main, "initialize", lambda: None)
    seen = {}

    async def failing_search(db_path, query, limit=3):
        raise ModelServiceError("Embedding 请求失败：ConnectError")

    async def fake_model(text, **kwargs):
        seen["knowledge"] = kwargs["knowledge"]
        return "请依据标签，拿不准的地方可以补拍。"

    monkeypatch.setattr(main, "search_knowledge", failing_search)
    monkeypatch.setattr(main, "analyze_consultation", fake_model)
    result = asyncio.run(main.consultation_graph.ainvoke({"message": "棉衬衫怎么看洗护？"}))
    assert result["knowledge"] == []
    assert seen["knowledge"] == []
    assert result["answer"] == "请依据标签，拿不准的地方可以补拍。"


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
