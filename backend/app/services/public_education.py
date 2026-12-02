"""公众宣教领域服务：L3链终点(巡护→威胁评估→公众宣教)。宣教内容需依托威胁评估数据。

发布资格判断已重构：主题别名表与「已签发评估」核验抽取到
``app.services.publicity_basis``（纯逻辑、不改状态），发布请求/候选核对台账在
``app.services.publicity``。本服务的 ``发布资料`` 动作只负责：
1. 保留原回执顺序（先查发布日期，再查资格）与原文回执；
2. 调用抽取后的核验/发布闸门判定实际依据；
3. 按原规则修改资料状态并把具体依据记录到资料与发布请求。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services import publicity_basis as pub_basis
from app.services.publicity import (
    REQUEST_COLLECTION,
    REQUEST_STATUS_PUBLISHED,
    REQUEST_STATUS_RECONFIRM,
)
from app.store import store


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class PublicEducationService(BaseModuleService):
    MODULE = "public_education"
    ENTITY = "宣教资料"
    LIST_FIELDS = ["资料名称", "宣教主题", "目标受众", "资料形式", "发布日期", "制作人", "使用次数", "备注说明"]
    REQUIRED_FIELDS = ["资料名称", "宣教主题", "目标受众"]
    STATUS_ORDER = ["制作中", "已发布", "已下架", "待更新"]
    ACTION_RULES = {"发布资料": "已发布", "下架资料": "已下架", "更新内容": "待更新"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str, **context: Any):
        """动作入口：把请求级上下文（request_id 等）传入领域判定。"""
        with store.edit(self.MODULE):
            return self._run_action(entry_id, action, context=context)

    def _run_action(
        self,
        entry_id: int,
        action: str,
        context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        context = context or {}
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        theme = str(entry.get("宣教主题", ""))
        audience = str(entry.get("目标受众", ""))

        if action == "发布资料":
            # 回执顺序与原文保持不变：没有发布日期时仍给原来的填写提示。
            if not entry.get("发布日期"):
                return None, "请先填写发布日期"

            basis, hold_message = self._resolve_publish_basis(entry, theme, context)
            if hold_message is not None:
                # 发布暂缓/缺少依据：不修改资料状态；请求台账的待重新确认状态已落库。
                return None, hold_message
            if basis is None:
                # 抽取前的原始资格回执（无任何可用已签发评估）。
                return None, f"宣教主题「{theme}」暂无已签发的威胁评估报告支撑，请等待评估完成"

            # 记录这次发布真正使用的具体依据（结构化字段随资料持久化）。
            entry["发布依据"] = basis["assessment_label"]
            entry["发布依据评估ID"] = basis["assessment_id"]
            if basis.get("request_id") is not None:
                entry["发布依据请求ID"] = basis["request_id"]
            if basis.get("check_id") is not None:
                entry["发布依据核对ID"] = basis["check_id"]
            entry["发布依据来源"] = basis.get("source", "theme_alias_scan")
            entry["发布依据渠道"] = basis.get("channel", pub_basis.CHANNEL_EXTERNAL)

        if action == "下架资料":
            usage = str(entry.get("使用次数", "0"))
            if usage.isdigit() and int(usage) > 10000:
                return None, f"该资料使用次数{usage}较高，下架前请确认对公众影响"

        entry["status"] = target
        entry["pending"] = target not in ("已发布", "已下架")
        entry["abnormal"] = target == "待更新"
        return entry, f"{self.ENTITY}已{action}"

    def _resolve_publish_basis(
        self,
        entry: dict[str, Any],
        theme: str,
        context: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str | None]:
        """在发布事务内判定本次发布的实际依据。

        返回 ``(basis, hold_message)``：
        - basis 非空：可以发布，basis 描述真正满足主题/签发/用途规则的评估；
        - hold_message 非空：发布暂缓回执（含需重新确认、跨请求挪用等）；
        - 两者皆空：回退到重构前的即时核验，由调用方给原始无依据回执。
        """
        material_id = int(entry["id"])
        requests = list(store.rows(REQUEST_COLLECTION))
        request = self._select_request(requests, material_id, context.get("request_id"))

        if request is None:
            # 没有发布请求：完整保留重构前的直接发布资格判断。
            usable = pub_basis.find_usable_assessments(
                list(store.rows("threat_assessment")), theme, pub_basis.CHANNEL_EXTERNAL
            )
            if not usable:
                return None, None
            chosen = usable[0]
            return self._basis_payload(chosen, request=None, check=None,
                                       source="theme_alias_scan", channel=pub_basis.CHANNEL_EXTERNAL), None

        if request.get("material_id") is not None and int(request["material_id"]) != material_id:
            return None, f"发布请求#{request.get('id')}不属于宣教资料#{material_id}，不能作为本次发布依据"

        assessments = list(store.rows("threat_assessment"))
        by_id = {int(a["id"]): a for a in assessments if a.get("id") is not None}
        gate = pub_basis.gate_request(
            request,
            by_id,
            channel=context.get("channel"),
            designated_check_id=_as_int(context.get("verification_id")),
            designated_assessment_id=_as_int(context.get("assessment_id")),
        )
        decision = gate.get("decision")

        if decision == "adopt":
            check = gate.get("check") or {}
            assessment = gate["assessment"]
            evaluation = gate.get("evaluation") or {}
            basis = self._basis_payload(
                assessment,
                request=request,
                check=check,
                source="registered_check",
                channel=evaluation.get("channel") or request.get("channel") or pub_basis.CHANNEL_EXTERNAL,
            )
            self._mark_request_published(request, requests, basis, check)
            return basis, None

        if decision == "cross_request":
            return None, gate.get("message", "指定的核对记录不属于当前发布请求，不能充当本请求已取得的依据")

        if decision == "hold_reconfirm":
            request["status"] = REQUEST_STATUS_RECONFIRM
            request["hold_message"] = gate.get("message", "候选已变化，请重新确认")
            request["updated_at"] = _now()
            store.write_collection(REQUEST_COLLECTION, requests)
            return None, gate.get("message", "发布暂缓：请从原资料候选入口重新确认候选")

        # decision == no_checked_basis：请求已开但还没有受理的核对，
        # 回退到与重构前等价的即时主题+签发核验（仍受用途限制约束）。
        channel = pub_basis.normalize_channel(context.get("channel") or request.get("channel"))
        usable = pub_basis.find_usable_assessments(assessments, theme, channel)
        if not usable:
            return None, None
        chosen = usable[0]
        basis = self._basis_payload(
            chosen, request=request, check=None,
            source="eligibility_scan", channel=channel,
        )
        self._mark_request_published(request, requests, basis, None)
        return basis, None

    @staticmethod
    def _select_request(
        requests: list[dict[str, Any]],
        material_id: int,
        request_id: Any,
    ) -> dict[str, Any] | None:
        own = [r for r in requests if int(r.get("material_id", -1)) == material_id]
        if request_id is not None:
            rid = _as_int(request_id)
            match = next((r for r in requests if int(r.get("id", 0)) == rid), None)
            return match
        if own:
            return own[-1]  # 从原资料提交时默认接用该资料最近一次发布请求
        return None

    @staticmethod
    def _basis_payload(
        assessment: dict[str, Any],
        *,
        request: dict[str, Any] | None,
        check: dict[str, Any] | None,
        source: str,
        channel: str,
    ) -> dict[str, Any]:
        aid = int(assessment["id"])
        return {
            "assessment_id": aid,
            "assessment_label": f"威胁评估#{aid}",
            "assessment_status": assessment.get("status", ""),
            "theme": str(assessment.get("威胁类别", "") or ""),
            "request_id": int(request["id"]) if request is not None else None,
            "check_id": int(check["id"]) if check and check.get("id") is not None else None,
            "check_created_at": check.get("created_at") if check else None,
            "source": source,
            "channel": channel,
            "recorded_at": _now(),
        }

    @staticmethod
    def _mark_request_published(
        request: dict[str, Any],
        all_requests: list[dict[str, Any]],
        basis: dict[str, Any],
        check: dict[str, Any] | None,
    ) -> None:
        stamped = dict(basis)
        stamped["published_at"] = _now()
        request["status"] = REQUEST_STATUS_PUBLISHED
        request["hold_message"] = ""
        request["publish_basis"] = stamped
        request["current_basis_id"] = basis["assessment_id"]
        request["updated_at"] = _now()
        if check is not None:
            check["used_for_publish"] = True
            check["published_at"] = stamped["published_at"]
        # all_requests 是本次事务读到的整集合，request 是其中同一引用；整集合回写。
        store.write_collection(REQUEST_COLLECTION, all_requests)

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [f for f in self.REQUIRED_FIELDS if not str(values.get(f, "")).strip()]
        if missing:
            return None, missing
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
