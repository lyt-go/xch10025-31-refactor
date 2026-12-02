"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None
    # 宣教发布核对工作流的可选上下文；其他模块忽略这些字段。
    request_id: int | None = None
    verification_id: int | None = None
    assessment_id: int | None = None
    channel: str | None = None
    operator: str | None = None


class PublicationRequestPayload(BaseModel):
    channel: str | None = None
    operator: str | None = None
    role: str | None = None
    note: str | None = None
    material_id: int | None = None


class VerificationPayload(BaseModel):
    assessment_id: int
    channel: str | None = None
    operator: str | None = None
    role: str | None = None
    checkers: list[str] | str | None = None
    note: str | None = None


class UsageRestrictionPayload(BaseModel):
    scope: str = "internal_only"
    reason: str | None = None
    operator: str | None = None
    role: str | None = None


class CorrectionPayload(BaseModel):
    reason: str | None = None
    operator: str | None = None
    role: str | None = None
    suspend: bool = True
