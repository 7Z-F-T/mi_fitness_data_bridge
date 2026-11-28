"""Release-facing version strings must stay in sync."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "scripts" / f"{name}.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_repository_versions_match():
    module = _load_script("check_versions")
    versions = module.collect_versions()
    assert len(set(versions.values())) == 1


def test_tag_check_accepts_matching_v_prefix():
    module = _load_script("check_versions")
    versions = module.collect_versions()
    version = next(iter(versions.values()))
    assert module.main(["--tag", f"v{version}"]) == 0


def test_tag_check_rejects_mismatch():
    module = _load_script("check_versions")
    assert module.main(["--tag", "v0.0.0-does-not-exist"]) == 1


def test_normalize_tag():
    module = _load_script("check_versions")
    assert module.normalize_tag("v1.2.3") == "1.2.3"
    assert module.normalize_tag("1.2.3") == "1.2.3"
