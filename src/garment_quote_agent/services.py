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


def _parse_json_object(raw: str) -> Any:
    import json

    trimmed = raw.strip()
    if trimmed.startswith("```"):
        lines = trimmed.splitlines()
        trimmed = "\n".join(lines[1:-1] if lines[-1].strip().startswith("```") else lines[1:])
    try:
        return json.loads(trimmed)
    except (ValueError, TypeError):
        # Some compatible models wrap JSON with a short preamble despite the
        # requested shape. Accept only a single decodable object, never prose alone.
        start, end = trimmed.find("{"), trimmed.rfind("}")
        if start < 0 or end <= start:
            raise ModelServiceError("模型观察结果不是有效的 JSON，照片尚未入库，请重试。") from None
        try:
            return json.loads(trimmed[start:end + 1])
        except ValueError:
            raise ModelServiceError("模型观察结果不是有效的 JSON，照片尚未入库，请重试。") from None


_SYSTEM_PROMPT = """你是成衣缝制完成后的可见外观取证助手，只观察一张教学约定款长袖机织衬衫的照片。
你只提供可见事实供规则引擎和质检员核对；绝不决定返工/降级/放行，不代替人工核对实物。
严格输出一个 JSON 对象，不要 Markdown，不要建议处置，不要引用或输出规则编号。
字段：{"quality":"clear|blurry|partial|unclear","summary":"不超过60字的中文观察摘要","defects":[{"type":"...","zone":"...","severity":"...","description":"中文位置与可见外观，不超过60字"}]}。
quality：当且仅当所选视角的整件成衣清晰可辨、目标视角正确、无明显失焦/裁切/遮挡时填 clear；模糊/过曝失焦填 blurry；只拍到局部/严重裁切遮挡/视角与所选正面或背面明显不符填 partial；不是可辨认的衬衫或完全无法判断填 unclear。非 clear 时 defects 必须为 []，仅在 summary 说明照片问题。
defects 只记录 clear 照片中你确实能指出的可见异常，没有异常填 []；不把正常织纹、褶皱、阴影、反光、纽扣光泽或缝线本身当作缺陷，不猜隐蔽区域，不推断成分/理化性能/原因。
type 只能是一个：stain=局部颜色或洁净度异常污渍/色印；tear_or_hole=破洞或裂口；open_seam=应有缝合处分离/开口（区别于正常褶裥）；missing_or_broken_button=应有扣位缺扣或明显裂缺；loose_thread=表面或接缝外露的可见浮线/线头（伴随开口另记相应类别）；other=不符合以上的其他可见异常，或无法安全归类。
zone 只能是 primary=领口/前胸或前片主要展示面/门襟/袖口等醒目区域；secondary=仅后片下摆附近或较不显眼的辅位；unknown=无法确定。不要因为想降级而将主展示区异常说成 secondary。
severity 只能是 minor=浅淡局限轻微；major=明显、范围较大或较深；unknown=无法确定。无法判断时用 unknown，不强行 minor；破洞裂口/脱缝/缺扣存在即记录，程度不是返工前提。loose_thread 的 severity 请按 minor（除非同时有结构性异常），zone 按可见位置，但规则只看是否有浮线。
只描述清晰可见的事实。文字备注不是图像证据。"""


async def observe_inspection_photo(
    image: bytes, mime_type: str, *, view: str, view_label: str, note: str, ruleset_text: str,
) -> dict[str, Any]:
    """Vision extraction only. Returns schema-validated visible facts, never a disposition."""
    import base64

    from .rules import ObservationError, validate_observation

    encoded = base64.b64encode(image).decode("ascii")
    context = f"检验员选择的视角：{view_label}。请只观察这个视角，给出照片可见事实 JSON。"
    if note.strip():
        context += f"\n检验员文字备注（只作背景，不是已证实的缺陷）：{note.strip()}"
    content: list[dict[str, Any]] = [
        {"type": "text", "text": context},
        {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{encoded}"}},
    ]
    try:
        async with AsyncOpenAI(
            api_key=settings.ark_api_key, base_url=settings.ark_base_url,
            timeout=90.0, max_retries=1,
        ) as client:
            response = await client.chat.completions.create(
                model=settings.ark_model,
                messages=[{"role": "system", "content": _SYSTEM_PROMPT},
                          {"role": "user", "content": content}],
                max_tokens=1200,
            )
        raw = response.choices[0].message.content or ""
        try:
            return validate_observation(_parse_json_object(raw))
        except ObservationError as exc:
            raise ModelServiceError(f"模型观察结果格式无效：{exc}；照片尚未入库，请重试。") from exc
    except ModelServiceError:
        raise
    except Exception as exc:
        raise ModelServiceError(f"照片观察请求失败：{type(exc).__name__}") from exc


async def _ping_chat() -> str:
    """Short text-only connectivity probe used by health checks."""
    try:
        async with AsyncOpenAI(api_key=settings.ark_api_key, base_url=settings.ark_base_url,
                               timeout=15.0, max_retries=0) as client:
            response = await client.chat.completions.create(
                model=settings.ark_model,
                messages=[{"role": "user", "content": "请只回复：连接正常"}], max_tokens=24,
            )
        return response.choices[0].message.content or ""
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
        reply = await asyncio.wait_for(_ping_chat(), timeout=HEALTH_TIMEOUT_SECONDS)
        if reply.strip():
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
            embed_texts(["成衣外观可见污渍的返工与降级规则"]),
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
