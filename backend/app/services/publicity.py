"""宣教发布核对工作流：发布请求、候选核对登记、历史快照与威胁评估依据工作台。

本服务只编排台账（``publication_requests`` 集合，核对记录内嵌在请求文档中，
保证「一次核对」与「一个发布请求」强绑定）；资格判定全部委托给
``app.services.publicity_basis`` 纯领域模块，便于从状态修改中独立抽取与复用。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services import publicity_basis as basis
from app.store import store

REQUEST_COLLECTION = "publication_requests"

REQUEST_STATUS_OPEN = "核对中"
REQUEST_STATUS_BASIS_READY = "依据已核"
REQUEST_STATUS_RECONFIRM = "待重新确认"
REQUEST_STATUS_PUBLISHED = "已发布"


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(r.get("id", 0)) for r in rows), default=0) + 1


def _next_check_id(requests: list[dict[str, Any]]) -> int:
    max_id = 0
    for req in requests:
        for check in req.get("checks", []) or []:
            max_id = max(max_id, int(check.get("id", 0) or 0))
    return max_id + 1


def _material_or_none(material_id: int) -> dict[str, Any] | None:
    return store.find("public_education", int(material_id))


def list_requests(material_id: int | None = None) -> list[dict[str, Any]]:
    rows = list(store.rows(REQUEST_COLLECTION))
    if material_id is not None:
        rows = [r for r in rows if int(r.get("material_id", -1)) == int(material_id)]
    rows.sort(key=lambda r: int(r.get("id", 0)))
    return rows


def get_request(request_id: int) -> dict[str, Any] | None:
    return next((r for r in store.rows(REQUEST_COLLECTION) if int(r.get("id", 0)) == int(request_id)), None)


def candidates_for_material(
    material_id: int,
    channel: str | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """返回 (资料记录, 候选入口视图)；资料不存在时返回 (None, None)。"""
    material = _material_or_none(material_id)
    if material is None:
        return None, None
    theme = str(material.get("宣教主题", "") or "")
    chan = basis.normalize_channel(channel or material.get("发布渠道"))
    view = basis.list_candidates(list(store.rows("threat_assessment")), theme, chan)
    return material, view


class PublicityWorkflowService:
    """发布请求与候选核对的用例服务（路由层只做参数分派）。"""

    def list_requests(self, material_id: int | None = None) -> list[dict[str, Any]]:
        return list_requests(material_id)

    def get_request(self, request_id: int) -> dict[str, Any] | None:
        return get_request(request_id)

    def create_request(
        self,
        material_id: int,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str | None]:
        values = values or {}
        material = _material_or_none(material_id)
        if material is None:
            return None, f"宣教资料 {material_id} 不存在"
        channel = basis.normalize_channel(values.get("channel") or material.get("发布渠道"))
        with store.edit(REQUEST_COLLECTION):
            rows = store.rows(REQUEST_COLLECTION)
            request = {
                "id": _next_id(rows),
                "material_id": int(material_id),
                "material_name": str(material.get("资料名称", "") or ""),
                "theme": str(material.get("宣教主题", "") or ""),
                "audience": str(material.get("目标受众", "") or ""),
                "channel": channel,
                "channel_label": basis.CHANNEL_LABELS[channel],
                "status": REQUEST_STATUS_OPEN,
                "operator": str(values.get("operator", "") or "").strip(),
                "role": str(values.get("role", "") or "").strip(),
                "note": str(values.get("note", "") or "").strip(),
                "primary_assessment_id": None,
                "current_basis_id": None,
                "checks": [],
                "publish_basis": None,
                "hold_message": "",
                "created_at": now_text(),
                "updated_at": now_text(),
            }
            rows.append(request)
        return request, None

    def _resolve_request_for_material(
        self,
        material_id: int,
        request_id: int | None,
        *,
        auto_create: bool = False,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str | None]:
        if request_id is not None:
            request = self.get_request(int(request_id))
            if request is None:
                return None, f"发布请求 {request_id} 不存在"
            if int(request.get("material_id", -1)) != int(material_id):
                return None, f"发布请求 {request_id} 不属于宣教资料 {material_id}"
            return request, None
        requests = list_requests(material_id)
        if requests:
            return requests[-1], None
        if auto_create:
            request, error = self.create_request(material_id, values or {})
            if error:
                return None, error
            return request, None
        return None, None

    def register_check(
        self,
        request_id: int | None,
        material_id: int | None,
        payload: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None]:
        """登记一次候选核对（受理即持久化候选快照与当时结果）。

        可按 ``request_id`` 登记到指定发布请求，或按 ``material_id`` 登记到
        该资料最近的请求（没有则自动开一个请求）。
        返回 (request, check, error)。
        """
        assessment_id = payload.get("assessment_id")
        if assessment_id is None:
            return None, None, "缺少候选评估编号 assessment_id"
        try:
            assessment_id = int(assessment_id)
        except (TypeError, ValueError):
            return None, None, f"候选评估编号无效：{assessment_id}"

        assessment = store.find("threat_assessment", assessment_id)
        if assessment is None:
            return None, None, f"威胁评估报告 {assessment_id} 不存在"

        with store.edit(REQUEST_COLLECTION):
            rows = store.rows(REQUEST_COLLECTION)

            if request_id is not None:
                request = next((r for r in rows if int(r.get("id", 0)) == int(request_id)), None)
                if request is None:
                    return None, None, f"发布请求 {request_id} 不存在"
            elif material_id is not None:
                material_id = int(material_id)
                own = [r for r in rows if int(r.get("material_id", -1)) == material_id]
                if own:
                    request = own[-1]
                else:
                    material = store.find("public_education", material_id)
                    if material is None:
                        return None, None, f"宣教资料 {material_id} 不存在"
                    channel = basis.normalize_channel(payload.get("channel") or material.get("发布渠道"))
                    request = {
                        "id": _next_id(rows),
                        "material_id": material_id,
                        "material_name": str(material.get("资料名称", "") or ""),
                        "theme": str(material.get("宣教主题", "") or ""),
                        "audience": str(material.get("目标受众", "") or ""),
                        "channel": channel,
                        "channel_label": basis.CHANNEL_LABELS[channel],
                        "status": REQUEST_STATUS_OPEN,
                        "operator": "",
                        "role": "",
                        "note": "",
                        "primary_assessment_id": None,
                        "current_basis_id": None,
                        "checks": [],
                        "publish_basis": None,
                        "hold_message": "",
                        "created_at": now_text(),
                        "updated_at": now_text(),
                    }
                    rows.append(request)
            else:
                return None, None, "必须指定 request_id 或 material_id"

            theme = str(request.get("theme", "") or "")
            channel = basis.normalize_channel(payload.get("channel") or request.get("channel"))
            evaluation = basis.evaluate_candidate(assessment, theme, channel)

            checkers = payload.get("checkers")
            if isinstance(checkers, str):
                checkers = [c.strip() for c in checkers.replace("，", ",").split(",") if c.strip()]
            if not isinstance(checkers, list):
                checkers = []
            operator = str(payload.get("operator", "") or "").strip()
            role = str(payload.get("role", "") or "").strip()
            if operator and operator not in checkers:
                checkers.insert(0, operator)

            check_seq = sum(len(r.get("checks", []) or []) for r in rows) + 1
            check = {
                "id": _next_check_id(rows),
                "seq": check_seq,
                "request_id": int(request["id"]),
                "material_id": int(request["material_id"]),
                "assessment_id": assessment_id,
                "assessment_label": f"评估报告#{assessment_id}",
                "theme": theme,
                "channel": channel,
                "channel_label": basis.CHANNEL_LABELS[channel],
                "result": evaluation["result"],
                "eligible": evaluation["eligible"],
                "match": evaluation["match"],
                "evaluation": evaluation,
                "candidate_status_at_check": assessment.get("status", ""),
                "candidate_usage_scope_at_check": evaluation["usage_scope"],
                "candidate_snapshot": basis.snapshot_assessment(assessment),
                "checkers": checkers,
                "checked_by": operator or (checkers[0] if checkers else ""),
                "check_roles": [role] if role else [],
                "note": str(payload.get("note", "") or "").strip(),
                "accepted": True,
                "created_at": now_text(),
            }
            request.setdefault("checks", []).append(check)
            if request.get("primary_assessment_id") is None:
                # 该请求第一次真正处理过的候选即主候选（即使后来被更正）。
                request["primary_assessment_id"] = assessment_id
            if evaluation["eligible"]:
                request["current_basis_id"] = assessment_id
                request["status"] = REQUEST_STATUS_BASIS_READY
                request["hold_message"] = ""
            else:
                # 登记一个不合格候选不改变已有的可用依据指针，但请求回到核对中。
                if request.get("status") == REQUEST_STATUS_RECONFIRM:
                    request["status"] = REQUEST_STATUS_OPEN
            request["updated_at"] = now_text()
            # 回读最新请求对象（rows 中的同一引用已被修改）。
            return request, check, None

    def reopen_material(self, material_id: int) -> dict[str, Any] | None:
        """重新打开待发资料详情：资料 + 该资料全部发布请求及其已受理核对快照。"""
        material = _material_or_none(material_id)
        if material is None:
            return None
        requests = list_requests(material_id)
        active = requests[-1] if requests else None
        _material, candidates_view = candidates_for_material(material_id)
        return {
            "material": material,
            "theme": str(material.get("宣教主题", "") or ""),
            "requests": requests,
            "active_request": active,
            "candidates": candidates_view,
        }

    # ── 威胁评估负责人工作台：仍能支撑宣教的评估与资料引用范围 ──

    def publicity_bases(self, only_supporting: bool = False) -> dict[str, Any]:
        assessments = list(store.rows("threat_assessment"))
        materials = list(store.rows("public_education"))
        requests = list(store.rows(REQUEST_COLLECTION))

        known_themes = list(basis.THEME_ALIASES.keys())
        for m in materials:
            theme = str(m.get("宣教主题", "") or "")
            if theme and theme not in known_themes:
                known_themes.append(theme)

        items = []
        for a in assessments:
            aid = int(a.get("id", 0))
            matched_themes = []
            for theme in known_themes:
                if basis.assessment_matches_theme(a, theme):
                    matched_themes.append({
                        "theme": theme,
                        "alias_keyword": basis.theme_keyword(theme),
                    })
            # 对外/对内可用主题：对每个命中主题分别跑完整规则（含用途限制）。
            usable_external_themes = []
            usable_internal_themes = []
            for mt in matched_themes:
                ext = basis.evaluate_candidate(a, mt["theme"], basis.CHANNEL_EXTERNAL)
                internal = basis.evaluate_candidate(a, mt["theme"], basis.CHANNEL_INTERNAL)
                if ext["eligible"]:
                    usable_external_themes.append(mt["theme"])
                if internal["eligible"]:
                    usable_internal_themes.append(mt["theme"])
            citation = self._citation_scope(aid, materials, requests)
            signed = basis.is_signed(a)
            still_supporting = signed and bool(matched_themes) and bool(usable_internal_themes)
            item = {
                "assessment_id": aid,
                "label": f"评估报告#{aid}",
                "评估对象": a.get("评估对象", ""),
                "威胁类别": a.get("威胁类别", ""),
                "威胁程度": a.get("威胁程度", ""),
                "评估人": a.get("评估人", ""),
                "评估日期": a.get("评估日期", ""),
                "status": a.get("status", ""),
                "signed": signed,
                "corrected_or_suspended": basis.is_corrected_or_suspended(a),
                "usage_scope": basis.report_usage_scope(a),
                "usage_scope_label": "仅内部材料" if basis.report_usage_scope(a) == basis.SCOPE_INTERNAL_ONLY else "可对外使用",
                "restriction": basis._restriction_summary(a),
                "matched_themes": matched_themes,
                "usable_external_themes": usable_external_themes,
                "usable_internal_themes": usable_internal_themes,
                "still_supporting_publicity": still_supporting,
                "usable_for_external": bool(usable_external_themes),
                "citation_scope": citation,
            }
            items.append(item)

        items.sort(key=lambda it: (not it["still_supporting_publicity"], not it["usable_for_external"], it["assessment_id"]))
        if only_supporting:
            items = [it for it in items if it["still_supporting_publicity"]]
        return {
            "items": items,
            "total": len(items),
            "supporting_total": sum(1 for it in items if it["still_supporting_publicity"]),
            "internal_only_total": sum(1 for it in items if it["usage_scope"] == basis.SCOPE_INTERNAL_ONLY),
        }

    def publicity_usage(self, assessment_id: int) -> dict[str, Any] | None:
        assessment = store.find("threat_assessment", int(assessment_id))
        if assessment is None:
            return None
        materials = list(store.rows("public_education"))
        requests = list(store.rows(REQUEST_COLLECTION))
        bases = self.publicity_bases()["items"]
        base = next((it for it in bases if it["assessment_id"] == int(assessment_id)), None)
        return {
            "assessment": assessment,
            "assessment_id": int(assessment_id),
            "workbench": base,
            "citation_scope": self._citation_scope(int(assessment_id), materials, requests),
        }

    @staticmethod
    def _citation_scope(
        aid: int,
        materials: list[dict[str, Any]],
        requests: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """汇总可识别的资料引用范围：核对记录、发布依据、资料文本引用。"""
        check_refs: list[dict[str, Any]] = []
        request_refs: list[dict[str, Any]] = []
        material_refs: list[dict[str, Any]] = []
        text_refs: list[dict[str, Any]] = []

        for req in requests:
            req_id = int(req.get("id", 0))
            for check in req.get("checks", []) or []:
                if int(check.get("assessment_id", -1)) == aid:
                    check_refs.append({
                        "check_id": check.get("id"),
                        "request_id": req_id,
                        "material_id": req.get("material_id"),
                        "material_name": req.get("material_name"),
                        "theme": check.get("theme") or req.get("theme"),
                        "channel": check.get("channel") or req.get("channel"),
                        "channel_label": check.get("channel_label") or req.get("channel_label"),
                        "result": check.get("result"),
                        "eligible": check.get("eligible"),
                        "checked_by": check.get("checked_by"),
                        "created_at": check.get("created_at"),
                        "used_for_publish": bool(check.get("used_for_publish")),
                    })
            basis_info = req.get("publish_basis") or {}
            if int(basis_info.get("assessment_id", -1)) == aid or int(req.get("current_basis_id") or -1) == aid and req.get("status") == REQUEST_STATUS_PUBLISHED:
                request_refs.append({
                    "request_id": req_id,
                    "material_id": req.get("material_id"),
                    "material_name": req.get("material_name"),
                    "status": req.get("status"),
                    "channel": req.get("channel"),
                    "channel_label": req.get("channel_label"),
                    "published_at": basis_info.get("published_at") or req.get("updated_at"),
                    "basis_source": basis_info.get("source", "checked"),
                })

        for m in materials:
            mid = int(m.get("id", 0))
            structured_aid = m.get("发布依据评估ID")
            if structured_aid is not None and int(structured_aid) == aid:
                material_refs.append({
                    "material_id": mid,
                    "material_name": m.get("资料名称", ""),
                    "theme": m.get("宣教主题", ""),
                    "status": m.get("status", ""),
                    "publish_date": m.get("发布日期", ""),
                    "basis": m.get("发布依据", f"威胁评估#{aid}"),
                })
            joined = " ".join(str(v) for v in m.values() if isinstance(v, (str, int)))
            if _text_references_assessment(joined, aid):
                if not any(r["material_id"] == mid for r in text_refs):
                    text_refs.append({
                        "material_id": mid,
                        "material_name": m.get("资料名称", ""),
                        "theme": m.get("宣教主题", ""),
                        "status": m.get("status", ""),
                        "reference": f"文本引用威胁评估#{aid}",
                    })

        # 已发布且结构化依据指向本报告的资料并入 material_refs（去重）。
        for ref in request_refs:
            if not any(r["material_id"] == ref["material_id"] for r in material_refs):
                m = next((x for x in materials if int(x.get("id", 0)) == int(ref["material_id"])), None)
                if m is not None:
                    material_refs.append({
                        "material_id": int(m.get("id", 0)),
                        "material_name": m.get("资料名称", ""),
                        "theme": m.get("宣教主题", ""),
                        "status": m.get("status", ""),
                        "publish_date": m.get("发布日期", ""),
                        "basis": (m.get("发布依据") or f"威胁评估#{aid}"),
                    })

        return {
            "assessment_id": aid,
            "checks": check_refs,
            "requests": request_refs,
            "materials": material_refs,
            "text_references": text_refs,
            "counts": {
                "checks": len(check_refs),
                "requests": len(request_refs),
                "materials": len(material_refs),
                "text_references": len(text_refs),
            },
            # 其他已确认用途在登记限制后仍可查：核对与引用记录原样保留。
            "confirmed_uses_visible": len(check_refs) + len(request_refs) + len(material_refs) > 0,
        }


def _text_references_assessment(text: str, aid: int) -> bool:
    import re

    patterns = [
        rf"(?:threat|评估报告|评估|报告)\s*#?0*{aid}(?!\d)",
        rf"\bP0*{aid}(?!\d)",
    ]
    return any(re.search(p, text, flags=re.IGNORECASE) for p in patterns)


workflow_service = PublicityWorkflowService()
