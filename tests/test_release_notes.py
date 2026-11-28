"""Release notes are extracted from CHANGELOG.md with the required notices."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANGELOG = """# Changelog

## [Unreleased]

- Next changes.

## [0.4.0] - 2026-11-20

- Added desktop packaging.

## [0.3.3] - 2026-09-29

- Older release.
"""


def _load_script():
    spec = importlib.util.spec_from_file_location(
        "release_notes", ROOT / "scripts" / "release_notes.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_extract_section_stops_at_next_heading():
    module = _load_script()
    section = module.extract_section(CHANGELOG, "0.4.0")
    assert section == "- Added desktop packaging."


def test_render_includes_unofficial_and_android_notice():
    module = _load_script()
    notes = module.render_release_notes(CHANGELOG, "0.4.0")
    assert notes is not None
    assert "非官方" in notes
    assert "Android" in notes
    assert "- Added desktop packaging." in notes


def test_missing_version_returns_none():
    module = _load_script()
    assert module.extract_section(CHANGELOG, "9.9.9") is None
    assert module.render_release_notes(CHANGELOG, "9.9.9") is None
