from __future__ import annotations

import re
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
from .services import ModelServiceError, analyze_consultation, health_check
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


_GARMENT_CUES = re.compile(
    r"衬衫|短袖|长袖|T恤|t恤|上衣|外套|卫衣|毛衣|针织衫|西装|马甲|裤|裙|工装|童装|运动服|家居服|"
    r"内衣|袜子|帽子|衣服|单品|商品"
)
_NEGATED_PURCHASE = re.compile(
    r"(?:不要|不用|不需要|不必|无需|别|暂不|先不|不)(?:再)?(?:太)?"
    r"(?:想|打算|准备|要)?(?:购买|买|入手)"
)
_NEGATED_RECOMMENDATION = re.compile(
    r"(?:不要|不用|不需要|不必|无需|别|暂不|先不)(?:再)?(?:给我|为我|替我)?"
    r"(?:做|进行|给出|提供)?(?:商品)?(?:的)?"
    r"(?:推荐|比较|对比|挑选|筛选|选购|种草|安利)(?:商品|产品|商品卡|一下|一些|了)?"
    r"(?=$|[，。！？；,.!?;]|只|请|告诉)"
    r"|不推荐(?:商品|产品|商品卡)?(?=$|[，。！？；,.!?;]|只|请)"
)
# These ask for care, styling, material or channel advice rather than a product card.
_MATERIAL_QUALITIES = (
    r"透气|吸湿|排湿|排汗|保暖|起球|缩水|掉色|褪色|耐用|耐磨|抗皱|弹性|手感|肤感|亲肤|"
    r"抑菌|抗菌|防臭|闷热|闷|凉快|洗涤|清洗|洗护|打理|保养|寿命|成本|价格走势|涨价"
)
_ADVICE_REQUEST = re.compile(
    r"(?:推荐|挑选|筛选|选用|选择|介绍|说说)[^，。？！,.?；;]{0,24}?"
    r"(?:洗涤剂|洗衣液|洗衣粉|柔顺剂|消毒液|去渍剂|洗涤|清洗|洗护|护理|保养|晾晒|熨烫|收纳|清洁|去渍|"
    r"搭配|穿搭|选购提醒|选购建议|购买建议)"
    r"(?:[。！？?!，,；;\s]*|(?:吧|呢|啊|呀)[。！？?!，,；;\s]*)$"
    r"|(?:推荐|挑选|筛选|选用|选择|介绍|说说)[^，。？！,.?；;]{0,24}?"
    r"洗[^，。？！,.?；;]{0,12}?(?:方法|技巧|建议|方式|步骤|注意事项|用量|洗法)"
    r"|(?:推荐|挑选|筛选|比较|对比|比一比|选用|选择|选购)[^，。？！,.?；;]{0,24}?"
    r"(?:品牌|店铺|商家|平台|渠道|门店|链接)"
    r"|(?:推荐|介绍|说说|讲讲|告诉(?:我)?|分享)(?:一下|一种|一些)?"
    r"(?:怎么|如何|怎样|咋)(?:洗|清洗|洗涤|打理|保养|护理|晾晒|熨烫|收纳)"
)
# A care how-to question does not become a shopping request merely because a budget is present.
_CARE_INQUIRY = re.compile(
    r"(?:怎么|如何|怎样|咋)(?:洗|清洗|洗涤|打理|保养|护理|晾晒|熨烫|收纳)"
    r"|(?:洗|清洗|洗涤|打理|保养|护理|晾晒|熨烫|收纳)[^，。？！,.?；;]{0,12}?"
    r"(?:会不会|是否|能不能|可以吗|行吗|好不好|要不要)"
)
_MATERIAL_COMPARISON = re.compile(
    rf"(?:比较|对比|比一比)[^，。？！,.?；;]{{0,28}}?(?:{_MATERIAL_QUALITIES})[^，。？！,.?；;]{{0,4}}"
    rf"|(?:哪个|哪件|哪款|哪种|谁)(?:更|比较|相对)?(?:{_MATERIAL_QUALITIES})"
)
_PRODUCT_REQUEST = re.compile(
    r"推荐|挑选|筛选|比较|对比|比一比|选购建议|选购推荐|值得买|值得入手|"
    r"哪个好|哪件好|哪款好|哪个更|哪件更|哪款更|买什么|买哪|"
    r"想买|要买|打算买|准备买|购买|入手|只要|买一件|买件|买一款|买几件|"
    r"挑一件|挑一款|挑几件|挑个|选一件|选一款|选几件|选个|种草|安利"
)
_BUDGET_PATTERNS = (
    re.compile(
        r"预算[^0-9]{0,6}?(?:人民币|¥|￥|RMB)?(\d+(?:\.\d+)?)\s*(?:元|块)?"
    ),
    re.compile(
        r"(?:不超过|至多|最高|最多|控制在|封顶)(?:人民币|¥|￥|RMB)?"
        r"(\d+(?:\.\d+)?)\s*(?:元|块)"
    ),
    re.compile(
        r"(?:人民币|¥|￥|RMB)?(\d+(?:\.\d+)?)\s*(?:元|块)?\s*"
        r"(?:以内|以下|之内|封顶|(?:左右)?的?预算)"
    ),
)


def _product_search_request(message: str) -> tuple[bool, float | None]:
    """Gate the synthetic catalog on a shopping request or a stated numeric budget.

    This is a deliberately narrow lexical gate, not a general intent classifier.
    """
    # Drop explicit refusals/shopping constraints before detecting a request.
    # Then remove advice-only sentences so the shopping gate cannot reuse their words.
    text = _NEGATED_RECOMMENDATION.sub(" ", _NEGATED_PURCHASE.sub(" ", message))
    text = _ADVICE_REQUEST.sub(" ", _MATERIAL_COMPARISON.sub(" ", text))
    budget = next(
        (float(match.group(1)) for pattern in _BUDGET_PATTERNS if (match := pattern.search(text))),
        None,
    )
    shopping_request = bool(_GARMENT_CUES.search(text) and _PRODUCT_REQUEST.search(text))
    if (
        budget is not None
        and _GARMENT_CUES.search(text)
        and not _CARE_INQUIRY.search(message)
    ):
        return True, budget
    return shopping_request, None


def _budget_label(budget_status: str) -> str:
    return {
        "within_budget": "预算内",
        "over_budget": "超出预算",
        "not_provided": "未提供预算上限",
    }[budget_status]


def route_after_model(state: ConsultationState) -> str:
    return "finish" if state.get("needs_clarification") else "compare_products"


def compare_products_node(state: ConsultationState) -> dict[str, Any]:
    message = state["message"]
    terms = ["通勤", "短袖", "棉", "涤纶", "混纺", "衬衫", "预算"]
    keywords = [term for term in terms if term in message]
    wants_products, budget = _product_search_request(message)
    products = (
        compare_demo_products(budget=budget, keywords=keywords, limit=4)
        if wants_products
        else []
    )
    answer = state["answer"]
    if products:
        answer += "\n\n以下是项目合成演示商品的规则筛选结果，不代表真实在售商品：\n"
        for product in products:
            price_note = _budget_label(product["budget_status"])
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
async def api_health() -> dict[str, Any]:
    return await health_check()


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
    products = result.get("products", [])
    save_consultation(message, answer, image_name, knowledge, session_id=session_id, products=products)
    session = get_session(session_id)
    return {
        "answer": answer,
        "knowledge": knowledge,
        "products": products,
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
