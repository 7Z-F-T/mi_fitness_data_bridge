"""Local onboarding routes: database readiness, initialization, and switching.

Status reads are ordinary GETs. Initialization/switching require
``X-Mi-Fitness-Confirm: database`` so a cross-site page cannot create or switch
the local database through a simple form. All endpoints stay loopback-only.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from mi_fitness_mcp import __version__
from mi_fitness_mcp.web.database_service import DatabaseService
from mi_fitness_mcp.web.dependencies import get_sync_coordinator
from mi_fitness_mcp.web.exceptions import (
    DatabaseConfirmationError,
    SyncInProgressError,
)
from mi_fitness_mcp.web.settings_service import SettingsService
from mi_fitness_mcp.web.sync import SyncCoordinator
from mi_fitness_mcp.web.system_schemas import (
    DatabaseStatus,
    DatabaseSwitchRequest,
    SystemStatus,
)

router = APIRouter(tags=["database"])


def get_database_service(request: Request) -> DatabaseService:
    return request.app.state.database


def get_settings_service(request: Request) -> SettingsService:
    return request.app.state.settings


def require_database_confirmation(request: Request) -> None:
    if request.headers.get("X-Mi-Fitness-Confirm") != "database":
        raise DatabaseConfirmationError()


DatabaseDep = Annotated[DatabaseService, Depends(get_database_service)]
SettingsDep = Annotated[SettingsService, Depends(get_settings_service)]
SyncDep = Annotated[SyncCoordinator, Depends(get_sync_coordinator)]
DatabaseConfirm = Annotated[None, Depends(require_database_confirmation)]


@router.get(
    "/system/status",
    response_model=SystemStatus,
    tags=["system"],
    summary="本地初始化状态",
    description=(
        "返回数据库路径、来源、是否存在/已初始化/可用、是否已有数据，"
        "以及账户是否已配置。用于首次启动引导和设置页的数据库卡片；"
        "不会创建或修改数据库。"
    ),
)
def system_status(
    database: DatabaseDep,
    settings: SettingsDep,
) -> SystemStatus:
    return SystemStatus(
        version=__version__,
        database=database.status(),
        account=settings.account_status(),
    )


@router.post(
    "/database/initialize",
    response_model=DatabaseStatus,
    summary="初始化当前数据库",
    description=(
        "在当前路径创建 SQLite 表结构（或补齐旧缓存缺少的表）。"
        "不会删除已有数据，也不会配置账户凭证。"
        "请求必须带 `X-Mi-Fitness-Confirm: database`。"
    ),
    responses={
        403: {"description": "缺少 X-Mi-Fitness-Confirm: database 请求头"},
        409: {"description": "同步进行中，或文件不是可初始化的 SQLite 数据库"},
    },
)
def initialize_database(
    database: DatabaseDep,
    sync: SyncDep,
    _confirmed: DatabaseConfirm,
) -> DatabaseStatus:
    if sync.is_active:
        raise SyncInProgressError()
    return database.initialize()


@router.post(
    "/database/switch",
    response_model=DatabaseStatus,
    summary="切换数据库文件",
    description=(
        "切换到另一个 SQLite 数据库文件并写入 config.json；新文件不存在时会"
        "创建表结构。不会移动或删除原数据库。请求必须带 "
        "`X-Mi-Fitness-Confirm: database`；当前路径由 --db 或 "
        "MI_FITNESS_DB_PATH 指定时拒绝切换。"
    ),
    responses={
        403: {"description": "缺少 X-Mi-Fitness-Confirm: database 请求头"},
        409: {
            "description": "同步进行中，或路径由 --db/MI_FITNESS_DB_PATH 锁定"
        },
        422: {"description": "路径不是绝对路径或扩展名不正确"},
    },
)
def switch_database(
    database: DatabaseDep,
    sync: SyncDep,
    payload: DatabaseSwitchRequest,
    _confirmed: DatabaseConfirm,
) -> DatabaseStatus:
    if sync.is_active:
        raise SyncInProgressError()
    return database.switch(payload.path)
