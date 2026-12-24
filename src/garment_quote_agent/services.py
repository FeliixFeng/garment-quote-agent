from __future__ import annotations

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
    """Use the existing Tailscale Ollama service, bypassing ambient proxies."""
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
        return vectors
    except ModelServiceError:
        raise
    except Exception as exc:
        raise ModelServiceError(f"Embedding 请求失败：{type(exc).__name__}") from exc


async def health_check() -> dict[str, Any]:
    result: dict[str, Any] = {"chat": False, "embedding": False}
    try:
        text = await analyze_consultation("请只回复：连接正常")
        result["chat"] = bool(text.strip())
        result["chat_model"] = settings.ark_model
    except ModelServiceError as exc:
        result["chat_error"] = str(exc)
    try:
        vectors = await embed_texts(["棉质面料洗护"])
        result["embedding"] = len(vectors[0]) > 0
        result["embedding_dimensions"] = len(vectors[0])
        result["embedding_model"] = settings.embedding_model
    except ModelServiceError as exc:
        result["embedding_error"] = str(exc)
    return result
