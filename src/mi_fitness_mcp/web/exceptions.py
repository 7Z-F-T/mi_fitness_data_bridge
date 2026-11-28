"""Domain exceptions for the local read-only web API.

Each exception carries a stable machine-readable code, a friendly user message
and an HTTP status. The app translates them into a consistent JSON envelope.
"""

from __future__ import annotations

from typing import Any


class ApiError(Exception):
    """Base class for expected API failures."""

    status_code: int = 500
    code: str = "INTERNAL_ERROR"
    message: str = "服务器内部错误，请稍后重试。"

    def __init__(
        self,
        message: str | None = None,
        *,
        details: Any | None = None,
        code: str | None = None,
        status_code: int | None = None,
    ) -> None:
        if message:
            self.message = message
        if code:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details = details
        super().__init__(self.message)


class WorkoutNotFoundError(ApiError):
    status_code = 404
    code = "WORKOUT_NOT_FOUND"
    message = "没有找到这场运动，可能尚未同步或已被删除。"


class NoDataError(ApiError):
    status_code = 404
    code = "NO_DATA"
    message = "数据库还没有可展示的健康数据，请先运行 `mi-fitness-bridge sync`。"


class AmbiguousUserError(ApiError):
    status_code = 409
    code = "AMBIGUOUS_USER"
    message = (
        "数据库包含多个账号的数据，无法确定要展示哪一个。"
        "请设置环境变量 MI_FITNESS_WEB_USER_ID 指定账号后重试。"
    )


class DatabaseUnavailableError(ApiError):
    status_code = 503
    code = "DATABASE_UNAVAILABLE"
    message = (
        "本地数据库不存在或无法打开。"
        "请先运行 `mi-fitness-bridge sync` 同步数据，并确认数据库路径正确。"
    )


class DatabaseLockedError(ApiError):
    status_code = 503
    code = "DATABASE_LOCKED"
    message = "数据库正被同步进程占用，请稍后重试。"


class DatabaseConfirmationError(ApiError):
    status_code = 403
    code = "DATABASE_CONFIRMATION_REQUIRED"
    message = "缺少数据库操作确认头，请从本地设置页发起操作。"


class DatabasePathLockedError(ApiError):
    status_code = 409
    code = "DATABASE_PATH_LOCKED"
    message = (
        "当前数据库路径由命令行 --db 或 MI_FITNESS_DB_PATH 指定，"
        "无法在页面切换。请重启应用并去掉该参数后再切换。"
    )


class DatabasePathInvalidError(ApiError):
    status_code = 422
    code = "DATABASE_PATH_INVALID"
    message = "数据库路径无效，请使用绝对路径并以 .db、.sqlite 或 .sqlite3 结尾。"


class DatabaseFileInvalidError(ApiError):
    status_code = 409
    code = "DATABASE_INVALID"
    message = (
        "该文件不是有效的 SQLite 数据库，或包含其他应用的数据表；"
        "请选择本应用的数据库文件。"
    )


class DatabaseInitializationError(ApiError):
    status_code = 409
    code = "DATABASE_INIT_FAILED"
    message = "无法初始化数据库，请确认路径可写且不是其他程序占用的文件。"


class QueryError(ApiError):
    status_code = 500
    code = "QUERY_ERROR"
    message = "读取本地数据时发生错误，请稍后重试。"


class SyncConfirmationError(ApiError):
    status_code = 403
    code = "SYNC_CONFIRMATION_REQUIRED"
    message = "缺少同步确认头，请从本地数据台发起同步。"


class SyncInProgressError(ApiError):
    status_code = 409
    code = "SYNC_IN_PROGRESS"
    message = "已有同步任务正在进行，请等待完成后再试。"


class CredentialsMissingError(ApiError):
    status_code = 409
    code = "CREDENTIALS_MISSING"
    message = (
        "未找到小米账户凭证，请到本页「设置」中登录小米账户，"
        "或在终端运行 `mi-fitness-bridge setup`。"
    )


class SettingsConfirmationError(ApiError):
    status_code = 403
    code = "SETTINGS_CONFIRMATION_REQUIRED"
    message = "缺少设置确认头，请从本地设置页保存配置。"


class CredentialsInvalidError(ApiError):
    status_code = 401
    code = "ACCOUNT_LOGIN_FAILED"
    message = (
        "小米账户登录失败：user_id/passToken 可能无效、已过期或已被其他登录轮换，"
        "或区域不正确。请重新登录小米页面，复制同一 Cookie 中的 user_id 与 passToken。"
    )


class AccountLoginTimeoutError(ApiError):
    status_code = 504
    code = "ACCOUNT_LOGIN_TIMEOUT"
    message = "连接小米云超时，请检查网络后重试。"


class AccountConnectFailedError(ApiError):
    status_code = 502
    code = "ACCOUNT_CONNECT_FAILED"
    message = (
        "无法连接小米云，请检查网络后重试；如果 token 已过期，"
        "请重新登录小米页面获取新值。"
    )


class AccountUserIdRequiredError(ApiError):
    status_code = 422
    code = "ACCOUNT_USER_ID_REQUIRED"
    message = (
        "首次登录需要填写 user_id；已保存账户时可只粘贴新的 passToken。"
    )


class KeyringUnavailableError(ApiError):
    status_code = 503
    code = "KEYRING_UNAVAILABLE"
    message = (
        "无法写入操作系统钥匙串，凭证未保存。"
        "请检查系统钥匙串后端后重试，或改用 `mi-fitness-bridge setup`。"
    )


class SettingsStorageError(ApiError):
    status_code = 500
    code = "SETTINGS_STORAGE_ERROR"
    message = "无法保存本地配置文件，请检查配置目录权限后重试。"


class AccountRateLimitedError(ApiError):
    status_code = 429
    code = "ACCOUNT_RATE_LIMITED"
    message = "登录尝试过于频繁，请稍后再试。"

    def __init__(self, retry_after: int) -> None:
        self.retry_after = max(1, int(retry_after))
        super().__init__(
            f"登录尝试过于频繁，请 {self.retry_after} 秒后再试。",
            details={"retryAfter": self.retry_after},
        )


class QrRateLimitedError(ApiError):
    status_code = 429
    code = "QR_RATE_LIMITED"
    message = "扫码登录请求过于频繁，请稍后再试。"

    def __init__(self, retry_after: int) -> None:
        self.retry_after = max(1, int(retry_after))
        super().__init__(
            f"扫码登录请求过于频繁，请 {self.retry_after} 秒后再试。",
            details={"retryAfter": self.retry_after},
        )


class QrLoginInProgressError(ApiError):
    status_code = 409
    code = "QR_LOGIN_IN_PROGRESS"
    message = "已有扫码登录会话在进行中，请先完成或取消后再试。"


class QrSessionNotFoundError(ApiError):
    status_code = 404
    code = "QR_SESSION_NOT_FOUND"
    message = "扫码登录会话不存在或已过期，请重新发起。"


class QrLoginStartError(ApiError):
    status_code = 502
    code = "QR_LOGIN_START_FAILED"
    message = (
        "无法启动小米扫码登录（可能是风控或上游接口变化）。"
        "请稍后重试，或改用整段 Cookie 粘贴登录。"
    )


class CoachSettingsValidationError(ApiError):
    status_code = 422
    code = "COACH_SETTINGS_INVALID"
    message = "AI 配置未通过校验，请检查供应商、模型和端点。"


class CoachConsentRequiredError(ApiError):
    status_code = 409
    code = "LLM_CONSENT_REQUIRED"
    message = (
        "向远程 AI 端点发送训练摘要前必须显式同意。"
        "请勾选同意后重试，或改用本机 Ollama 等本地端点。"
    )


class InvalidDataTypesError(ApiError):
    status_code = 422
    code = "INVALID_DATA_TYPES"
    message = "包含不支持的数据类型，请检查后重试。"


class InvalidSyncRangeError(ApiError):
    status_code = 422
    code = "INVALID_SYNC_RANGE"
    message = "同步时间段不合法：开始和结束日期需同时提供，单次最多 31 天。"


class CoachConfirmationError(ApiError):
    status_code = 403
    code = "COACH_CONFIRMATION_REQUIRED"
    message = "缺少 coach 确认头，请从本地目标页发起操作。"


class CoachNotInitializedError(ApiError):
    status_code = 409
    code = "COACH_NOT_INITIALIZED"
    message = (
        "coach 数据表尚未初始化。请先运行一次 coach 命令，例如 "
        "`mi-fitness-bridge coach status`。"
    )


class CoachDisabledError(ApiError):
    status_code = 409
    code = "COACH_DISABLED"
    message = (
        "coach AI 未启用，请到本页「设置」中配置 AI 供应商和 API Key，"
        "或在终端运行 `mi-fitness-bridge coach setup`。"
    )


class CoachGoalNotFoundError(ApiError):
    status_code = 404
    code = "GOAL_NOT_FOUND"
    message = "没有找到该运动目标。"


class CoachPlanNotFoundError(ApiError):
    status_code = 404
    code = "PLAN_NOT_FOUND"
    message = "没有找到该训练计划。"


class CoachValidationError(ApiError):
    status_code = 422
    code = "COACH_VALIDATION_FAILED"
    message = "目标或计划未通过校验，请检查输入。"


class CoachLLMError(ApiError):
    status_code = 502
    code = "LLM_UNAVAILABLE"
    message = "AI 服务暂时不可用，请稍后重试。"

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message, code=code, status_code=status_code)
