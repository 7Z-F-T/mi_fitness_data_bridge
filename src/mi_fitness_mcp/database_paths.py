"""Shared validation for user-selected SQLite database paths.

The web settings page and the installer's non-interactive CLI command both use
this helper so a path accepted by one entry point is accepted by the other.
Only the path itself is handled here; schema creation remains in ``Database``.
"""

from __future__ import annotations

from pathlib import Path

DATABASE_SUFFIXES = frozenset({".db", ".sqlite", ".sqlite3"})


def normalize_database_path(raw: str | Path) -> Path:
    """Return an absolute database path or raise ``ValueError``.

    The path must be absolute and use a database-like suffix. The file does not
    need to exist; the caller decides whether to create/initialize it.
    """
    text = str(raw).strip()
    if not text:
        raise ValueError("请填写数据库文件路径。")
    path = Path(text).expanduser()
    if not path.is_absolute():
        raise ValueError("请填写绝对路径。")
    if path.exists() and path.is_dir():
        raise ValueError("该路径是目录，请填写数据库文件路径。")
    if path.suffix.lower() not in DATABASE_SUFFIXES:
        raise ValueError("数据库文件需使用 .db、.sqlite 或 .sqlite3 扩展名。")
    try:
        return path.resolve()
    except OSError as exc:
        raise ValueError("路径不可用，请检查盘符和目录是否存在。") from exc
