"""Command-line entry points for the local Web API and desktop mode."""

from __future__ import annotations

import ipaddress
import socket
import threading
import time
import webbrowser
from pathlib import Path

DESKTOP_HOST = "127.0.0.1"


def _is_loopback(host: str) -> bool:
    normalized = host.strip().lower()
    if normalized == "localhost" or normalized.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(normalized).is_loopback
    except ValueError:
        return False


def _web_dependency_error() -> SystemExit:
    return SystemExit("Web 依赖未安装。请运行：pip install -e '.[web]'")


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
        raise _web_dependency_error() from exc

    from mi_fitness_mcp.web.app import create_app

    app = create_app(db_path=db_path)
    uvicorn.run(app, host=host, port=port, log_level="info")


def _bind_loopback_socket(port: int) -> tuple[socket.socket, int]:
    """Bind a listening socket on 127.0.0.1.

    The requested port is tried first; if it is busy, an ephemeral port is used
    instead. The socket is returned already bound/listening so uvicorn can serve
    it directly without a bind race.
    """
    if not 0 <= port <= 65535:
        raise SystemExit(f"端口超出范围：{port}")
    last_error: OSError | None = None
    for candidate in (port, 0):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind((DESKTOP_HOST, candidate))
            sock.listen(128)
            return sock, int(sock.getsockname()[1])
        except OSError as exc:
            last_error = exc
            sock.close()
            if candidate == 0:
                break
    raise SystemExit(f"无法绑定本机回环端口：{last_error}")


def _open_when_started(server, url: str, timeout_seconds: float = 10.0) -> None:
    """Open the browser once uvicorn reports readiness (daemon thread target)."""
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if getattr(server, "started", False):
            try:
                webbrowser.open(url)
            except Exception:
                print(f"无法自动打开浏览器，请手动访问 {url}")
            return
        if getattr(server, "should_exit", False):
            return
        time.sleep(0.1)


def _serve_forever(app, sock: socket.socket, *, port: int, open_browser: bool) -> None:
    try:
        import uvicorn
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise _web_dependency_error() from exc

    config = uvicorn.Config(app, host=DESKTOP_HOST, port=port, log_level="info")
    server = uvicorn.Server(config)
    url = f"http://{DESKTOP_HOST}:{port}/"
    if open_browser:
        threading.Thread(
            target=_open_when_started,
            args=(server, url),
            name="mi-fitness-open-browser",
            daemon=True,
        ).start()
    server.run(sockets=[sock])


def run_desktop(
    *,
    port: int = 8765,
    db_path: Path | None = None,
    open_browser: bool = True,
) -> None:
    """Serve the dashboard and API on loopback, then open the local browser.

    The server runs in the foreground (Ctrl+C exits). A console window is kept
    intentionally in the packaged build so the user has a visible way to stop
    the local service; a native window/tray is a later phase.
    """
    try:
        import uvicorn  # noqa: F401
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise _web_dependency_error() from exc

    from mi_fitness_mcp.web.app import create_app
    from mi_fitness_mcp.web.static_site import resolve_frontend_dist

    if resolve_frontend_dist() is None:
        print("⚠️  未找到前端构建产物（frontend/dist），当前只提供 API。")
        print("   可先在 frontend/ 运行：pnpm install && pnpm build")

    app = create_app(db_path=db_path)
    sock, actual_port = _bind_loopback_socket(port)
    if port and actual_port != port:
        print(f"ℹ️  端口 {port} 已被占用，改用 {actual_port}。")
    print(f"本地桌面服务： http://{DESKTOP_HOST}:{actual_port}/")
    print("按 Ctrl+C 停止服务。")
    try:
        _serve_forever(app, sock, port=actual_port, open_browser=open_browser)
    finally:
        sock.close()
