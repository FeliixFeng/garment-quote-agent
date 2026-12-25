"""Inspection vocabulary, observation validation and the versioned rule engine.

Rules are deliberately independent of the LLM and of vector retrieval. The source
of truth is data/qc_rules.json; these functions only map validated visible facts
to a suggestion and the reasons for it.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

RULES_PATH = Path(__file__).resolve().parents[2] / "data" / "qc_rules.json"
DEFECT_TYPES = {"stain", "tear_or_hole", "open_seam", "missing_or_broken_button", "loose_thread", "other"}
SEVERITIES = {"minor", "major", "unknown"}
ZONES = {"primary", "secondary", "unknown"}
QUALITIES = {"clear", "blurry", "partial", "unclear"}
VIEW_IDS = {"front", "back"}
DECISIONS = {"rework", "downgrade", "release"}
ADVICE_LABELS = {
    "awaiting_evidence": "待补证",
    "manual_review": "转人工现场复核",
    "rework": "建议返工",
    "downgrade": "建议降级",
    "release": "建议放行",
}
STATUS_LABELS = {
    "collecting": "待补证",
    "manual_review": "待现场复核",
    "awaiting_confirmation": "待人工确认",
    "archived": "已归档",
}


class ObservationError(ValueError):
    pass


@lru_cache(maxsize=4)
def load_rules(path: str | None = None) -> dict[str, Any]:
    target = Path(path) if path else RULES_PATH
    data = json.loads(target.read_text(encoding="utf-8"))
    required = {"ruleset", "order", "garment", "views", "quality", "defect_types",
                "severities", "zones", "dispositions", "rules", "notice", "knowledge"}
    if not required.issubset(data):
        raise ValueError("规则文件缺少必要字段")
    return data


def lookups(ruleset: dict[str, Any]) -> dict[str, dict[str, str]]:
    return {
        "views": {x["id"]: x["label"] for x in ruleset["views"]},
        "view_guides": {x["id"]: x.get("guide", "") for x in ruleset["views"]},
        "quality": {x["id"]: x["label"] for x in ruleset["quality"]},
        "defect_types": {x["id"]: x["label"] for x in ruleset["defect_types"]},
        "severities": {x["id"]: x["label"] for x in ruleset["severities"]},
        "zones": {x["id"]: x["label"] for x in ruleset["zones"]},
        "dispositions": {x["id"]: x for x in ruleset["dispositions"]},
        "rules": {x["id"]: x for x in ruleset["rules"]},
    }


def _text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def validate_observation(data: Any) -> dict[str, Any]:
    """Fail closed on a malformed model response. Never invent visible defects."""
    if not isinstance(data, dict):
        raise ObservationError("观察结果不是对象")
    quality = data.get("quality")
    if quality not in QUALITIES:
        raise ObservationError("照片质量枚举无效")
    summary = _text(data.get("summary"), 260)
    raw_defects = data.get("defects", [])
    if not isinstance(raw_defects, list) or len(raw_defects) > 12:
        raise ObservationError("异常记录格式或数量无效")
    defects: list[dict[str, str]] = []
    if quality != "clear":
        # An unusable image is a failed attempt only. Do not turn guessed defects into evidence.
        raw_defects = []
    for item in raw_defects:
        if not isinstance(item, dict):
            raise ObservationError("单条观察格式无效")
        kind, zone, severity = item.get("type"), item.get("zone"), item.get("severity")
        description = _text(item.get("description"), 200)
        if kind not in DEFECT_TYPES or zone not in ZONES or severity not in SEVERITIES:
            raise ObservationError("缺陷类别、区域或程度不在约定词表内")
        if not description:
            raise ObservationError("缺陷缺少可见描述")
        defects.append({
            "type": kind, "zone": zone, "severity": severity, "description": description,
        })
    if quality == "clear" and not summary:
        raise ObservationError("观察摘要缺失")
    return {"quality": quality, "summary": summary, "defects": defects}


def _rule_brief(rule: dict[str, Any]) -> dict[str, str]:
    return {key: rule[key] for key in ("id", "title", "advice", "condition", "explanation")}


def evaluate_advice(
    ruleset: dict[str, Any], evidence: list[dict[str, Any]], retrieval: dict[str, Any] | None = None,
    *, garment_id: str | None = None,
) -> dict[str, Any]:
    """Apply the documented gates and rules to persisted evidence rows.

    `evidence` contains only stored attempts, each with view, quality, defects.
    Invalid attempts never reach the observation branch. No model output or text
    note can override a rule; only a human decision is recorded separately.

    ``garment_id`` is the physical sample this case is bound to. Every attempt,
    including invalid quality photos, must carry that same identity. If binding
    is supplied or any row already carries a garment id, identity is a hard gate:
    a missing, legacy or different identity never produces a disposition and
    never unlocks human confirmation. Pure rule-table tests that pass neither
    keep the legacy rule-only semantics.
    """
    lk = lookups(ruleset)
    views = [v["id"] for v in ruleset["views"]]
    identity_enforced = garment_id is not None or any("garment_id" in e for e in evidence)
    bound = (garment_id or "").strip().upper() if isinstance(garment_id, str) else ""
    valid_bound = bool(bound) and bound not in {"LEGACY-UNBOUND"}
    identity_ok = True
    identity_message = ""
    if identity_enforced:
        mismatched = sorted({str(e.get("garment_id") or "（未绑定）").upper() for e in evidence
                             if str(e.get("garment_id") or "").strip().upper() != bound})
        identity_ok = valid_bound and not mismatched
        if identity_ok:
            identity_message = f"正、背面取证均绑定样衣 {bound}（内领标 {ruleset['order']['style_no']}-{bound}）。"
        else:
            identity_message = ("正、背面照片未能证明来自同一件样衣，不形成处置建议。请转人工现场复核，或新建绑定该样衣的案卷。"
                                if mismatched else "历史案卷或未绑定样衣的案卷不能核对正、背面同件关系，不形成处置建议；请新建绑定具体样衣的案卷。")
        if not identity_ok:
            id_rule = _rule_brief(lk["rules"]["ID-01"])
            return {
                "advice": "manual_review", "label": ADVICE_LABELS["manual_review"],
                "summary": "同件取证校验未通过：" + identity_message,
                "next_step": "转人工现场复核，或为具体样衣新建案卷并只提交该件样衣的正面、背面照片；本工作台不能确认出单。",
                "rule_ids": [id_rule["id"]], "rules": [id_rule],
                "evidence_complete": False, "missing_views": [], "missing_view_labels": [],
                "can_confirm": False, "ruleset": ruleset["ruleset"],
                "identity_ok": False, "identity_message": identity_message,
                "retrieval": {"status": "not_needed", "cards": [],
                              "message": "同件取证校验未通过，不提供处置规则卡；请核对实物件号。"},
                "notice": ruleset["notice"],
            }
    valid = {e["view"] for e in evidence if e.get("quality") == "clear"}
    missing = [v for v in views if v not in valid]
    invalid_attempted = [v for v in views if any(e["view"] == v and e.get("quality") != "clear" for e in evidence)]
    # Observations are only actionable when they came from a valid photo.
    observed = [
        d for e in evidence if e.get("quality") == "clear" for d in e.get("defects", [])
    ]
    complete = not missing
    triggered: list[dict[str, Any]] = []
    advice: str
    if not complete:
        advice = "awaiting_evidence"
        if len(invalid_attempted) < len(missing) or any(e.get("quality") != "clear" for e in evidence):
            # At least one failed attempt explains why one perspective is still not covered.
            if any(e.get("quality") != "clear" for e in evidence):
                triggered.append(_rule_brief(lk["rules"]["IMG-01"]))
        if any(v not in invalid_attempted for v in missing) or not triggered:
            triggered.append(_rule_brief(lk["rules"]["EVI-01"]))
        missing_labels = "、".join(lk["views"][v] for v in missing)
        retake = [e for e in evidence if e.get("quality") != "clear"]
        if retake:
            summary = f"当前仍缺 {missing_labels} 的清晰有效照片。质量不足的照片不计入覆盖，请重拍对应视角后再判定。"
            next_step = f"重拍 {missing_labels}；清晰有效后自动重新评估。"
        else:
            summary = f"尚缺 {missing_labels}。先取证，后给出建议；已看到的异常暂不形成正式处置建议。"
            next_step = f"补齐 {missing_labels} 的清晰照片。"
        if len(missing) < len(views) and not any(e.get("quality") != "clear" for e in evidence):
            # A valid first view does not permit any disposition on its own.
            next_step = f"已记录有效视角，继续补拍 {missing_labels}。"
    else:
        other = [d for d in observed if d["type"] == "other"]
        uncertain = [d for d in observed if d["type"] == "stain" and (d["severity"] == "unknown" or d["zone"] == "unknown")]
        if other or uncertain:
            advice = "manual_review"
            triggered = [_rule_brief(lk["rules"]["MAN-01"])]
            reasons = []
            if other:
                reasons.append("存在无法归入约定类别的可见异常")
            if uncertain:
                reasons.append("污渍的程度或区域无法从当前照片确认")
            summary = "；".join(reasons) + "。不直接给出返工、降级或放行建议。"
            next_step = "转人工现场复核，按企业正式流程处理；当前工作台不能确认出单。"
        else:
            stains = [d for d in observed if d["type"] == "stain"]
            threads = [d for d in observed if d["type"] == "loose_thread"]
            structural = [d for d in observed if d["type"] in ("tear_or_hole", "open_seam")]
            buttons = [d for d in observed if d["type"] == "missing_or_broken_button"]
            rework_rules: list[dict[str, Any]] = []
            if structural:
                rework_rules.append(_rule_brief(lk["rules"]["STRUCT-01"]))
            if buttons:
                rework_rules.append(_rule_brief(lk["rules"]["HARD-01"]))
            stain_needs_rework = any(
                d["severity"] == "major" or d["zone"] == "primary" for d in stains
            ) or len(stains) > 1
            if stain_needs_rework:
                rework_rules.append(_rule_brief(lk["rules"]["STAIN-01"]))
            if threads:
                rework_rules.append(_rule_brief(lk["rules"]["THREAD-01"]))
            if rework_rules:
                advice = "rework"
                triggered = rework_rules
                reasons = "；".join(
                    {"STRUCT-01": "存在破洞、撕裂或缝口开裂", "HARD-01": "存在纽扣缺失或明显破损",
                     "STAIN-01": "污渍明显、在主视区或不止一处", "THREAD-01": "可见浮线需整理"}[r["id"]]
                    for r in rework_rules
                )
                summary = f"正面与背面证据齐全。{reasons}，建议返修工位处理并复检。"
                next_step = lk["dispositions"]["rework"]["next"]
            elif len(stains) == 1 and stains[0]["severity"] == "minor" and stains[0]["zone"] == "secondary":
                advice = "downgrade"
                triggered = [_rule_brief(lk["rules"]["DOWN-01"])]
                summary = "正面与背面证据齐全，仅一处次显区轻微污渍，无其他需返工项。建议降级，须质量 / 业务明确批准可接收。"
                next_step = lk["dispositions"]["downgrade"]["next"]
            else:
                advice = "release"
                triggered = [_rule_brief(lk["rules"]["REL-01"])]
                summary = "正面与背面证据齐全清晰，本次未观察到教学规则列明的可见外观缺陷。请质检员核对实物后确认。"
                next_step = lk["dispositions"]["release"]["next"]
    if not triggered:  # defensive: every outcome must carry an explicit rule reason
        triggered = [_rule_brief(lk["rules"]["EVI-01"])]
    can_confirm = complete and advice in DECISIONS and identity_ok
    return {
        "advice": advice,
        "label": ADVICE_LABELS[advice],
        "summary": summary,
        "next_step": next_step,
        "rule_ids": [r["id"] for r in triggered],
        "rules": triggered,
        "evidence_complete": complete,
        "missing_views": missing,
        "missing_view_labels": [lk["views"][v] for v in missing],
        "can_confirm": can_confirm,
        "identity_ok": identity_ok,
        "identity_message": identity_message,
        "ruleset": ruleset["ruleset"],
        "retrieval": retrieval or {"status": "pending", "message": "尚未检索规则知识。"},
        "notice": ruleset["notice"],
    }


def needs_confirmation_reason(advice: str, decision: str, reason: str) -> str | None:
    """Return a validation message for the human sign-off, or None if valid."""
    if decision not in DECISIONS:
        return "实际处置只能是返工、降级或放行。"
    if decision == "downgrade" and not reason.strip():
        return "确认降级须填写批准依据或接收用途，采纳建议时也不能省略。"
    if decision != advice and not reason.strip():
        return "人工改判必须填写理由。"
    return None


def present_case(case: dict[str, Any], archived: bool = False) -> dict[str, Any]:
    """Add display labels without changing what the rule engine or human decided.

    For archived reports the payload was produced from this function once at
    confirmation time. Reading a report never re-runs the model or rules.
    """
    rs = case["ruleset"]
    lk = lookups(rs)
    advice = case.get("advice") or {
        "advice": "awaiting_evidence", "label": ADVICE_LABELS["awaiting_evidence"],
        "summary": "已受理，等待提交第一张取证照片。先取证，后给出建议。",
        "next_step": "先拍正面全貌，再补背面全貌。", "rule_ids": [], "rules": [],
        "evidence_complete": False, "missing_views": [v["id"] for v in rs["views"]],
        "missing_view_labels": [v["label"] for v in rs["views"]],
        "can_confirm": False, "ruleset": rs["ruleset"], "notice": rs["notice"],
        "retrieval": {"status": "not_needed", "cards": [], "message": "当前待补证，不检索处置规则卡。"},
    }
    gid = case.get("garment_id") or ""
    bound_ok = bool(gid) and gid != "legacy-unbound"
    garment_code = f"{rs['order']['style_no']}-{gid}" if bound_ok else None
    # Defensive repair for legacy rows migrated before this rule existed: a
    # pre-binding case must always present as the identity gate, never as a
    # confirmable disposition. Archived payloads keep their historical snapshot.
    if not archived and not bound_ok and case.get("status") in ("manual_review", "awaiting_confirmation", "collecting"):
        id_rule = _rule_brief(lk["rules"]["ID-01"])
        case = {**case, "status": "manual_review", "advice": {
            "advice": "manual_review", "label": ADVICE_LABELS["manual_review"],
            "summary": "同件取证校验未通过：历史案卷没有绑定具体样衣，不能证明正、背面来自同一件成衣，不形成处置建议。",
            "next_step": "转人工现场复核，或为具体样衣新建案卷并重新取证；本工作台不能确认出单。",
            "rule_ids": ["ID-01"], "rules": [id_rule], "evidence_complete": False,
            "missing_views": [], "missing_view_labels": [], "can_confirm": False,
            "identity_ok": False, "identity_message": "历史案卷未绑定具体样衣，正背面同件关系无法核对。",
            "ruleset": rs["ruleset"], "notice": rs["notice"],
            "retrieval": {"status": "not_needed", "cards": [], "message": "同件取证校验未通过，不提供处置规则卡。"},
        }}
        advice = case["advice"]
    evidence = []
    for item in case.get("evidence", []):
        evidence.append({
            **item,
            "garment_code": f"{rs['order']['style_no']}-{item['garment_id']}" if item.get("garment_id") and item["garment_id"] != "legacy-unbound" else None,
            "view_label": lk["views"].get(item["view"], item["view"]),
            "quality_label": lk["quality"].get(item["quality"], item["quality"]),
            "defects": [
                {**d, "type_label": lk["defect_types"].get(d["type"], d["type"]),
                 "severity_label": lk["severities"].get(d["severity"], d["severity"]),
                 "zone_label": lk["zones"].get(d["zone"], d["zone"])}
                for d in item.get("defects", [])
            ],
        })
    confirmation = case.get("confirmation")
    advice_id = advice["advice"]
    confirmed_decision = confirmation["decision"] if confirmation else None
    actual = confirmed_decision or (advice_id if advice_id in DECISIONS else None)
    disposition = lk["dispositions"].get(actual) if actual else None
    missing = advice.get("missing_views")
    if missing is None:
        valid = {e["view"] for e in evidence if e.get("quality") == "clear"}
        missing = [v["id"] for v in rs["views"] if v["id"] not in valid]
    return {
        **case, "evidence": evidence, "advice": advice, "ruleset": rs,
        "garment_code": garment_code, "identity_ok": bound_ok,
        "order": rs["order"], "garment": rs["garment"], "status_label": STATUS_LABELS.get(case["status"], case["status"]),
        "views": rs["views"], "missing_views": missing,
        "dispositions": rs["dispositions"], "notice": rs["notice"],
        "actual_decision": actual,
        "actual_label": disposition["label"] if disposition else None,
        "next_step": disposition["next"] if disposition else advice.get("next_step"),
        "handoff": disposition["handoff"] if disposition else None,
    }
