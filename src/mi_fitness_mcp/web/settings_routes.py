"""Local settings routes: Xiaomi account login and optional AI configuration.

Writes require ``X-Mi-Fitness-Confirm: settings``. Submitted secrets are kept in
the request body only, written to the OS keyring, and never included in a
response or log. The API still binds to loopback only.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from mi_fitness_mcp.web.exceptions import SettingsConfirmationError
from mi_fitness_mcp.web.qr_login_service import QrLoginService
from mi_fitness_mcp.web.settings_schemas import (
    AccountSettingsRequest,
    AccountSettingsStatus,
    CoachSettings,
    CoachSettingsRequest,
    QrLoginStartResponse,
    QrLoginStatusResponse,
)
from mi_fitness_mcp.web.settings_service import SettingsService

router = APIRouter(prefix="/settings", tags=["settings"])


def get_settings_service(request: Request) -> SettingsService:
    return request.app.state.settings


def get_qr_login_service(request: Request) -> QrLoginService:
    return request.app.state.qr_login


SettingsDep = Annotated[SettingsService, Depends(get_settings_service)]
QrDep = Annotated[QrLoginService, Depends(get_qr_login_service)]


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


@router.post(
    "/account/qr",
    response_model=QrLoginStartResponse,
    summary="开始小米扫码登录（实验性）",
    description=(
        "向小米申请扫码登录二维码并返回图片 data URL。浏览器只轮询本机状态接口，"
        "不直接访问小米。同一进程同时只允许一个扫码会话；创建有频率限制。"
        "这是非官方、实验性流程，部分账号可能被风控拒绝，失败时可改用整段 Cookie 粘贴。"
        "请求必须带 `X-Mi-Fitness-Confirm: settings`。"
    ),
    responses={
        403: {"description": "缺少 X-Mi-Fitness-Confirm: settings 请求头"},
        409: {"description": "已有扫码会话进行中"},
        429: {"description": "扫码登录请求过于频繁"},
        502: {"description": "无法启动扫码登录或上游响应异常"},
    },
)
async def start_qr_login(
    qr: QrDep,
    _confirmed: Confirm,
) -> QrLoginStartResponse:
    return await qr.start()


@router.get(
    "/account/qr/{session_id}",
    response_model=QrLoginStatusResponse,
    summary="查询扫码登录状态（实验性）",
    description=(
        "返回当前扫码会话状态，不包含二维码 URL、登录 URL、Cookie 或 token。"
        "前端建议每 2 秒轮询一次；后端对小米的长轮询有严格次数和总时长上限。"
    ),
    responses={404: {"description": "会话不存在或已过期"}},
)
async def qr_login_status(qr: QrDep, session_id: str) -> QrLoginStatusResponse:
    return await qr.status(session_id)


@router.post(
    "/account/qr/{session_id}/cancel",
    response_model=QrLoginStatusResponse,
    summary="取消扫码登录（实验性）",
    description=(
        "取消当前扫码会话并停止所有后台请求。"
        "请求必须带 `X-Mi-Fitness-Confirm: settings`。"
    ),
    responses={
        403: {"description": "缺少 X-Mi-Fitness-Confirm: settings 请求头"},
        404: {"description": "会话不存在或已过期"},
    },
)
async def cancel_qr_login(
    qr: QrDep,
    session_id: str,
    _confirmed: Confirm,
) -> QrLoginStatusResponse:
    return await qr.cancel(session_id)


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
