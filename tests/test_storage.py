from garment_quote_agent import storage


def test_session_crud_search_and_turn_order(tmp_path, monkeypatch):
    db_path = tmp_path / "app.db"
    original_connect = storage.connect
    monkeypatch.setattr(storage, "connect", lambda path=None: original_connect(path or db_path))
    storage.initialize()
    session = storage.create_session("夏季衬衫")
    storage.save_consultation("预算 300 元", "先核对标签。", None, [], session["id"])
    storage.save_consultation("那怎么洗？", "按护理标签操作。", "care.png", [], session["id"])

    assert storage.list_sessions(query="夏季")[0]["id"] == session["id"]
    assert storage.list_sessions(query="预算")[0]["message_count"] == 2
    assert storage.session_messages(session["id"])[1]["turn_index"] == 2
    assert storage.list_sessions()[0]["image_name"] == "care.png"

    assert storage.rename_session(session["id"], "通勤衣物")
    assert storage.get_session(session["id"])["title"] == "通勤衣物"
    assert storage.delete_session(session["id"])
    assert storage.get_session(session["id"]) is None
    assert storage.session_messages(session["id"]) == []


def test_initialize_migrates_legacy_consultations(tmp_path, monkeypatch):
    db_path = tmp_path / "legacy.db"
    original_connect = storage.connect
    monkeypatch.setattr(storage, "connect", lambda path=None: original_connect(path or db_path))
    with storage.connect() as db:
        db.execute(
            "CREATE TABLE consultations (id INTEGER PRIMARY KEY, user_text TEXT NOT NULL, "
            "assistant_text TEXT NOT NULL, image_name TEXT, knowledge_json TEXT NOT NULL DEFAULT '[]', "
            "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        db.execute("INSERT INTO consultations(user_text,assistant_text) VALUES('旧问题','旧回答')")

    storage.initialize()
    items = storage.list_sessions()
    assert len(items) == 1
    assert items[0]["title"] == "旧问题"
    assert storage.session_messages(items[0]["id"])[0]["assistant_text"] == "旧回答"
