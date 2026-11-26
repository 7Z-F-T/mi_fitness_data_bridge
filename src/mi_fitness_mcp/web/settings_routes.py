"""Local settings routes: Xiaomi account login and optional AI configuration.

Writes require ``X-Mi-Fitness-Confirm: settings``. Submitted secrets are kept in
the request body only, written to the OS keyring, and never included in a
response or log. The API still binds to loopback only.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from mi_fitness_mcp.web.exceptions import SettingsConfirmationError
from mi_fitness_mcp.web.settings_schemas import (
    AccountSettingsRequest,
    AccountSettingsStatus,
    CoachSettings,
    CoachSettingsRequest,
)
from mi_fitness_mcp.web.settings_service import SettingsService

router = APIRouter(prefix="/settings", tags=["settings"])


def get_settings_service(request: Request) -> SettingsService:
    return request.app.state.settings


SettingsDep = Annotated[SettingsService, Depends(get_settings_service)]


def require_settings_confirmation(request: Request) -> None:
    """Require the custom header so a cross-site form cannot submit secrets."""
    if request.headers.get("X-Mi-Fitness-Confirm") != "settings":
        raise SettingsConfirmationError()


Confirm = Annotated[None, Depends(require_settings_confirmation)]


@router.get(
    "/account",
    response_model=AccountSettingsStatus,
    summary="小米账户状态",
    description=(
        "返回是否已保存凭证、掩码后的 user_id 和当前区域。"
        "不会返回 passToken；浏览器也不会拿到完整 user_id。"
    ),
)
def account_status(service: SettingsDep) -> AccountSettingsStatus:
    return service.account_status()


@router.post(
    "/account",
    response_model=AccountSettingsStatus,
    summary="登录小米账户并保存凭证",
    description=(
        "使用提交的 user_id/passToken 向小米云验证登录，成功后把轮换后的 "
        "passToken 写入操作系统钥匙串，并更新区域与配置模式。"
        "请求必须带 `X-Mi-Fitness-Confirm: settings`；凭证只接受 JSON 请求体，"
        "不会出现在响应、日志或配置文件中。"
    ),
    responses={
        401: {"description": "user_id 或 passToken 无效/已过期"},
        403: {"description": "缺少 X-Mi-Fitness-Confirm: settings 请求头"},
        422: {"description": "请求参数校验失败"},
        503: {"description": "无法写入操作系统钥匙串"},
        504: {"description": "连接小米云超时"},
    },
)
async def login_account(
    service: SettingsDep,
    payload: AccountSettingsRequest,
    _confirmed: Confirm,
) -> AccountSettingsStatus:
    return await service.login(payload)


@router.get(
    "/coach",
    response_model=CoachSettings,
    summary="AI 教练配置状态",
    description=(
        "返回非敏感 AI 配置、Endpoint 类型、Key 是否已配置以及远程同意状态。"
        "不会返回 API Key。"
    ),
)
def coach_status(service: SettingsDep) -> CoachSettings:
    return service.coach_status()


@router.post(
    "/coach",
    response_model=CoachSettings,
    summary="保存 AI 教练配置",
    description=(
        "保存供应商、模型、端点、语言和周数等非敏感配置；apiKey 只写入系统钥匙串。"
        "远程端点需要 `consent=true` 才会启用。"
        "请求必须带 `X-Mi-Fitness-Confirm: settings`。"
    ),
    responses={
        403: {"description": "缺少 X-Mi-Fitness-Confirm: settings 请求头"},
        409: {"description": "远程端点尚未记录同意"},
        422: {"description": "配置校验失败或缺少启用所需的 API Key"},
        500: {"description": "无法保存本地配置文件"},
        503: {"description": "无法写入操作系统钥匙串"},
    },
)
def update_coach(
    service: SettingsDep,
    payload: CoachSettingsRequest,
    _confirmed: Confirm,
) -> CoachSettings:
    return service.update_coach(payload)
