from __future__ import annotations

import asyncio
import json

import asyncio
import math
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from garment_quote_agent import main, services
from garment_quote_agent.services import ModelServiceError


@pytest.fixture(autouse=True)
def isolated_health_cache():
    services._reset_health_cache()
    yield
    services._reset_health_cache()


def test_health_reports_chat_and_embedding_reachable(monkeypatch):
    calls = {"chat": 0, "embedding": 0}

    async def fake_chat(text):
        calls["chat"] += 1
        assert text == "请只回复：连接正常"
        return "连接正常"

    async def fake_embed(texts):
        calls["embedding"] += 1
        assert texts == ["棉质面料洗护"]
        return [[0.1, 0.2, 0.3]]

    monkeypatch.setattr(services, "analyze_consultation", fake_chat)
    monkeypatch.setattr(services, "embed_texts", fake_embed)
    with TestClient(main.app) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["chat_status"] == "reachable"
    assert payload["embedding_status"] == "reachable"
    assert payload["chat"] is True and payload["embedding"] is True
    assert payload["embedding_dimensions"] == 3
    assert payload["cached"] is False
    assert payload["checked_at"]
    assert calls == {"chat": 1, "embedding": 1}


def test_unconfigured_chat_is_not_called_and_does_not_hide_embedding(monkeypatch):
    async def unexpected_chat(text):
        raise AssertionError("must not call the model without credentials")

    async def fake_embed(texts):
        return [[1.0, 0.0]]

    monkeypatch.setattr(services, "settings", replace(services.settings, ark_api_key=""))
    monkeypatch.setattr(services, "analyze_consultation", unexpected_chat)
    monkeypatch.setattr(services, "embed_texts", fake_embed)
    payload = asyncio.run(services.health_check())
    assert payload["chat_status"] == "unconfigured"
    assert payload["chat"] is False
    assert payload["embedding_status"] == "reachable"
    assert "chat_error" not in payload
    assert "api_key" not in str(payload).lower()


def test_chat_failure_is_reported_separately_from_embedding(monkeypatch):
    async def failing_chat(text):
        raise ModelServiceError("模型请求失败：APIStatusError")

    async def fake_embed(texts):
        return [[1.0, 0.0, 0.0]]

    monkeypatch.setattr(services, "analyze_consultation", failing_chat)
    monkeypatch.setattr(services, "embed_texts", fake_embed)
    payload = asyncio.run(services.health_check())
    assert payload["chat"] is False and payload["chat_status"] == "unreachable"
    assert payload["chat_error"] == "模型请求失败：APIStatusError"
    assert payload["embedding"] is True and payload["embedding_status"] == "reachable"


def test_embedding_failure_is_reported_separately_from_chat(monkeypatch):
    async def fake_chat(text):
        return "连接正常"

    async def failing_embed(texts):
        raise ModelServiceError("Embedding 请求失败：ConnectError")

    monkeypatch.setattr(services, "analyze_consultation", fake_chat)
    monkeypatch.setattr(services, "embed_texts", failing_embed)
    payload = asyncio.run(services.health_check())
    assert payload["chat"] is True and payload["chat_status"] == "reachable"
    assert payload["embedding"] is False and payload["embedding_status"] == "unreachable"
    assert payload["embedding_error"] == "Embedding 请求失败：ConnectError"
    assert "embedding_dimensions" not in payload


def test_blank_model_reply_is_not_reported_as_reachable(monkeypatch):
    async def blank_chat(text):
        return "模型未返回文本。"

    async def fake_embed(texts):
        return [[1.0]]

    monkeypatch.setattr(services, "analyze_consultation", blank_chat)
    monkeypatch.setattr(services, "embed_texts", fake_embed)
    payload = asyncio.run(services.health_check())
    assert payload["chat"] is False and payload["chat_status"] == "unreachable"
    assert payload["chat_error"] == "聊天模型返回为空。"


def test_probe_timeout_marks_service_unreachable(monkeypatch):
    async def slow_chat(text):
        await asyncio.sleep(60)
        return "连接正常"

    async def fake_embed(texts):
        return [[1.0]]

    monkeypatch.setattr(services, "settings", replace(services.settings, ark_api_key="test-key"))
    monkeypatch.setattr(services, "HEALTH_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(services, "analyze_consultation", slow_chat)
    monkeypatch.setattr(services, "embed_texts", fake_embed)
    payload = asyncio.run(services.health_check())
    assert payload["chat_status"] == "unreachable"
    assert payload["chat_error"] == "聊天模型探测超时。"
    assert payload["embedding_status"] == "reachable"


def test_fresh_and_failed_probe_results_are_cached(monkeypatch):
    count = {"chat": 0, "embedding": 0}

    async def fake_chat(text):
        count["chat"] += 1
        return "连接正常"

    async def failing_embed(texts):
        count["embedding"] += 1
        raise ModelServiceError("Embedding 请求失败：ConnectError")

    monkeypatch.setattr(services, "analyze_consultation", fake_chat)
    monkeypatch.setattr(services, "embed_texts", failing_embed)

    async def scenario():
        first = await services.health_check()
        second = await services.health_check()
        assert first["cached"] is False and second["cached"] is True
        assert first["checked_at"] == second["checked_at"]
        assert second["embedding_status"] == "unreachable"
        monkeypatch.setattr(services, "_health_cached_at", services._health_cached_at - services.HEALTH_TTL_SECONDS)
        third = await services.health_check()
        assert third["cached"] is False

    asyncio.run(scenario())
    assert count == {"chat": 2, "embedding": 2}


def test_concurrent_health_checks_share_one_probe(monkeypatch):
    started = asyncio.Event()
    release = asyncio.Event()
    calls = {"chat": 0, "embedding": 0}

    async def fake_chat(text):
        calls["chat"] += 1
        started.set()
        await release.wait()
        return "连接正常"

    async def fake_embed(texts):
        calls["embedding"] += 1
        return [[1.0, 0.0]]

    monkeypatch.setattr(services, "analyze_consultation", fake_chat)
    monkeypatch.setattr(services, "embed_texts", fake_embed)

    async def scenario():
        first = asyncio.create_task(services.health_check())
        await started.wait()
        second = asyncio.create_task(services.health_check())
        await asyncio.sleep(0)
        release.set()
        results = await asyncio.gather(first, second)
        assert sum(not item["cached"] for item in results) == 1
        assert results[0]["chat"] is True and results[1]["chat"] is True
        assert results[0]["checked_at"] == results[1]["checked_at"]

    asyncio.run(scenario())
    assert calls == {"chat": 1, "embedding": 1}


def test_health_results_mutations_do_not_change_cache(monkeypatch):
    async def fake_chat(text):
        return "连接正常"

    async def fake_embed(texts):
        return [[1.0, 0.0]]

    monkeypatch.setattr(services, "analyze_consultation", fake_chat)
    monkeypatch.setattr(services, "embed_texts", fake_embed)

    async def scenario():
        first = await services.health_check()
        first["embedding_status"] = "changed"
        second = await services.health_check()
        assert second["embedding_status"] == "reachable"

    asyncio.run(scenario())


def test_non_finite_embedding_vector_is_rejected(monkeypatch):
    async def fake_chat(text):
        return "连接正常"

    vectors = [[0.0, math.nan]]
    real_client = httpx.AsyncClient
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            content='{"embeddings": [[0.0, NaN]]}',
            headers={"Content-Type": "application/json"},
        )
    )

    def fake_client(*args, **kwargs):
        kwargs["transport"] = transport
        return real_client(*args, **kwargs)

    monkeypatch.setattr(services.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(services, "analyze_consultation", fake_chat)
    payload = asyncio.run(services.health_check())
    assert payload["chat_status"] == "reachable"
    assert payload["embedding_status"] == "unreachable"
    assert payload["embedding_error"] == "Embedding 向量包含非有限数值"


@pytest.mark.parametrize(
    "texts,vectors,error",
    [
        (["棉质"], [[0.0, float("nan")]], "Embedding 向量包含非有限数值"),
        (["棉质"], [[0.0, float("inf")]], "Embedding 向量包含非有限数值"),
        (["棉质", "涤纶"], [[1.0, 0.0], [1.0]], "Embedding 向量维度异常"),
        (["棉质"], [[0.0, 0.0]], "Embedding 未返回有效向量。"),
    ],
)
def test_embed_texts_rejects_invalid_vectors(monkeypatch, texts, vectors, error):
    body = json.dumps({"embeddings": vectors}).replace("NaN", '"not-a-number"')

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/embed"
        return httpx.Response(
            200,
            content=body,
            headers={"Content-Type": "application/json"},
        )

    transport = httpx.MockTransport(handler)
    real_client = httpx.AsyncClient

    def fake_client(*args, **kwargs):
        kwargs["transport"] = transport
        return real_client(*args, **kwargs)

    monkeypatch.setattr(services.httpx, "AsyncClient", fake_client)

    async def scenario():
        with pytest.raises(ModelServiceError, match=error):
            await services.embed_texts(texts)

    asyncio.run(scenario())
