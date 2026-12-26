from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import settings
from .inspection import inspection_graph
from .rules import DECISIONS, QUALITIES, VIEW_IDS, load_rules, present_case
from .services import ModelServiceError, health_check
from .storage import (
    CaseConflict, CaseNotFound, GarmentIdentityError, confirm_case, create_case, garment_code,
    get_case, get_by_case_no, get_evidence_file_info, get_report, initialize, list_cases,
    record_attempt, validate_garment_id,
)

PACKAGE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = PACKAGE_DIR / "static" / "dist"
SAMPLES_DIR = Path(__file__).resolve().parents[2] / "data" / "samples"
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_NOTE_LENGTH = 400
IMAGE_FORMATS = {
    "image/jpeg": ("jpg", lambda b: b.startswith(b"\xff\xd8\xff")),
    "image/png": ("png", lambda b: b.startswith(b"\x89PNG\r\n\x1a\n")),
    "image/gif": ("gif", lambda b: b.startswith((b"GIF87a", b"GIF89a"))),
    "image/webp": ("webp", lambda b: len(b) >= 12 and b[:4] == b"RIFF" and b[8:12] == b"WEBP"),
}


class CreateInspectionBody(BaseModel):
    garment_id: str = Field(min_length=1, max_length=12)


class ConfirmBody(BaseModel):
    decision: str = Field(min_length=1, max_length=40)
    confirmer: str = Field(min_length=1, max_length=80)
    reason: str = Field(default="", max_length=1000)


def _ruleset() -> dict[str, Any]:
    return load_rules()


def _present(case: dict[str, Any]) -> dict[str, Any]:
    return present_case(case)


def _sample_metadata() -> list[dict[str, Any]]:
    path = SAMPLES_DIR / "samples.json"
    if not path.is_file():
        return []
    items = json.loads(path.read_text(encoding="utf-8"))
    for item in items:
        item["image_url"] = f"/api/samples/{item['id']}/image"
        if item.get("garment_id"):
            item["garment_code"] = garment_code(item["garment_id"])
    return items


def _teaching_sample_catalog() -> list[dict[str, Any]]:
    """Bundled teaching samples keyed by file content (sha256 → identity).

    For these synthetic images the printed machine-readable label (and the file
    content itself) is authoritative, unlike a real photo where the operator
    must check the physical garment. Only files that match the manifest hash
    are considered; any other upload is treated as a normal photo.
    """
    items = _sample_metadata()
    matched: list[dict[str, Any]] = []
    for item in items:
        target = SAMPLES_DIR / item["file"]
        if not target.is_file():
            continue
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        if digest == item.get("sha256"):
            matched.append({**item, "actual_sha256": digest})
    return matched


def _sample_identity_error(content: bytes, bound: str, view: str) -> str | None:
    """Reject a teaching-sample photo that shows a different garment or view.

    Returns a human-readable reason, or None when the content is not one of the
    bundled samples or matches the case binding and requested view.
    """
    digest = hashlib.sha256(content).hexdigest()
    sample = next((s for s in _teaching_sample_catalog() if s["actual_sha256"] == digest), None)
    if sample is None:
        return None
    actual = sample["garment_id"]
    if actual != bound:
        return (
            f"照片内容是教学样图「{sample['title']}」（样衣 {actual}），与本案卷绑定的样衣 {bound}"
            f"（内领标 {garment_code(bound)}）不是同一件。照片未入库、不计入证据；"
            f"请上传样衣 {bound} 的照片，或另建绑定样衣 {actual} 的案卷。"
        )
    if sample["view"] != view:
        return (
            f"这张教学样图是「{sample['title']}」，不是本案卷当前选择的"
            f"{'正面全貌' if view == 'front' else '背面全貌'}。请用对应视角的同一件样衣照片。"
        )
    return None


app = FastAPI(title="织见 · 成衣外观质检", version="1.0.0")
app.mount("/assets", StaticFiles(directory=FRONTEND_DIR / "assets"), name="assets")


@app.on_event("startup")
async def startup() -> None:
    initialize()
    settings.evidence_dir.mkdir(parents=True, exist_ok=True)
    # Fail at startup if the versioned rules file is malformed or incomplete.
    _ruleset()


@app.get("/api/health")
async def api_health() -> dict[str, Any]:
    return await health_check()


@app.get("/api/order")
async def api_order() -> dict[str, Any]:
    rules = _ruleset()
    return {
        "order": rules["order"], "garment": rules["garment"], "ruleset": rules["ruleset"],
        "notice": rules["notice"], "views": rules["views"], "quality": rules["quality"],
        "defect_types": rules["defect_types"], "severities": rules["severities"], "zones": rules["zones"],
        "dispositions": rules["dispositions"], "rules": rules["rules"],
    }


@app.get("/api/samples")
async def api_samples() -> dict[str, list[dict[str, Any]]]:
    return {"items": [i for i in _sample_metadata() if (SAMPLES_DIR / i["file"]).is_file()]}


@app.get("/api/samples/{sample_id}/image")
async def api_sample_image(sample_id: str) -> FileResponse:
    item = next((x for x in _sample_metadata() if x["id"] == sample_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="未找到这张教学样图。")
    target = (SAMPLES_DIR / item["file"]).resolve()
    if target.parent != SAMPLES_DIR.resolve() or not target.is_file():
        raise HTTPException(status_code=404, detail="未找到这张教学样图。")
    return FileResponse(target, media_type=item["mime"], filename=item["file"])


@app.get("/api/inspections")
async def api_inspections(
    q: str = Query(default="", max_length=120),
    status: str = Query(default="", max_length=32),
    limit: int = Query(default=100, ge=1, le=200),
) -> dict[str, Any]:
    if status and status not in {"collecting", "manual_review", "awaiting_confirmation", "archived"}:
        raise HTTPException(status_code=422, detail="未知的检验状态筛选。")
    return list_cases(query=q, status=status, limit=limit)


@app.post("/api/inspections", status_code=201)
async def api_create_inspection(body: CreateInspectionBody) -> dict[str, Any]:
    try:
        garment = validate_garment_id(body.garment_id)
    except GarmentIdentityError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _present(create_case(_ruleset(), garment))


@app.get("/api/inspections/{case_id}")
async def api_inspection_detail(case_id: str) -> dict[str, Any]:
    case = get_case(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="未找到这个检验案卷。")
    return _present(case)


def _validated_image(image: UploadFile, content: bytes) -> tuple[str, str]:
    content_type = image.content_type or ""
    if content_type not in IMAGE_FORMATS:
        raise HTTPException(status_code=400, detail="照片格式仅支持 JPEG、PNG、WEBP 或 GIF。")
    ext, sniff = IMAGE_FORMATS[content_type]
    if not content or not sniff(content):
        raise HTTPException(status_code=400, detail="文件内容与图片格式不符或为空，请上传真实照片文件。")
    return ext, content_type


@app.post("/api/inspections/{case_id}/evidence")
async def api_submit_evidence(
    case_id: str,
    view: str = Form(...),
    garment_id: str = Form(...),
    note: str = Form(default=""),
    image: UploadFile = File(...),
) -> dict[str, Any]:
    if view not in VIEW_IDS:
        raise HTTPException(status_code=400, detail="提交视角只能是正面全貌或背面全貌。")
    if len(note.strip()) > MAX_NOTE_LENGTH:
        raise HTTPException(status_code=400, detail=f"文字备注不超过 {MAX_NOTE_LENGTH} 字；文字不替代照片证据。")
    case = get_case(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="未找到这个检验案卷。")
    if case["status"] != "collecting":
        raise HTTPException(status_code=409, detail="当前已形成判定建议，不能追加照片；已归档案卷同样不可追加。")
    bound = case.get("garment_id") or ""
    declared = (garment_id or "").strip().upper()
    if not bound or bound == "legacy-unbound":
        raise HTTPException(status_code=409, detail="该案卷未绑定具体样衣，不能提交新照片；请新建绑定具体样衣的案卷。")
    if not declared:
        raise HTTPException(status_code=422, detail=f"请声明照片所属的成衣件号（本案卷绑定样衣 {bound}）；无法确认同一件的照片不能入库。")
    if declared != bound.upper():
        raise HTTPException(
            status_code=409,
            detail=f"正背面必须来自同一件样衣：本案卷绑定样衣 {bound}（内领标 {garment_code(bound)}），但提交声明的照片属于样衣 {declared}。照片未入库、不计入证据；请补拍样衣 {bound} 对应视角，或另建绑定样衣 {declared} 的案卷。",
        )
    if any(e["view"] == view and e["quality"] == "clear" for e in case["evidence"]):
        raise HTTPException(status_code=409, detail="该视角已有清晰有效照片，不重复采集；请补拍尚缺的视角。")
    content = await image.read(MAX_IMAGE_BYTES + 1)
    if len(content) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="单张照片不能超过 8 MB。")
    ext, mime = _validated_image(image, content)
    sample_error = _sample_identity_error(content, bound.upper(), view)
    if sample_error:
        raise HTTPException(status_code=409, detail=sample_error)
    original_name = Path(image.filename or f"evidence.{ext}").name[:180]
    rules = _ruleset()
    try:
        result = await inspection_graph.ainvoke({
            "image": content, "mime_type": mime, "view": view, "note": note.strip()[:MAX_NOTE_LENGTH],
            "ruleset": rules, "existing_evidence": case["evidence"], "garment_id": bound,
            "db_path": str(settings.database_path),
        })
    except ModelServiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    observation = result["observation"]
    # Only a schema-valid observation and readable photo reach durable storage.
    stored_name = f"{uuid.uuid4().hex}.{ext}"
    settings.evidence_dir.mkdir(parents=True, exist_ok=True)
    stored_path = settings.evidence_dir / stored_name
    stored_path.write_bytes(content)
    metadata = {
        "note": note.strip()[:MAX_NOTE_LENGTH], "original_name": original_name,
        "stored_name": stored_name, "mime": mime, "size_bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(), "observation_model": settings.ark_model,
    }
    try:
        updated, attempt_id = record_attempt(
            case_id, view, observation, ruleset=rules, metadata=metadata, garment_id=bound,
            retrieval=result.get("retrieval"), path=None,
        )
    except GarmentIdentityError as exc:
        stored_path.unlink(missing_ok=True)
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except CaseConflict as exc:
        stored_path.unlink(missing_ok=True)
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception:
        stored_path.unlink(missing_ok=True)
        raise
    presented = _present(updated)
    return {"case": presented, "attempt": next(e for e in presented["evidence"] if e["id"] == attempt_id)}


@app.get("/api/inspections/{case_id}/evidence/{evidence_id}/image")
async def api_evidence_image(case_id: str, evidence_id: int) -> FileResponse:
    item = get_evidence_file_info(case_id, evidence_id)
    if item is None:
        raise HTTPException(status_code=404, detail="未找到这条取证照片。")
    evidence_dir = settings.evidence_dir.resolve()
    target = (evidence_dir / item["stored_name"]).resolve()
    if target.parent != evidence_dir or target.name != item["stored_name"] or not target.is_file():
        raise HTTPException(status_code=404, detail="照片文件不存在或已被移走。")
    return FileResponse(target, media_type=item["mime"], filename=item["original_name"])


@app.post("/api/inspections/{case_id}/confirm")
async def api_confirm(case_id: str, body: ConfirmBody) -> dict[str, Any]:
    if body.decision not in DECISIONS:
        raise HTTPException(status_code=422, detail="实际处置只能是返工、降级或放行。")
    try:
        result = confirm_case(case_id, decision=body.decision, confirmer=body.confirmer, reason=body.reason)
    except CaseNotFound as exc:
        raise HTTPException(status_code=404, detail="未找到这个检验案卷。") from exc
    except CaseConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"report_no": result["report_no"], "case": _present(result["case"])}


@app.get("/api/reports/{report_no}")
async def api_report(report_no: str) -> dict[str, Any]:
    report = get_report(report_no)
    if report is None:
        raise HTTPException(status_code=404, detail="未找到这张处置单。")
    return report


@app.get("/{path:path}", include_in_schema=False)
async def frontend_route(path: str):
    if path.startswith("api/") or path.startswith("assets/"):
        raise HTTPException(status_code=404, detail="没有找到这个资源或接口。")
    index = FRONTEND_DIR / "index.html"
    if not index.is_file():
        raise HTTPException(status_code=503, detail="前端尚未构建。请先运行 npm run build。")
    return FileResponse(index)
