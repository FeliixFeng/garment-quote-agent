from __future__ import annotations

import asyncio
import math
import time
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from openai import AsyncOpenAI

from .config import settings


class ModelServiceError(RuntimeError):
    pass


async def analyze_consultation(
    text: str,
    image: bytes | None = None,
    mime_type: str = "image/png",
    knowledge: list[dict[str, Any]] | None = None,
    history: list[dict[str, str]] | None = None,
) -> str:
    """Analyze a consultation turn and its saved conversation context."""
    content: list[dict[str, Any]] = [{"type": "text", "text": text}]
    if knowledge:
        cards = "\n\n".join(
            f"[{item['id']}] {item['title']}（来源：{item['source']}）\n{item['text']}"
            for item in knowledge
        )
        content[0]["text"] += (
            "\n\n以下是本地知识库本次检索到的资料。只可据此解释知识问题，"
            "引用时保留方括号 ID；没有覆盖的问题要说明资料不足。\n" + cards
        )
    if image:
        import base64

        encoded = base64.b64encode(image).decode("ascii")
        content.append(
            {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{encoded}"}}
        )
    try:
        async with AsyncOpenAI(
            api_key=settings.ark_api_key,
            base_url=settings.ark_base_url,
            timeout=90.0,
            max_retries=1,
        ) as client:
            response = await client.chat.completions.create(
                model=settings.ark_model,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "你是服装商品图文核验与消费顾问。只提取图片或用户明确提供的信息；"
                            "不凭外观断言纤维成分、质量或真实性。模糊、缺失或冲突信息标为待确认。"
                            "如果缺少回答当前问题所必需的信息，先简短追问，并在回复最前面写 [NEED_INFO]；"
                            "否则先回答并在回复最前面写 [ADVICE]。不要把建议是否完整交给用户猜。"
                            "不可编造商品、价格、知识或引用。用简明中文回答。"
                        ),
                    },
                    *[
                        {"role": item["role"], "content": item["content"]}
                        for item in (history or [])[-8:]
                    ],
                    {"role": "user", "content": content},
                ],
                max_tokens=1400,
            )
        return response.choices[0].message.content or "模型未返回文本。"
    except Exception as exc:
        raise ModelServiceError(f"模型请求失败：{type(exc).__name__}") from exc


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """Call the configured Ollama embedding service, bypassing ambient proxies."""
    try:
        async with httpx.AsyncClient(timeout=45.0, trust_env=False) as client:
            response = await client.post(
                f"{settings.embedding_base_url}/api/embed",
                json={"model": settings.embedding_model, "input": texts},
            )
            response.raise_for_status()
            data = response.json()
        vectors = data.get("embeddings", [])
        if len(vectors) != len(texts) or not vectors:
            raise ModelServiceError("Embedding 返回数量与输入不一致")
        dimensions = len(vectors[0])
        if not dimensions or any(len(v) != dimensions for v in vectors):
            raise ModelServiceError("Embedding 向量维度异常")
        if any(
            not isinstance(value, (int, float))
            or isinstance(value, bool)
            or not math.isfinite(value)
            for vector in vectors
            for value in vector
        ):
            raise ModelServiceError("Embedding 向量包含非有限数值")
        if any(not any(value != 0 for value in vector) for vector in vectors):
            raise ModelServiceError("Embedding 未返回有效向量。")
        return vectors
    except ModelServiceError:
        raise
    except Exception as exc:
        raise ModelServiceError(f"Embedding 请求失败：{type(exc).__name__}") from exc


HEALTH_TTL_SECONDS = 60.0
HEALTH_TIMEOUT_SECONDS = 15.0
_PLACEHOLDER_API_KEYS = {"", "replace-with-your-volcengine-api-key"}
_health_cache: dict[str, Any] | None = None
_health_cached_at = 0.0
_health_inflight: asyncio.Task[dict[str, Any]] | None = None


def _reset_health_cache() -> None:
    """Only for tests; production results expire after HEALTH_TTL_SECONDS."""
    global _health_cache, _health_cached_at, _health_inflight
    _health_cache = None
    _health_cached_at = 0.0
    _health_inflight = None


async def _probe_chat() -> dict[str, Any]:
    api_key = settings.ark_api_key.strip()
    if api_key in _PLACEHOLDER_API_KEYS:
        return {"chat": False, "chat_status": "unconfigured"}
    result: dict[str, Any] = {
        "chat": False,
        "chat_status": "unreachable",
        "chat_model": settings.ark_model,
    }
    try:
        reply = await asyncio.wait_for(
            analyze_consultation("请只回复：连接正常"),
            timeout=HEALTH_TIMEOUT_SECONDS,
        )
        if reply.strip() and reply.strip() != "模型未返回文本。":
            result.update(chat=True, chat_status="reachable")
        else:
            result["chat_error"] = "聊天模型返回为空。"
    except TimeoutError:
        result["chat_error"] = "聊天模型探测超时。"
    except ModelServiceError as exc:
        result["chat_error"] = str(exc)
    except Exception as exc:
        result["chat_error"] = f"聊天模型探测失败：{type(exc).__name__}"
    return result


async def _probe_embedding() -> dict[str, Any]:
    if not (
        settings.embedding_base_url.strip() and settings.embedding_model.strip()
    ):
        return {"embedding": False, "embedding_status": "unconfigured"}
    result: dict[str, Any] = {
        "embedding": False,
        "embedding_status": "unreachable",
        "embedding_model": settings.embedding_model,
    }
    try:
        vectors = await asyncio.wait_for(
            embed_texts(["棉质面料洗护"]),
            timeout=HEALTH_TIMEOUT_SECONDS,
        )
        if vectors and vectors[0]:
            result.update(
                embedding=True,
                embedding_status="reachable",
                embedding_dimensions=len(vectors[0]),
            )
        else:
            result["embedding_error"] = "Embedding 未返回有效向量。"
    except TimeoutError:
        result["embedding_error"] = "Embedding 探测超时。"
    except ModelServiceError as exc:
        result["embedding_error"] = str(exc)
    except Exception as exc:
        result["embedding_error"] = f"Embedding 探测失败：{type(exc).__name__}"
    return result


async def _probe_health() -> dict[str, Any]:
    chat, embedding = await asyncio.gather(_probe_chat(), _probe_embedding())
    return {
        **chat,
        **embedding,
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


async def _run_health_probe() -> dict[str, Any]:
    global _health_cache, _health_cached_at
    result = await _probe_health()
    _health_cache = result
    _health_cached_at = time.monotonic()
    return deepcopy(result)


async def health_check() -> dict[str, Any]:
    """Probe both services once, share concurrent checks and cache the result."""
    global _health_inflight
    if _health_cache is not None and time.monotonic() - _health_cached_at < HEALTH_TTL_SECONDS:
        result = deepcopy(_health_cache)
        result["cached"] = True
        return result
    task = _health_inflight
    initiated = task is None or task.done()
    if initiated:
        task = asyncio.create_task(_run_health_probe())
        _health_inflight = task
    result = deepcopy(await asyncio.shield(task))
    result["cached"] = not initiated
    return result
