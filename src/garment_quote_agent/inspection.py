"""Explicit LangGraph flow for one photo attempt: observe → rules → auxiliary cards."""
from __future__ import annotations

from pathlib import Path
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from .rag import search_rule_knowledge
from .rules import evaluate_advice, lookups
from .services import ModelServiceError, observe_inspection_photo


class InspectionState(TypedDict, total=False):
    image: bytes
    mime_type: str
    view: str
    note: str
    ruleset: dict[str, Any]
    existing_evidence: list[dict[str, Any]]
    garment_id: str
    db_path: str
    observation: dict[str, Any]
    advice: dict[str, Any]
    retrieval: dict[str, Any]


async def observe_node(state: InspectionState) -> dict[str, Any]:
    views = lookups(state["ruleset"])["views"]
    observation = await observe_inspection_photo(
        state["image"], state["mime_type"], view=state["view"],
        view_label=views[state["view"]], note=state.get("note", ""),
        ruleset_text=state["ruleset"]["ruleset"]["label"],
    )
    return {"observation": observation}


async def rules_node(state: InspectionState) -> dict[str, Any]:
    # Invalid attempts are kept as attempts but never evaluated as defect evidence.
    attempt = {
        "view": state["view"], "garment_id": state.get("garment_id", ""), **state["observation"],
    }
    advice = evaluate_advice(
        state["ruleset"], [*state.get("existing_evidence", []), attempt],
        garment_id=state.get("garment_id"),
    )
    return {"advice": advice}


async def cards_node(state: InspectionState) -> dict[str, Any]:
    advice = state["advice"]
    verdict = advice["advice"]
    if verdict == "awaiting_evidence":
        return {"retrieval": {"status": "not_needed", "cards": [], "for_advice": verdict,
                              "message": "当前待补证，先补齐清晰照片；暂不检索处置规则卡。"}}
    if verdict not in {"rework", "downgrade", "release"}:
        return {"retrieval": {"status": "not_needed", "cards": [], "for_advice": verdict,
                              "message": "当前转人工现场复核，不提供处置规则卡；请按企业正式流程处理。"}}
    query = " ".join([advice["label"], advice.get("summary", ""), *[r["title"] for r in advice["rules"]]])
    try:
        cards = await search_rule_knowledge(Path(state["db_path"]), query, state["ruleset"], limit=3)
        if not cards:
            raise ModelServiceError("规则卡库为空。")
        return {"retrieval": {"status": "ready", "cards": cards, "for_advice": verdict,
                              "message": "检索到关联教学规则卡，供核对依据；判定由版本化规则给出，不由相似度决定。"}}
    except Exception:
        # RAG is explanatory only. Do not leak model/embedding credentials or block rules.
        return {"retrieval": {"status": "degraded", "cards": [], "for_advice": verdict,
                              "message": "规则知识检索暂不可用；确定性规则建议与证据判定不受影响。"}}


def build_inspection_graph():
    builder = StateGraph(InspectionState)
    builder.add_node("observe_photo", observe_node)
    builder.add_node("apply_rules", rules_node)
    builder.add_node("retrieve_rule_cards", cards_node)
    builder.add_edge(START, "observe_photo")
    builder.add_edge("observe_photo", "apply_rules")
    builder.add_edge("apply_rules", "retrieve_rule_cards")
    builder.add_edge("retrieve_rule_cards", END)
    return builder.compile()


inspection_graph = build_inspection_graph()
