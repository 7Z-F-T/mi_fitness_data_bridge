"""Schemas for database readiness and local onboarding status."""

from __future__ import annotations

from typing import Literal

from pydantic import ConfigDict, Field

from mi_fitness_mcp.web.schemas import ApiModel, _to_camel
from mi_fitness_mcp.web.settings_schemas import AccountSettingsStatus

DatabaseState = Literal["missing", "uninitialized", "ready", "invalid", "busy"]
DatabasePathSource = Literal["cli", "env", "config", "default"]


class DatabaseStatus(ApiModel):
    path: str
    source: DatabasePathSource
    state: DatabaseState
    exists: bool
    has_data: bool
    can_initialize: bool
    can_switch: bool
    size_bytes: int | None = None
    detail: str | None = None


class SystemStatus(ApiModel):
    version: str
    database: DatabaseStatus
    account: AccountSettingsStatus


class DatabaseSwitchRequest(ApiModel):
    model_config = ConfigDict(
        alias_generator=_to_camel,
        populate_by_name=True,
        extra="forbid",
    )

    path: str = Field(min_length=1, max_length=4096)
