"""宣教发布资格核验（纯领域逻辑，不修改任何状态）。

重构说明：
- 主题别名表 ``THEME_ALIASES`` 与「已签发评估」核验从
  ``PublicEducationService._run_action`` 的状态修改流程中抽取到本模块，
  状态动作只负责调用这里的判定结果并落状态。
- 别名匹配规则与重构前完全一致：宣教主题经别名表得到唯一关键词，
  以子串方式命中威胁评估的「威胁类别」；未登记别名的主题用主题原文作关键词。
- 新增的发布请求/候选核对流程复用同一套判定，保证新发布实际使用的评估
  真正满足既有主题规则、签发规则与用途限制。
"""
from __future__ import annotations

from typing import Any

# 宣教主题 → 威胁类别关键词（别名）。
# 每个主题的第一个关键词就是重构前硬编码映射里使用的那个关键词，
#  legacy 发布路径只使用主关键词，行为与重构前逐字一致；
#  后续关键词保留给候选入口展示更宽的别名命中（当前与主关键词相同）。
THEME_ALIASES: dict[str, tuple[str, ...]] = {
    "迁徙生态": ("迁徙",),
    "濒危物种": ("物种",),
    "濒危物种保护": ("物种",),
    "湿地保护": ("湿地",),
    "人兽冲突": ("冲突",),
    "人兽冲突缓解": ("冲突",),
    "非法贸易抵制": ("盗猎",),
}

# 评估报告的签发状态：只有该状态才算「已签发评估」。
SIGNED_STATUS = "已签发"
# 更正/暂停后评估可能进入的状态。
CORRECTED_STATUSES = ("需更新", "已暂停", "已更正")

# 用途范围：对外稿 / 内部材料。
CHANNEL_EXTERNAL = "external"
CHANNEL_INTERNAL = "internal"
CHANNEL_LABELS = {
    CHANNEL_EXTERNAL: "对外发布",
    CHANNEL_INTERNAL: "内部材料",
}
SCOPE_PUBLIC = "external"          # 可作对外宣教依据（默认）
SCOPE_INTERNAL_ONLY = "internal_only"  # 签发报告登记为仅内部材料使用

# 候选核验结果码。
RESULT_CONFIRMED = "confirmed"   # 候选满足全部规则，可作该稿件依据
RESULT_REJECTED = "rejected"    # 候选不满足规则，核对结果留档但不可用


def normalize_channel(channel: str | None) -> str:
    """把接口/请求里的渠道写法归一化为 external/internal。"""
    text = str(channel or "").strip().lower()
    if text in (CHANNEL_INTERNAL, "内部", "内部材料", "internal", "inner"):
        return CHANNEL_INTERNAL
    return CHANNEL_EXTERNAL


def theme_keyword(theme: str) -> str:
    """重构前的主题→关键词映射（精确保持原语义）。"""
    theme = str(theme or "")
    aliases = THEME_ALIASES.get(theme)
    if aliases:
        return aliases[0]
    return theme


def theme_alias_keywords(theme: str) -> list[str]:
    """主题的全部别名关键词（主关键词在前）。"""
    theme = str(theme or "")
    return list(THEME_ALIASES.get(theme, (theme,)))


def assessment_matches_theme(assessment: dict[str, Any], theme: str) -> bool:
    """既有主题规则：主别名关键词以子串命中「威胁类别」。"""
    keyword = theme_keyword(theme)
    return keyword != "" and keyword in str(assessment.get("威胁类别", ""))


def match_detail(assessment: dict[str, Any], theme: str) -> dict[str, Any]:
    """返回主题命中的可识别细节，用于回执与核对快照。"""
    keyword = theme_keyword(theme)
    threat_category = str(assessment.get("威胁类别", "") or "")
    matched = bool(keyword) and keyword in threat_category
    return {
        "rule": "theme_alias",
        "theme": str(theme or ""),
        "match_field": "威胁类别",
        "alias_keyword": keyword,
        "matched_value": threat_category if matched else "",
        "matched": matched,
        "reason": (
            f"宣教主题「{theme}」的别名关键词「{keyword}」命中威胁类别「{threat_category}」"
            if matched
            else f"宣教主题「{theme}」的别名关键词「{keyword}」未命中威胁类别「{threat_category or '空'}」"
        ),
    }


def report_usage_scope(assessment: dict[str, Any]) -> str:
    """读取评估报告当前登记的资料引用用途范围。

    支持三种落库写法：顶层 ``使用范围`` 中文值、``usage_scope`` 码值、
    以及最近一条 ``usage_restrictions`` 登记事件。
    """
    direct = str(assessment.get("usage_scope", "") or "").strip().lower()
    if direct in (SCOPE_INTERNAL_ONLY, "internal-only", "internal"):
        return SCOPE_INTERNAL_ONLY
    if direct in (SCOPE_PUBLIC, "public", "external", "external_only"):
        return SCOPE_PUBLIC
    chinese = str(assessment.get("使用范围", "") or "").strip()
    if chinese in ("仅内部材料", "仅限内部材料", "内部使用", "仅内部使用"):
        return SCOPE_INTERNAL_ONLY
    if chinese in ("对外可用", "可对外", "对外发布"):
        return SCOPE_PUBLIC
    if assessment.get("external_allowed") is False or assessment.get("对外可用") is False:
        return SCOPE_INTERNAL_ONLY
    events = assessment.get("usage_restrictions")
    if isinstance(events, list) and events:
        latest = events[-1] if isinstance(events[-1], dict) else {}
        scope = str(latest.get("scope", "") or "").strip().lower()
        if scope in (SCOPE_INTERNAL_ONLY, "internal"):
            return SCOPE_INTERNAL_ONLY
        if scope in (SCOPE_PUBLIC, "external", "public"):
            return SCOPE_PUBLIC
    return SCOPE_PUBLIC


def is_signed(assessment: dict[str, Any]) -> bool:
    """签发规则的结果状态：必须为「已签发」。"""
    return assessment.get("status") == SIGNED_STATUS


def is_corrected_or_suspended(assessment: dict[str, Any]) -> bool:
    """迟到更正/暂停标记：状态离开已签发，或带显式暂停标记。"""
    if bool(assessment.get("suspended")) or assessment.get("暂停") is True:
        return True
    return assessment.get("status") in CORRECTED_STATUSES


def evaluate_candidate(
    assessment: dict[str, Any],
    theme: str,
    channel: str = CHANNEL_EXTERNAL,
) -> dict[str, Any]:
    """对单个评估候选做完整资格核验（只读）。

    返回 ``eligible`` 与逐条阻断原因，供候选入口、核对登记和发布闸门共用。
    """
    channel = normalize_channel(channel)
    match = match_detail(assessment, theme)
    blockers: list[dict[str, str]] = []

    if not match["matched"]:
        blockers.append({"code": "theme_mismatch", "message": match["reason"]})

    if not is_signed(assessment):
        blockers.append({
            "code": "not_signed",
            "message": f"评估报告#{assessment.get('id')}当前状态为「{assessment.get('status', '未知')}」，不是「{SIGNED_STATUS}」，不满足签发规则",
        })

    if is_corrected_or_suspended(assessment) and is_signed(assessment) is False:
        # 状态已是非签发态，上面已记 not_signed；这里补充更正/暂停语义。
        corrections = assessment.get("corrections")
        reason = ""
        if isinstance(corrections, list) and corrections and isinstance(corrections[-1], dict):
            reason = str(corrections[-1].get("reason", "") or "")
        blockers.append({
            "code": "corrected_suspended",
            "message": (
                f"评估报告#{assessment.get('id')}已收到迟到更正并暂停"
                + (f"：{reason}" if reason else "")
                + "，不能再作为发布依据"
            ),
        })

    scope = report_usage_scope(assessment)
    if channel == CHANNEL_EXTERNAL and scope == SCOPE_INTERNAL_ONLY:
        blockers.append({
            "code": "internal_only_restriction",
            "message": f"评估报告#{assessment.get('id')}已登记为仅内部材料使用，不能作为相同主题对外资料的发布依据",
        })

    eligible = not blockers
    return {
        "assessment_id": assessment.get("id"),
        "eligible": eligible,
        "result": RESULT_CONFIRMED if eligible else RESULT_REJECTED,
        "channel": channel,
        "channel_label": CHANNEL_LABELS[channel],
        "theme": str(theme or ""),
        "match": match,
        "signed": is_signed(assessment),
        "usage_scope": scope,
        "usage_scope_label": "仅内部材料" if scope == SCOPE_INTERNAL_ONLY else "可对外使用",
        "blockers": blockers,
        "reasons": [b["message"] for b in blockers],
    }


def build_candidate(
    assessment: dict[str, Any],
    theme: str,
    channel: str = CHANNEL_EXTERNAL,
) -> dict[str, Any]:
    """候选入口里的单个候选视图：活体验证结果 + 候选当时记录快照。"""
    evaluation = evaluate_candidate(assessment, theme, channel)
    return {
        "assessment_id": assessment.get("id"),
        "module": "threat_assessment",
        "entity": "评估报告",
        "label": f"评估报告#{assessment.get('id')}",
        "评估对象": assessment.get("评估对象", ""),
        "威胁类别": assessment.get("威胁类别", ""),
        "威胁程度": assessment.get("威胁程度", ""),
        "影响范围": assessment.get("影响范围", ""),
        "评估人": assessment.get("评估人", ""),
        "评估日期": assessment.get("评估日期", ""),
        "status": assessment.get("status", ""),
        "pending": assessment.get("pending"),
        "abnormal": assessment.get("abnormal"),
        "usage_scope": evaluation["usage_scope"],
        "usage_scope_label": evaluation["usage_scope_label"],
        "restriction": _restriction_summary(assessment),
        "match": evaluation["match"],
        "signed": evaluation["signed"],
        "eligible": evaluation["eligible"],
        "result": evaluation["result"],
        "blockers": evaluation["blockers"],
        "reasons": evaluation["reasons"],
        # 候选当前完整快照，便于前端展示与核对留档。
        "snapshot": dict(assessment),
    }


def _restriction_summary(assessment: dict[str, Any]) -> dict[str, Any] | None:
    events = assessment.get("usage_restrictions")
    if isinstance(events, list) and events:
        latest = events[-1]
        if isinstance(latest, dict):
            return dict(latest)
    scope = report_usage_scope(assessment)
    if scope == SCOPE_INTERNAL_ONLY:
        return {"scope": SCOPE_INTERNAL_ONLY, "scope_label": "仅内部材料"}
    return None


def list_candidates(
    assessments: list[dict[str, Any]],
    theme: str,
    channel: str = CHANNEL_EXTERNAL,
) -> dict[str, Any]:
    """构建某宣教主题在指定渠道下的完整候选入口视图。"""
    candidates = [build_candidate(a, theme, channel) for a in assessments]
    # 主题命中的候选排前面，其次按 id。
    candidates.sort(key=lambda c: (not c["match"]["matched"], c["assessment_id"]))
    usable_ids = [c["assessment_id"] for c in candidates if c["eligible"]]
    matched_ids = [c["assessment_id"] for c in candidates if c["match"]["matched"]]
    return {
        "theme": str(theme or ""),
        "alias_keywords": theme_alias_keywords(theme),
        "channel": normalize_channel(channel),
        "channel_label": CHANNEL_LABELS[normalize_channel(channel)],
        "candidates": candidates,
        "usable_assessment_ids": usable_ids,
        "matched_assessment_ids": matched_ids,
        "total": len(candidates),
        "usable_total": len(usable_ids),
    }


def find_usable_assessments(
    assessments: list[dict[str, Any]],
    theme: str,
    channel: str = CHANNEL_EXTERNAL,
) -> list[dict[str, Any]]:
    """重构前发布动作里的核验等价物：主题别名命中 + 已签发 + 渠道用途允许。

    无用途限制登记时，结果与旧实现（关键词子串 + status==已签发）完全一致。
    """
    return [
        a for a in assessments
        if assessment_matches_theme(a, theme)
        and is_signed(a)
        and evaluate_candidate(a, theme, channel)["eligible"]
    ]


def snapshot_assessment(assessment: dict[str, Any]) -> dict[str, Any]:
    """核对登记时冻结的候选快照：之后更正/暂停不改写这条历史核对所见。"""
    return {k: v for k, v in dict(assessment).items()}


def gate_request(
    request: dict[str, Any],
    assessments_by_id: dict[int, dict[str, Any]],
    *,
    channel: str | None = None,
    designated_check_id: int | None = None,
    designated_assessment_id: int | None = None,
) -> dict[str, Any]:
    """发布闸门：判定一个发布请求当前能否接用已核对的候选。

    返回三种决定：
    - ``adopt``：请求内有已受理且当前仍满足规则的核对，使用其候选发布；
    - ``hold_reconfirm``：请求处理过候选（有 confirmed 核对），但主候选已变化/失效，
      必须从原资料候选入口重新确认；
    - ``no_checked_basis``：请求还没有 confirmed 核对，调用方可回退到即时资格扫描。
    """
    theme = str(request.get("theme", ""))
    req_channel = normalize_channel(channel or request.get("channel"))
    checks = list(request.get("checks", []) or [])

    def live_evaluation(check: dict[str, Any]) -> dict[str, Any] | None:
        aid = check.get("assessment_id")
        assessment = assessments_by_id.get(int(aid)) if aid is not None else None
        if assessment is None:
            return None
        return evaluate_candidate(assessment, theme or check.get("theme", ""), req_channel)

    # 显式指定某条核对/某个评估（必须属于本请求，跨请求挪用由调用方先拦截）。
    if designated_check_id is not None or designated_assessment_id is not None:
        for check in checks:
            if designated_check_id is not None and check.get("id") != designated_check_id:
                continue
            if designated_assessment_id is not None and check.get("assessment_id") != designated_assessment_id:
                continue
            evaluation = live_evaluation(check)
            if evaluation is None:
                return {"decision": "hold_reconfirm", "reason": "candidate_missing",
                        "message": "核对记录对应的评估报告已不存在，无法作为发布依据，请重新核对候选",
                        "check": check}
            if evaluation["eligible"]:
                return {"decision": "adopt", "reason": "designated", "check": check,
                        "assessment": assessments_by_id[int(check["assessment_id"])],
                        "evaluation": evaluation}
            return {"decision": "hold_reconfirm", "reason": "designated_stale",
                    "message": _reconfirm_message(request, check, evaluation),
                    "check": check, "evaluation": evaluation}
        return {"decision": "cross_request", "reason": "designation_not_in_request",
                "message": "指定的核对记录不属于当前发布请求，不能充当本请求已取得的依据"}

    confirmed_checks = [c for c in checks if c.get("result") == RESULT_CONFIRMED]
    if not confirmed_checks:
        return {"decision": "no_checked_basis", "channel": req_channel}

    # 按核对受理顺序倒序：优先接用最近一次登记且当前仍满足规则的候选
    # （主候选被更正后，后核的 P13 自然成为实际依据）。
    ordered = sorted(confirmed_checks, key=lambda c: int(c.get("id", 0) or 0), reverse=True)

    last_evaluation: dict[str, Any] | None = None
    last_check: dict[str, Any] | None = None
    for check in ordered:
        evaluation = live_evaluation(check)
        last_check, last_evaluation = check, evaluation
        if evaluation is not None and evaluation["eligible"]:
            return {"decision": "adopt", "reason": "checked_basis", "check": check,
                    "assessment": assessments_by_id[int(check["assessment_id"])],
                    "evaluation": evaluation}

    return {
        "decision": "hold_reconfirm",
        "reason": "primary_candidate_changed",
        "message": _reconfirm_message(request, last_check, last_evaluation),
        "last_check": last_check,
        "last_evaluation": last_evaluation,
        "channel": req_channel,
    }


def _reconfirm_message(
    request: dict[str, Any],
    check: dict[str, Any] | None,
    evaluation: dict[str, Any] | None,
) -> str:
    """发布暂缓回执：明确指出原请求处理过的候选及需要重新确认。"""
    request_id = request.get("id")
    if check is not None:
        aid = check.get("assessment_id")
        seen_status = check.get("candidate_status_at_check") or (
            check.get("candidate_snapshot", {}) or {}
        ).get("status", "未知")
        blockers = ""
        if evaluation and evaluation.get("reasons"):
            blockers = "；".join(evaluation["reasons"])
        else:
            blockers = "该候选当前已不满足主题或签发规则"
        return (
            f"发布暂缓：发布请求#{request_id}曾核对的主候选 威胁评估#{aid} "
            f"（核对时状态「{seen_status}」）发生候选变化——{blockers}。"
            f"请从原资料的评估候选入口对同一份原稿重新确认候选后再继续发布"
        )
    return (
        f"发布暂缓：发布请求#{request_id}已受理的核对候选当前均不满足发布规则，"
        f"请从原资料的评估候选入口重新确认候选后再继续发布"
    )
