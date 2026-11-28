"""Synthetic tests for the loopback desktop command."""

from __future__ import annotations

import pytest

from mi_fitness_mcp import main as cli
from mi_fitness_mcp.web import cli as web_cli


def test_bind_loopback_socket_falls_back_when_port_busy():
    blocker, port = web_cli._bind_loopback_socket(0)
    try:
        sock, actual = web_cli._bind_loopback_socket(port)
        try:
            assert actual != port
            assert actual > 0
            assert sock.getsockname()[0] == "127.0.0.1"
        finally:
            sock.close()
    finally:
        blocker.close()


def test_bind_loopback_socket_uses_ephemeral_port():
    sock, port = web_cli._bind_loopback_socket(0)
    try:
        assert port > 0
        assert sock.getsockname() == ("127.0.0.1", port)
    finally:
        sock.close()


def test_bind_loopback_socket_rejects_out_of_range():
    with pytest.raises(SystemExit):
        web_cli._bind_loopback_socket(70000)


def test_open_when_started_opens_browser(monkeypatch):
    opened: list[str] = []
    monkeypatch.setattr(web_cli.webbrowser, "open", lambda url: opened.append(url))

    class StartedServer:
        started = True
        should_exit = False

    web_cli._open_when_started(
        StartedServer(), "http://127.0.0.1:9123/", timeout_seconds=0.5
    )
    assert opened == ["http://127.0.0.1:9123/"]


def test_open_when_started_stops_on_exit(monkeypatch):
    opened: list[str] = []
    monkeypatch.setattr(web_cli.webbrowser, "open", lambda url: opened.append(url))

    class ExitingServer:
        started = False
        should_exit = True

    web_cli._open_when_started(
        ExitingServer(), "http://127.0.0.1:9123/", timeout_seconds=1.0
    )
    assert opened == []


def test_run_desktop_binds_loopback_and_serves(monkeypatch, tmp_path):
    captured: dict[str, object] = {}

    class FakeSocket:
        def __init__(self):
            self.closed = False

        def close(self):
            self.closed = True

    fake_socket = FakeSocket()
    app = object()

    monkeypatch.setattr(
        "mi_fitness_mcp.web.app.create_app",
        lambda db_path=None: app,
    )
    monkeypatch.setattr(
        "mi_fitness_mcp.web.static_site.resolve_frontend_dist",
        lambda explicit=None: tmp_path,
    )
    monkeypatch.setattr(
        web_cli, "_bind_loopback_socket", lambda port: (fake_socket, 9123)
    )

    def fake_serve(app_arg, sock, *, port, open_browser):
        captured.update(
            app=app_arg, sock=sock, port=port, open_browser=open_browser
        )

    monkeypatch.setattr(web_cli, "_serve_forever", fake_serve)

    web_cli.run_desktop(
        port=8765, db_path=tmp_path / "custom.db", open_browser=False
    )

    assert captured == {
        "app": app,
        "sock": fake_socket,
        "port": 9123,
        "open_browser": False,
    }
    assert fake_socket.closed is True


def test_serve_forever_uses_loopback_and_provided_socket(monkeypatch):
    import uvicorn

    captured: dict[str, object] = {}

    class FakeServer:
        def __init__(self, config):
            captured["config"] = config
            self.started = False
            self.should_exit = False

        def run(self, sockets=None):
            captured["sockets"] = sockets

    monkeypatch.setattr(uvicorn, "Server", FakeServer)
    app = object()
    sock = object()

    web_cli._serve_forever(app, sock, port=9123, open_browser=False)

    assert captured["sockets"] == [sock]
    config = captured["config"]
    assert config.host == "127.0.0.1"
    assert config.port == 9123


def test_desktop_cli_dispatches(monkeypatch, tmp_path):
    captured: dict[str, object] = {}
    monkeypatch.setattr(
        "mi_fitness_mcp.web.cli.run_desktop",
        lambda **kwargs: captured.update(kwargs),
    )
    database = tmp_path / "custom.db"

    cli.main(["desktop", "--port", "9123", "--no-browser", "--db", str(database)])

    assert captured == {
        "port": 9123,
        "db_path": database,
        "open_browser": False,
    }


def test_desktop_cli_opens_browser_by_default(monkeypatch):
    captured: dict[str, object] = {}
    monkeypatch.setattr(
        "mi_fitness_mcp.web.cli.run_desktop",
        lambda **kwargs: captured.update(kwargs),
    )

    cli.main(["desktop", "--port", "9123"])

    assert captured["open_browser"] is True
