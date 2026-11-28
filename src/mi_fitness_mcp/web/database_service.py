"""Database readiness, initialization, and path switching for the local UI.

The query API remains read-only. This service deliberately creates schema only
when the user explicitly clicks "initialize" (or switches to a new database),
and never touches an existing non-application SQLite file. Path changes are
persisted to ``config.json`` without any credential fields.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from mi_fitness_mcp.config import load_config, save_config
from mi_fitness_mcp.database_paths import normalize_database_path
from mi_fitness_mcp.storage import Database
from mi_fitness_mcp.web import exceptions
from mi_fitness_mcp.web.system_schemas import DatabaseStatus

logger = logging.getLogger(__name__)

# A cache created by this application always has these tables. A file with
# health tables but without sync_state is an older cache and may be upgraded.
_CORE_TABLES = frozenset({"daily_activity", "sync_state"})
_DATA_TABLES = (
    "daily_activity",
    "sleep_sessions",
    "workouts",
    "body_measurements",
    "heart_rate_samples",
    "spo2_samples",
    "stress_samples",
    "abnormal_heart_beat_events",
)


class DatabaseService:
    """Track one database path and expose explicit onboarding actions."""

    def __init__(
        self,
        path: Path | str,
        *,
        source: Literal["cli", "env", "config", "default"],
        can_switch: bool,
        on_change: Callable[[Path], None] | None = None,
    ) -> None:
        self._path = Path(path).expanduser()
        self.source = source
        self.can_switch = can_switch
        self._on_change = on_change

    @property
    def path(self) -> Path:
        return self._path

    def status(self) -> DatabaseStatus:
        path = self._path
        display_path = self._display_path(path)
        if not path.exists():
            return DatabaseStatus(
                path=display_path,
                source=self.source,
                state="missing",
                exists=False,
                has_data=False,
                can_initialize=True,
                can_switch=self.can_switch,
            )
        if path.is_dir():
            return self._invalid(display_path, detail="is_directory")

        size_bytes = self._size_bytes(path)
        tables, detail = self._read_tables(path)
        if detail == "locked":
            return DatabaseStatus(
                path=display_path,
                source=self.source,
                state="busy",
                exists=True,
                has_data=False,
                can_initialize=False,
                can_switch=self.can_switch,
                size_bytes=size_bytes,
                detail="locked",
            )
        if tables is None:
            return self._invalid(display_path, detail=detail, size_bytes=size_bytes)
        if not tables:
            return DatabaseStatus(
                path=display_path,
                source=self.source,
                state="uninitialized",
                exists=True,
                has_data=False,
                can_initialize=True,
                can_switch=self.can_switch,
                size_bytes=size_bytes,
            )
        if not (_CORE_TABLES & tables):
            return self._invalid(
                display_path, detail="foreign_schema", size_bytes=size_bytes
            )

        has_data = self._has_data(path, tables)
        ready = _CORE_TABLES.issubset(tables)
        return DatabaseStatus(
            path=display_path,
            source=self.source,
            state="ready" if ready else "uninitialized",
            exists=True,
            has_data=has_data,
            can_initialize=not ready,
            can_switch=self.can_switch,
            size_bytes=size_bytes,
        )

    def initialize(self) -> DatabaseStatus:
        """Create/migrate the schema at the current path."""
        path = self._path
        self._ensure_initializable(path)
        try:
            Database(path)
        except (sqlite3.Error, OSError) as exc:
            logger.warning("Database initialization failed: %s", type(exc).__name__)
            raise exceptions.DatabaseInitializationError() from exc
        self._notify()
        return self.status()

    def switch(self, raw_path: str) -> DatabaseStatus:
        """Point the app at another database file and persist the choice."""
        if not self.can_switch:
            raise exceptions.DatabasePathLockedError()
        try:
            path = normalize_database_path(raw_path)
        except ValueError as exc:
            raise exceptions.DatabasePathInvalidError(str(exc)) from exc

        self._ensure_initializable(path)
        try:
            Database(path)
        except (sqlite3.Error, OSError) as exc:
            logger.warning("Database switch initialization failed: %s", type(exc).__name__)
            raise exceptions.DatabaseInitializationError() from exc

        try:
            config = load_config()
            config.database_path = path
            save_config(config)
        except Exception as exc:
            logger.warning("Failed to persist database path: %s", type(exc).__name__)
            raise exceptions.SettingsStorageError() from exc

        self._path = path
        self.source = "config"
        self._notify()
        return self.status()

    def _ensure_initializable(self, path: Path) -> None:
        if path.exists() and path.is_dir():
            raise exceptions.DatabaseFileInvalidError()
        if not path.exists():
            return
        tables, detail = self._read_tables(path)
        if detail == "locked":
            raise exceptions.DatabaseLockedError()
        if tables is None:
            raise exceptions.DatabaseFileInvalidError()
        if tables and not (_CORE_TABLES & tables):
            raise exceptions.DatabaseFileInvalidError()

    @staticmethod
    def _display_path(path: Path) -> str:
        try:
            return str(path.resolve())
        except OSError:
            return str(path)

    @staticmethod
    def _size_bytes(path: Path) -> int | None:
        try:
            return path.stat().st_size
        except OSError:
            return None

    @staticmethod
    def _read_tables(path: Path) -> tuple[set[str] | None, str | None]:
        try:
            database = Database(path, read_only=True)
            with database._get_connection() as conn:
                rows = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
                return {str(row["name"]) for row in rows}, None
        except FileNotFoundError:
            return None, "missing"
        except sqlite3.OperationalError as exc:
            message = str(exc).lower()
            if "locked" in message or "busy" in message:
                return None, "locked"
            if "unable to open" in message or "permission" in message:
                return None, "unreadable"
            return None, "not_sqlite"
        except sqlite3.DatabaseError:
            return None, "not_sqlite"
        except OSError:
            return None, "unreadable"

    @staticmethod
    def _has_data(path: Path, tables: set[str]) -> bool:
        available = [table for table in _DATA_TABLES if table in tables]
        if not available:
            return False
        try:
            database = Database(path, read_only=True)
            with database._get_connection() as conn:
                for table in available:
                    if conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
                        return True
        except (sqlite3.Error, OSError):
            return False
        return False

    def _invalid(
        self,
        display_path: str,
        *,
        detail: str,
        size_bytes: int | None = None,
    ) -> DatabaseStatus:
        return DatabaseStatus(
            path=display_path,
            source=self.source,
            state="invalid",
            exists=True,
            has_data=False,
            can_initialize=False,
            can_switch=self.can_switch,
            size_bytes=size_bytes,
            detail=detail,
        )

    def _notify(self) -> None:
        if self._on_change is None:
            return
        try:
            self._on_change(self._path)
        except Exception:
            logger.warning("Database change callback failed", exc_info=True)
