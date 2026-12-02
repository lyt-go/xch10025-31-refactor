"""宣教发布核对与威胁评估依据工作台接口。

路由分两组：
- 宣教侧：``/api/public_education/{material_id}/...`` 候选入口、发布请求、核对登记、提交；
- 评估侧：``/api/threat_assessment/publicity-bases`` 仍可支撑宣教的评估与引用范围、
  候选详情上的「仅内部材料」用途限制与迟到更正。

另有一组 ``/api/publicity/...`` 同义别名，便于工作台与外部脚本按工作流语义调用。
所有业务判断都在 ``app/services`` 中，路由只做参数分派与回执包装。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.schemas import (
    ActionPayload,
    CorrectionPayload,
    PublicationRequestPayload,
    UsageRestrictionPayload,
    VerificationPayload,
)
from app.services import service_for
from app.services.publicity import _material_or_none, candidates_for_material, workflow_service

router = APIRouter(prefix="/api", tags=["宣教发布核对"])


def _education_service():
    return service_for("public_education")


def _threat_service():
    return service_for("threat_assessment")


# ─────────────────────────── 宣教侧：候选入口与详情 ───────────────────────────

@router.get("/threat_assessment/publicity-bases")
def publicity_bases(only_supporting: bool = Query(default=False)) -> dict[str, Any]:
    """评估负责人工作台：仍能支撑宣教的评估及可识别的资料引用范围。

    注意：本静态路由必须先于资源路由的 ``/api/{module}/{entry_id}`` 注册，
    否则 ``publicity-bases`` 会被当作评估报告 id。
    """
    return workflow_service.publicity_bases(only_supporting=only_supporting)


@router.get("/public_education/{material_id}/candidates")
def list_candidates(material_id: int, channel: str | None = Query(default=None)) -> dict[str, Any]:
    """待发资料详情页的「评估候选入口」：主题别名命中、签发状态、用途限制与资格结果。"""
    material, view = candidates_for_material(material_id, channel)
    if material is None:
        raise HTTPException(status_code=404, detail=f"宣教资料 {material_id} 不存在")
    return {"ok": True, "material": material, **(view or {})}


@router.get("/public_education/{material_id}/publicity-detail")
def publicity_detail(material_id: int) -> dict[str, Any]:
    """重新打开待发资料详情：资料、全部发布请求、已受理核对快照与候选视图。"""
    detail = workflow_service.reopen_material(material_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"宣教资料 {material_id} 不存在")
    return {"ok": True, **detail}


@router.get("/public_education/{material_id}/requests")
def list_material_requests(material_id: int) -> dict[str, Any]:
    if _material_or_none(material_id) is None:
        raise HTTPException(status_code=404, detail=f"宣教资料 {material_id} 不存在")
    items = workflow_service.list_requests(material_id)
    return {"ok": True, "items": items, "total": len(items)}


@router.post("/public_education/{material_id}/requests")
def create_material_request(material_id: int, payload: PublicationRequestPayload) -> dict[str, Any]:
    """为这份原稿建立一个发布请求（每次发起都是独立请求，核对记录互不挪用）。"""
    if _material_or_none(material_id) is None:
        raise HTTPException(status_code=404, detail=f"宣教资料 {material_id} 不存在")
    request, error = workflow_service.create_request(material_id, payload.model_dump())
    if error:
        return {"ok": False, "message": error}
    return {"ok": True, "message": f"发布请求#{request['id']}已建立，可从评估候选入口核对候选", "request": request}


@router.post("/public_education/{material_id}/verify")
def verify_material_candidate(material_id: int, payload: VerificationPayload) -> dict[str, Any]:
    """从候选入口核对某个评估候选，登记到该资料当前（或新建）的发布请求。"""
    if _material_or_none(material_id) is None:
        raise HTTPException(status_code=404, detail=f"宣教资料 {material_id} 不存在")
    request, check, error = workflow_service.register_check(
        None, material_id, payload.model_dump()
    )
    if error:
        return {"ok": False, "message": error}
    assert request is not None and check is not None
    return {
        "ok": True,
        "message": _check_receipt(check),
        "request": request,
        "check": check,
    }


@router.post("/public_education/{material_id}/publish")
def publish_material(material_id: int, payload: ActionPayload) -> dict[str, Any]:
    """从宣教实际提交原稿：走与通用动作一致的发布判断，但可携带发布请求上下文。"""
    entry, message = _education_service().run_action(
        material_id,
        payload.action.strip() or "发布资料",
        request_id=payload.request_id,
        verification_id=payload.verification_id,
        assessment_id=payload.assessment_id,
        channel=payload.channel,
        operator=payload.operator,
    )
    request = None
    rid = payload.request_id
    if rid is None and entry is not None and entry.get("发布依据请求ID") is not None:
        rid = entry.get("发布依据请求ID")
    if rid is not None:
        request = workflow_service.get_request(int(rid))
    return {
        "ok": entry is not None,
        "message": message,
        "entry": entry,
        "request": request,
        "basis": (entry or {}).get("发布依据") if entry else None,
    }


# ─────────────────────────── 发布请求与核对记录 ───────────────────────────

@router.get("/publication-requests/{request_id}")
def get_publication_request(request_id: int) -> dict[str, Any]:
    request = workflow_service.get_request(request_id)
    if request is None:
        raise HTTPException(status_code=404, detail=f"发布请求 {request_id} 不存在")
    return {"ok": True, "request": request}


@router.get("/publication-requests/{request_id}/checks")
def list_request_checks(request_id: int) -> dict[str, Any]:
    request = workflow_service.get_request(request_id)
    if request is None:
        raise HTTPException(status_code=404, detail=f"发布请求 {request_id} 不存在")
    checks = request.get("checks", []) or []
    return {"ok": True, "request_id": request_id, "items": checks, "total": len(checks)}


@router.post("/publication-requests/{request_id}/checks")
def register_request_check(request_id: int, payload: VerificationPayload) -> dict[str, Any]:
    """把一次候选核对登记到指定发布请求，受理即留存候选当时快照与结果。"""
    request, check, error = workflow_service.register_check(
        request_id, None, payload.model_dump()
    )
    if error:
        return {"ok": False, "message": error}
    assert request is not None and check is not None
    return {
        "ok": True,
        "message": _check_receipt(check),
        "request": request,
        "check": check,
    }


@router.post("/publication-requests/{request_id}/submit")
def submit_publication_request(request_id: int, payload: ActionPayload | None = None) -> dict[str, Any]:
    """在某个发布请求下提交原稿发布：可接用本请求已核候选，候选变化则暂缓。"""
    request = workflow_service.get_request(request_id)
    if request is None:
        raise HTTPException(status_code=404, detail=f"发布请求 {request_id} 不存在")
    payload = payload or ActionPayload(action="发布资料")
    material_id = int(request["material_id"])
    entry, message = _education_service().run_action(
        material_id,
        payload.action.strip() or "发布资料",
        request_id=request_id,
        verification_id=payload.verification_id,
        assessment_id=payload.assessment_id,
        channel=payload.channel or request.get("channel"),
        operator=payload.operator,
    )
    latest = workflow_service.get_request(request_id)
    return {
        "ok": entry is not None,
        "message": message,
        "entry": entry,
        "request": latest,
        "basis": (entry or {}).get("发布依据") if entry else None,
    }


# ─────────────────────────── 评估侧：引用范围、限制、更正 ───────────────────────────

@router.get("/threat_assessment/{assessment_id}/publicity-usage")
def publicity_usage(assessment_id: int) -> dict[str, Any]:
    usage = workflow_service.publicity_usage(assessment_id)
    if usage is None:
        raise HTTPException(status_code=404, detail=f"评估报告 {assessment_id} 不存在")
    return {"ok": True, **usage}


@router.post("/threat_assessment/{assessment_id}/usage-restriction")
def register_usage_restriction(assessment_id: int, payload: UsageRestrictionPayload) -> dict[str, Any]:
    """评估负责人在候选详情页登记签发报告「仅内部材料使用」。

    限制提交后，相同主题的对外资料不能再用该报告；内部流程稿件仍可核对；
    此前已确认的用途与核对记录仍然查得到。
    """
    entry, message = _threat_service().register_usage_restriction(
        assessment_id,
        scope=payload.scope,
        reason=payload.reason or "",
        operator=payload.operator or "",
        role=payload.role or "",
    )
    if entry is None:
        return {"ok": False, "message": message}
    usage = workflow_service.publicity_usage(assessment_id)
    return {"ok": True, "message": message, "entry": entry, "citation_scope": (usage or {}).get("citation_scope")}


@router.post("/threat_assessment/{assessment_id}/corrections")
def register_correction(assessment_id: int, payload: CorrectionPayload) -> dict[str, Any]:
    """评估端迟到更正：登记更正并暂停报告；历史已发资料结果不受影响。"""
    entry, message = _threat_service().register_correction(
        assessment_id,
        reason=payload.reason or "",
        operator=payload.operator or "",
        role=payload.role or "",
        suspend=payload.suspend,
    )
    if entry is None:
        return {"ok": False, "message": message}
    return {"ok": True, "message": message, "entry": entry}


# ─────────────────────────── /api/publicity 同义别名 ───────────────────────────

@router.get("/publicity/bases")
def publicity_bases_alias(only_supporting: bool = Query(default=False)) -> dict[str, Any]:
    return workflow_service.publicity_bases(only_supporting=only_supporting)


@router.post("/publicity/requests")
def create_publicity_request_alias(payload: PublicationRequestPayload) -> dict[str, Any]:
    material_id = payload.material_id
    if material_id is None:
        return {"ok": False, "message": "缺少 material_id"}
    if _material_or_none(int(material_id)) is None:
        raise HTTPException(status_code=404, detail=f"宣教资料 {material_id} 不存在")
    request, error = workflow_service.create_request(int(material_id), payload.model_dump())
    if error:
        return {"ok": False, "message": error}
    return {"ok": True, "message": f"发布请求#{request['id']}已建立", "request": request}


@router.get("/publicity/requests/{request_id}")
def get_publicity_request_alias(request_id: int) -> dict[str, Any]:
    return get_publication_request(request_id)


@router.post("/publicity/requests/{request_id}/checks")
def register_publicity_check_alias(request_id: int, payload: VerificationPayload) -> dict[str, Any]:
    return register_request_check(request_id, payload)


@router.post("/publicity/requests/{request_id}/submit")
def submit_publicity_request_alias(request_id: int, payload: ActionPayload | None = None) -> dict[str, Any]:
    return submit_publication_request(request_id, payload)


@router.get("/publicity/threat/{assessment_id}/usage")
def publicity_threat_usage_alias(assessment_id: int) -> dict[str, Any]:
    return publicity_usage(assessment_id)


@router.post("/publicity/threat/{assessment_id}/restrict")
def restrict_threat_alias(assessment_id: int, payload: UsageRestrictionPayload) -> dict[str, Any]:
    return register_usage_restriction(assessment_id, payload)


@router.post("/publicity/threat/{assessment_id}/correction")
def correct_threat_alias(assessment_id: int, payload: CorrectionPayload) -> dict[str, Any]:
    return register_correction(assessment_id, payload)


def _check_receipt(check: dict[str, Any]) -> str:
    aid = check.get("assessment_id")
    if check.get("eligible"):
        return (
            f"核对已受理：评估报告#{aid}与稿件主题「{check.get('theme')}」别名一致、"
            f"当前状态「{check.get('candidate_status_at_check')}」已签发且准许作"
            f"{check.get('channel_label') or check.get('channel')}依据，"
            f"核对记录#{check.get('id')}已登记到发布请求#{check.get('request_id')}"
        )
    reasons = "；".join((check.get("evaluation") or {}).get("reasons", [])) or "不满足发布规则"
    return f"核对已受理：评估报告#{aid}暂不能作为本稿件依据（{reasons}），结果已留档到发布请求#{check.get('request_id')}"
