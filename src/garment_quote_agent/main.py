from __future__ import annotations

from pathlib import Path
from typing import Any, TypedDict

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from .catalog import compare_demo_products
from .config import settings
from .rag import search_knowledge
from .services import ModelServiceError, analyze_consultation
from .storage import (
    create_session,
    delete_session,
    get_consultation,
    get_session,
    initialize,
    list_sessions,
    recent_consultations,
    rename_session,
    save_consultation,
    session_messages,
)

PACKAGE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = PACKAGE_DIR / "static" / "dist"
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
MAX_IMAGE_BYTES = 8 * 1024 * 1024


class ConsultationState(TypedDict, total=False):
    message: str
    image: bytes | None
    mime_type: str
    history: list[dict[str, str]]
    knowledge: list[dict[str, Any]]
    answer: str
    needs_clarification: bool
    products: list[dict[str, Any]]


async def retrieve_knowledge_node(state: ConsultationState) -> dict[str, Any]:
    try:
        knowledge = await search_knowledge(settings.database_path, state["message"], limit=3)
    except ModelServiceError:
        knowledge = []
    return {"knowledge": knowledge}


async def consult_model_node(state: ConsultationState) -> dict[str, Any]:
    answer = await analyze_consultation(
        state["message"],
        image=state.get("image"),
        mime_type=state.get("mime_type", "image/png"),
        knowledge=state.get("knowledge", []),
        history=state.get("history", []),
    )
    needs_clarification = answer.startswith("[NEED_INFO]")
    if answer.startswith("[NEED_INFO]"):
        answer = answer.removeprefix("[NEED_INFO]").strip()
    elif answer.startswith("[ADVICE]"):
        answer = answer.removeprefix("[ADVICE]").strip()
    return {"answer": answer, "needs_clarification": needs_clarification}


def route_after_model(state: ConsultationState) -> str:
    return "finish" if state.get("needs_clarification") else "compare_products"


def compare_products_node(state: ConsultationState) -> dict[str, Any]:
    message = state["message"]
    terms = ["通勤", "短袖", "棉", "涤纶", "混纺", "衬衫", "预算"]
    keywords = [term for term in terms if term in message]
    budget_match = re.search(r"(?:预算|不超过|以内|至多|最高)[^0-9]{0,4}(\d+(?:\.\d+)?)", message)
    budget = float(budget_match.group(1)) if budget_match else None
    product_terms = ("商品", "比较", "推荐", "选购", "预算", "买一件", "买件")
    products = (
        compare_demo_products(budget=budget, keywords=keywords, limit=4)
        if any(term in message for term in product_terms)
        else []
    )
    answer = state["answer"]
    if products:
        answer += "\n\n以下是项目合成演示商品的规则筛选结果，不代表真实在售商品：\n"
        for product in products:
            price_note = "超出预算" if product["over_budget"] else "预算内"
            answer += (
                f"- {product['name']}：¥{product['price']}（{price_note}）；"
                f"成分：{product['fiber']}；来源：{product['source']}\n"
            )
    return {"answer": answer, "products": products}


def build_consultation_graph():
    builder = StateGraph(ConsultationState)
    builder.add_node("retrieve_knowledge", retrieve_knowledge_node)
    builder.add_node("consult_model", consult_model_node)
    builder.add_node("compare_products", compare_products_node)
    builder.add_edge(START, "retrieve_knowledge")
    builder.add_edge("retrieve_knowledge", "consult_model")
    builder.add_conditional_edges(
        "consult_model",
        route_after_model,
        {"finish": END, "compare_products": "compare_products"},
    )
    builder.add_edge("compare_products", END)
    return builder.compile()


consultation_graph = build_consultation_graph()


app = FastAPI(title="织见 · 服装消费顾问", version="0.3.0", on_startup=[initialize])
app.mount("/assets", StaticFiles(directory=FRONTEND_DIR / "assets"), name="assets")


class RenameSessionBody(BaseModel):
    title: str = Field(min_length=1, max_length=80)


@app.get("/api/health")
async def api_health():
    from .services import embed_texts

    chat_ready = settings.ark_api_key not in {"", "replace-with-your-volcengine-api-key"}
    try:
        vectors = await embed_texts(["棉质面料洗护"])
        embedding_ready = bool(vectors and vectors[0])
    except ModelServiceError:
        embedding_ready = False
    return {"chat": chat_ready, "embedding": embedding_ready}


@app.get("/api/sessions")
async def api_sessions(
    limit: int = Query(default=100, ge=1, le=200),
    q: str = Query(default="", max_length=120),
) -> dict[str, list[dict[str, Any]]]:
    return {"items": list_sessions(limit=limit, query=q)}


@app.post("/api/sessions", status_code=201)
async def api_create_session() -> dict[str, Any]:
    return create_session()


@app.get("/api/sessions/{session_id}")
async def api_session_detail(session_id: str) -> dict[str, Any]:
    session = get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="没有找到这段咨询会话。")
    return {"session": session, "messages": session_messages(session_id)}


@app.patch("/api/sessions/{session_id}")
async def api_rename_session(session_id: str, body: RenameSessionBody) -> dict[str, Any]:
    if not rename_session(session_id, body.title):
        raise HTTPException(status_code=404, detail="没有找到这段咨询会话。")
    return {"session": get_session(session_id)}


@app.delete("/api/sessions/{session_id}", status_code=204)
async def api_delete_session(session_id: str) -> None:
    if not delete_session(session_id):
        raise HTTPException(status_code=404, detail="没有找到这段咨询会话。")


@app.get("/api/history")
async def api_history(limit: int = Query(default=12, ge=1, le=100)) -> dict[str, list[dict[str, Any]]]:
    return {"items": recent_consultations(limit)}


@app.get("/api/history/{consultation_id}")
async def api_history_detail(consultation_id: int) -> dict[str, Any]:
    item = get_consultation(consultation_id)
    if item is None:
        raise HTTPException(status_code=404, detail="没有找到这条咨询记录。")
    return item


@app.post("/api/consult")
async def api_consult(
    message: str = Form(..., min_length=2, max_length=6000),
    session_id: str | None = Form(None),
    image: UploadFile | None = File(None),
) -> dict[str, Any]:
    image_bytes: bytes | None = None
    image_name: str | None = None
    mime_type = "image/png"
    if image and image.filename:
        if image.content_type not in ALLOWED_TYPES:
            raise HTTPException(status_code=400, detail="图片格式仅支持 PNG、JPG、WEBP 或 GIF。")
        image_bytes = await image.read(MAX_IMAGE_BYTES + 1)
        if len(image_bytes) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=413, detail="单张图片不能超过 8 MB。")
        image_name = Path(image.filename).name[:200]
        mime_type = image.content_type or "image/png"

    if session_id is None:
        session_id = create_session(message[:80] or "新咨询")["id"]
    elif get_session(session_id) is None:
        raise HTTPException(status_code=404, detail="咨询会话不存在，请新建会话后重试。")

    history = [
        {"role": role, "content": content}
        for item in session_messages(session_id)
        for role, content in (("user", item["user_text"]), ("assistant", item["assistant_text"]))
    ]
    try:
        result = await consultation_graph.ainvoke(
            {
                "message": message,
                "image": image_bytes,
                "mime_type": mime_type,
                "history": history,
            },
            config={"configurable": {"thread_id": session_id}},
        )
    except ModelServiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    answer = result["answer"]
    knowledge = result.get("knowledge", [])
    save_consultation(message, answer, image_name, knowledge, session_id=session_id)
    session = get_session(session_id)
    return {
        "answer": answer,
        "knowledge": knowledge,
        "products": result.get("products", []),
        "image_name": image_name,
        "session_id": session_id,
        "session_title": session["title"] if session else message[:80],
        "needs_clarification": result.get("needs_clarification", False),
    }


@app.get("/{path:path}", include_in_schema=False)
async def frontend_route(path: str):
    if path.startswith("api/") or path.startswith("assets/"):
        raise HTTPException(status_code=404, detail="没有找到这个页面。")
    index = FRONTEND_DIR / "index.html"
    if not index.is_file():
        raise HTTPException(
            status_code=503,
            detail="前端尚未构建。请先运行 npm install && npm run build。",
        )
    return FileResponse(index)
