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


def test_products_round_trip_as_turn_scoped_catalog(tmp_path, monkeypatch):
    db_path = tmp_path / "products.db"
    original_connect = storage.connect
    monkeypatch.setattr(storage, "connect", lambda path=None: original_connect(path or db_path))
    storage.initialize()
    session = storage.create_session("Tshirt comparison")
    catalogs = [
        [{"id": "demo-shirt-cotton", "name": "基础棉质衬衫", "price": 199.0}],
        [],
    ]
    first = storage.save_consultation("推荐一件通勤棉衬衫", "第一条回答", None, [], session["id"], products=catalogs[0])
    second = storage.save_consultation("预算不够怎么选？", "第二条回答", None, [], session["id"], products=catalogs[1])

    messages = storage.session_messages(session["id"])
    assert [(m["id"], m["products"]) for m in messages] == [(first, catalogs[0]), (second, [])]
    assert storage.get_consultation(first)["products"] == catalogs[0]
    assert next(item for item in storage.recent_consultations() if item["id"] == first)["products"] == catalogs[0]
    assert storage.get_session(session["id"]) is not None


def test_initialize_gives_old_consultations_an_empty_catalog(tmp_path, monkeypatch):
    db_path = tmp_path / "existing.db"
    original_connect = storage.connect
    monkeypatch.setattr(storage, "connect", lambda path=None: original_connect(path or db_path))
    storage.initialize()
    session = storage.create_session("旧记录")
    first = storage.save_consultation("旧问题", "旧回答", None, [], session["id"])
    with storage.connect() as db:
        db.execute("DROP INDEX IF EXISTS idx_consultations_session")
        db.execute("ALTER TABLE consultations RENAME TO old_consultations")
        db.execute(
            "CREATE TABLE consultations (id INTEGER PRIMARY KEY AUTOINCREMENT, user_text TEXT NOT NULL, "
            "assistant_text TEXT NOT NULL, image_name TEXT, knowledge_json TEXT NOT NULL DEFAULT '[]', "
            "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, session_id TEXT, turn_index INTEGER NOT NULL DEFAULT 1)"
        )
        db.execute(
            "INSERT INTO consultations(id, user_text, assistant_text, image_name, knowledge_json, "
            "created_at, session_id, turn_index) SELECT id, user_text, assistant_text, image_name, "
            "knowledge_json, created_at, session_id, turn_index FROM old_consultations"
        )
        db.execute("DROP TABLE old_consultations")

    storage.initialize()
    messages = storage.session_messages(session["id"])
    assert len(messages) == 1
    assert messages[0]["id"] == first
    assert messages[0]["assistant_text"] == "旧回答"
    assert messages[0]["knowledge"] == []
    assert messages[0]["products"] == []
    assert storage.get_consultation(first)["products"] == []
    assert storage.recent_consultations()[0]["products"] == []
