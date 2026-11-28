"""Build the Debian package from a synthetic PyInstaller layout.

Runs only where dpkg-deb is available (Linux CI). The real release build uses
the same script on ubuntu-22.04.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKIP = not sys.platform.startswith("linux") or shutil.which("dpkg-deb") is None


@pytest.mark.skipif(SKIP, reason="dpkg-deb is available on Linux CI only")
def test_build_deb_layout(tmp_path):
    dist = tmp_path / "dist" / "mi-fitness-bridge"
    (dist / "_internal").mkdir(parents=True)
    executable = dist / "mi-fitness-bridge"
    executable.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    executable.chmod(0o755)
    (dist / "_internal" / "marker.txt").write_text(
        "synthetic\n", encoding="utf-8"
    )

    icons = tmp_path / "icons"
    icon_result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "generate_icons.py"),
            "--output",
            str(icons),
            "--master-size",
            "64",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert icon_result.returncode == 0, icon_result.stderr

    output_dir = tmp_path / "out"
    env = {**os.environ, "MI_FITNESS_ICON": str(icons / "icon.png")}
    result = subprocess.run(
        [
            "bash",
            str(ROOT / "packaging" / "linux" / "build-deb.sh"),
            "0.4.0",
            str(dist),
            str(output_dir),
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stderr

    deb = output_dir / "mi-fitness-bridge-0.4.0-linux-amd64.deb"
    assert deb.is_file()

    fields = subprocess.run(
        [
            "dpkg-deb",
            "--field",
            str(deb),
            "Package",
            "Version",
            "Architecture",
            "Depends",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert fields.returncode == 0, fields.stderr
    assert "Package: mi-fitness-bridge" in fields.stdout
    assert "Version: 0.4.0" in fields.stdout
    assert "Architecture: amd64" in fields.stdout
    assert "libsecret-1-0" in fields.stdout

    contents = subprocess.run(
        ["dpkg-deb", "--contents", str(deb)],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert contents.returncode == 0, contents.stderr
    assert "./opt/mi-fitness-bridge/mi-fitness-bridge" in contents.stdout
    assert (
        "./usr/bin/mi-fitness-bridge -> /opt/mi-fitness-bridge/mi-fitness-bridge"
        in contents.stdout
    )
    assert "./usr/share/applications/mi-fitness-bridge.desktop" in contents.stdout
    assert (
        "./usr/share/icons/hicolor/512x512/apps/mi-fitness-bridge.png"
        in contents.stdout
    )
