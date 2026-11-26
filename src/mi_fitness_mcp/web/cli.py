"""Command-line entry point for the local Web API."""

from __future__ import annotations

import ipaddress
from pathlib import Path


def _is_loopback(host: str) -> bool:
    normalized = host.strip().lower()
    if normalized == "localhost" or normalized.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def run_web(
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    db_path: Path | None = None,
) -> None:
    """Run the FastAPI app with uvicorn on a loopback address only.

    The settings endpoints accept credentials and the query endpoints expose
    health data, so a non-loopback bind is refused rather than warned about.
    """
    if not _is_loopback(host):
        raise SystemExit(
            "出于安全考虑，Web API 只允许监听回环地址"
            "（127.0.0.1、localhost 或 ::1）；请勿暴露到公网。"
        )
    try:
        import uvicorn
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise SystemExit(
            "Web 依赖未安装。请运行：pip install -e '.[web]'"
        ) from exc

    from mi_fitness_mcp.web.app import create_app

    app = create_app(db_path=db_path)
    uvicorn.run(app, host=host, port=port, log_level="info")
