"""威胁评估领域服务：L3链中间节点(巡护→威胁评估→公众宣教)。评估结论必须基于巡护记录数据。
跨模块约束：评估对象→patrol_record(巡护路线关联)或→species_register。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services import publicity_basis as pub_basis
from app.store import store


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class ThreatAssessmentService(BaseModuleService):
    MODULE = "threat_assessment"
    ENTITY = "评估报告"
    LIST_FIELDS = ["评估对象", "威胁类别", "威胁程度", "影响范围", "缓解建议", "评估人", "评估日期", "备注说明"]
    REQUIRED_FIELDS = ["评估对象", "威胁类别", "威胁程度"]
    STATUS_ORDER = ["待评估", "评估中", "已签发", "需更新"]
    ACTION_RULES = {"开始评估": "评估中", "签发报告": "已签发", "申请更新": "需更新"}
    NEGATIVE_ACTIONS = ["申请更新"]

    ACTION_HOLD = {
        "action": "签发报告",
        "source": "patrol_record",
        "match_field": "威胁类型",
        "source_status": "待填写",
        "message": "该威胁类别的巡护日志尚未提交完成，请先获取巡护数据后再签发评估报告",
    }

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        target_obj = str(entry.get("评估对象", ""))
        threat_type = str(entry.get("威胁类别", ""))
        severity = str(entry.get("威胁程度", ""))

        if action == "开始评估":
            if not entry.get("评估日期"):
                return None, "请先填写评估日期"
            if severity == "未知":
                entry["备注说明"] = str(entry.get("备注说明", "")) + "（需巡护数据支撑以确定威胁程度）"

        if action == "签发报告":
            if not str(entry.get("缓解建议", "")).strip():
                return None, "请先填写缓解建议"
            # 检查巡护记录中是否有对应威胁类型的已审阅记录
            patrol_rows = store.rows("patrol_record")
            supporting_patrols = [p for p in patrol_rows
                                  if threat_type in str(p.get("威胁类型", ""))
                                  and p.get("status") == "已审阅"]
            if not supporting_patrols:
                return None, f"威胁类别「{threat_type}」暂无已审阅的巡护记录支撑，请先完成巡护数据审阅"
            if severity == "高" and len(supporting_patrols) < 2:
                return None, "高威胁评估需要至少2条已审阅巡护记录，当前不满足"

        entry["status"] = target
        entry["pending"] = target not in ("已签发", "需更新")
        entry["abnormal"] = target == "需更新" or severity == "高"
        return entry, f"{self.ENTITY}已{action}"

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

    # ── 宣教发布依据治理：用途限制登记与迟到更正/暂停 ──

    def register_usage_restriction(
        self,
        entry_id: int,
        scope: str,
        reason: str = "",
        operator: str = "",
        role: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        """评估负责人在候选详情页登记签发报告的资料引用用途。

        ``internal_only``：该报告只给内部材料使用，对外宣教候选核验不再通过；
        已登记的历史核对/已确认用途原样保留、仍可在依据工作台查到。
        """
        raw_scope = str(scope or "").strip().lower()
        if raw_scope in ("internal_only", "internal", "仅内部材料", "仅限内部材料", "内部使用", "仅内部使用"):
            scope = pub_basis.SCOPE_INTERNAL_ONLY
            scope_label = "仅内部材料"
        elif raw_scope in ("external", "public", "external_only", "可对外使用", "可对外", "对外发布", ""):
            scope = pub_basis.SCOPE_PUBLIC
            scope_label = "可对外使用"
        else:
            return None, f"未知的用途范围：{scope}（支持 internal_only / external）"

        with store.edit(self.MODULE):
            entry = self.get_entry(entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在"
            event = {
                "scope": scope,
                "scope_label": scope_label,
                "reason": str(reason or "").strip(),
                "operator": str(operator or "").strip(),
                "role": str(role or "").strip(),
                "registered_at": _now(),
                "kind": "usage_restriction",
            }
            events = entry.setdefault("usage_restrictions", [])
            if not isinstance(events, list):
                events = []
                entry["usage_restrictions"] = events
            events.append(event)
            entry["usage_scope"] = scope
            entry["使用范围"] = scope_label
            entry["external_allowed"] = scope != pub_basis.SCOPE_INTERNAL_ONLY
            return entry, f"评估报告#{entry_id}的资料引用用途已登记为「{scope_label}」"

    def register_correction(
        self,
        entry_id: int,
        reason: str = "",
        operator: str = "",
        role: str = "",
        suspend: bool = True,
    ) -> tuple[dict[str, Any] | None, str]:
        """评估端收到迟到更正：登记更正事件并暂停报告（离开「已签发」）。

        只改评估报告自身；历史已发宣教资料的状态与已记录依据不会被改写。
        仍挂在未完成发布请求上的旧核对，由发布闸门/候选入口按活状态判定为需重新确认。
        """
        with store.edit(self.MODULE):
            entry = self.get_entry(entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在"
            event = {
                "kind": "late_correction",
                "reason": str(reason or "").strip(),
                "operator": str(operator or "").strip(),
                "role": str(role or "").strip(),
                "corrected_at": _now(),
                "suspend": bool(suspend),
                "previous_status": entry.get("status", ""),
            }
            corrections = entry.setdefault("corrections", [])
            if not isinstance(corrections, list):
                corrections = []
                entry["corrections"] = corrections
            corrections.append(event)
            if suspend:
                entry["status"] = "需更新"
                entry["suspended"] = True
                entry["suspend_reason"] = str(reason or "").strip()
                entry["pending"] = True
                entry["abnormal"] = True
            return entry, f"评估报告#{entry_id}已登记迟到更正并暂停，不再作为新的宣教发布依据"