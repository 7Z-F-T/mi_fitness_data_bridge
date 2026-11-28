"""Static packaging invariants for the Phase 2 installers and workflows."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_inno_installer_is_per_user_and_preserves_user_data():
    script = _read("packaging/windows/mi-fitness-bridge.iss")

    assert "PrivilegesRequired=lowest" in script
    assert "{localappdata}" in script
    assert "[UninstallDelete]" not in script
    assert 'Parameters: "desktop"' in script
    assert "dist\\mi-fitness-bridge" in script


def test_inno_installer_configures_database_path_without_overwriting():
    script = _read("packaging/windows/mi-fitness-bridge.iss")

    assert "CreateInputDirPage" in script
    assert "GetDatabasePath" in script
    assert "database set --path" in script
    assert "--if-missing" in script


def test_dmg_contains_applications_shortcut():
    script = _read("packaging/macos/build-dmg.sh")

    assert "ln -s /Applications" in script
    assert "hdiutil create" in script
    assert "Mi Fitness Bridge.app" in script


def test_release_workflow_publishes_installers_and_checksums():
    workflow = _read(".github/workflows/release.yml")

    assert "windows-x64-setup.exe" in workflow
    assert "linux-amd64.deb" in workflow
    assert "SHA256SUMS.txt" in workflow
    assert "signtool" in workflow
    assert "codesign --force --deep" in workflow
    assert "notarytool submit" in workflow
