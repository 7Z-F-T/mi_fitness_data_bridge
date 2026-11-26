"""Request/response schemas for local account and coach settings.

These endpoints are the only place where the local Web API accepts secrets.
Secrets are written to the OS keyring and never included in responses; the
schemas below deliberately have no field that can carry a token or key back to
the browser.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import ConfigDict, Field, field_validator

from mi_fitness_mcp.web.schemas import ApiModel, _to_camel


class SettingsRequest(ApiModel):
    model_config = ConfigDict(
        alias_generator=_to_camel,
        populate_by_name=True,
        extra="forbid",
    )


_REGION_PATTERN = re.compile(r"^[a-z0-9]{1,8}$")


def _clean_secret(value: str) -> str:
    """Reject values that would break the Xiaomi cookie or log hygiene.

    The adapter builds a ``Cookie`` header from these values, so whitespace,
    control characters and ``;`` must never reach it. The error message never
    includes the submitted value.
    """
    value = value.strip()
    if not value:
        raise ValueError("不能为空。")
    if any(char.isspace() or ord(char) < 32 or char == ";" for char in value):
        raise ValueError("包含不允许的空白或控制字符。")
    return value


def _clean_api_key(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    if any(ord(char) < 32 for char in value):
        raise ValueError("包含不允许的控制字符。")
    return value


class AccountSettingsRequest(SettingsRequest):
    user_id: str | None = Field(
        default=None,
        max_length=128,
        description=(
            "小米账户 user_id；留空时沿用钥匙串中已保存的账户。"
            "只写入本机钥匙串，不会回显。"
        ),
    )
    pass_token: str = Field(
        min_length=1,
        max_length=4096,
        description="小米账户 passToken；只写入本机钥匙串，不会回显。",
        json_schema_extra={"writeOnly": True},
    )
    region: str | None = Field(
        default=None,
        max_length=16,
        description="区域（默认沿用当前配置，通常为 cn）。",
    )

    @field_validator("user_id")
    @classmethod
    def _validate_user_id(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return _clean_secret(value)

    @field_validator("pass_token")
    @classmethod
    def _validate_pass_token(cls, value: str) -> str:
        return _clean_secret(value)

    @field_validator("region")
    @classmethod
    def _validate_region(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().lower()
        if not value:
            return None
        if not _REGION_PATTERN.fullmatch(value):
            raise ValueError("区域格式不正确，应为基础区域代码（例如 cn、us、sg）。")
        return value


class AccountSettingsStatus(ApiModel):
    configured: bool
    user_id_masked: str | None = None
    region: str
    mode: Literal["mi_fitness_cloud", "not_configured"]
    keyring_warning: str | None = None
    message: str | None = None


class CoachSettingsRequest(SettingsRequest):
    enabled: bool = False
    provider: Literal["anthropic", "openai_compatible"] = "anthropic"
    model: str = Field(min_length=1, max_length=200)
    base_url: str | None = Field(default=None, max_length=500)
    language: Literal["zh-CN", "en"] = "zh-CN"
    profile_weeks: int = Field(default=8, ge=4, le=52)
    default_plan_weeks: int = Field(default=8, ge=4, le=24)
    allow_deterministic_fallback: bool = True
    api_key: str | None = Field(
        default=None,
        max_length=4096,
        description="可选；填写后写入系统钥匙串，留空表示保持已有 Key。",
        json_schema_extra={"writeOnly": True},
    )
    consent: bool = Field(
        default=False,
        description="远程端点必须显式同意后才会启用 AI。",
    )
    clear_api_key: bool = Field(
        default=False,
        description="删除当前供应商已保存的 Key。",
    )

    @field_validator("model")
    @classmethod
    def _validate_model(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("模型名称不能为空。")
        return value

    @field_validator("api_key")
    @classmethod
    def _validate_api_key(cls, value: str | None) -> str | None:
        return _clean_api_key(value)

    @field_validator("base_url")
    @classmethod
    def _strip_base_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().rstrip("/")
        return value or None


QrLoginStatusValue = Literal[
    "pending", "success", "expired", "cancelled", "error"
]


class QrLoginStartResponse(ApiModel):
    session_id: str
    status: Literal["pending"] = "pending"
    qr_image: str = Field(
        description="二维码图片 data URL；只在当前会话内存中生成，不持久化。"
    )
    expires_at: datetime
    poll_interval_seconds: int = 2
    message: str = "请使用小米运动健康 App 扫码并确认登录。"


class QrLoginStatusResponse(ApiModel):
    session_id: str
    status: QrLoginStatusValue
    expires_at: datetime | None = None
    message: str | None = None
    error_code: str | None = None


class CoachSettings(ApiModel):
    enabled: bool
    provider: Literal["anthropic", "openai_compatible"]
    model: str
    base_url: str | None = None
    language: Literal["zh-CN", "en"]
    profile_weeks: int
    default_plan_weeks: int
    allow_deterministic_fallback: bool
    key_configured: bool
    endpoint_kind: Literal["local", "remote"]
    consent_required: bool
    consent_satisfied: bool
    remote_consent_at: str | None = None
    remote_consent_host: str | None = None
    anthropic_extra_available: bool = False
    keyring_warning: str | None = None
    message: str | None = None
