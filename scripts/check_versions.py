"""Check that release version strings are consistent across the repository.

Used locally and by the release workflow. The optional ``--tag`` argument also
verifies that the pushed Git tag matches the packaged version.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_VERSION_RE = re.compile(r'^__version__\s*=\s*"([^"]+)"\s*$', re.MULTILINE)


def collect_versions(root: Path | None = None) -> dict[str, str]:
    """Return the version declared by each release-facing file."""
    base = root or ROOT
    pyproject = tomllib.loads(
        (base / "pyproject.toml").read_text(encoding="utf-8")
    )
    init_text = (base / "src" / "mi_fitness_mcp" / "__init__.py").read_text(
        encoding="utf-8"
    )
    init_match = _VERSION_RE.search(init_text)
    if init_match is None:
        raise ValueError("__version__ not found in src/mi_fitness_mcp/__init__.py")
    frontend = json.loads(
        (base / "frontend" / "package.json").read_text(encoding="utf-8")
    )
    server = json.loads((base / "server.json").read_text(encoding="utf-8"))
    return {
        "pyproject.toml": str(pyproject["project"]["version"]),
        "src/mi_fitness_mcp/__init__.py": init_match.group(1),
        "frontend/package.json": str(frontend["version"]),
        "server.json": str(server["version"]),
    }


def normalize_tag(tag: str) -> str:
    return tag[1:] if tag.startswith("v") else tag


def check_versions(
    root: Path | None = None, tag: str | None = None
) -> tuple[bool, dict[str, str]]:
    versions = collect_versions(root)
    ok = len(set(versions.values())) == 1
    if tag is not None:
        expected = normalize_tag(tag)
        if any(version != expected for version in versions.values()):
            ok = False
    return ok, versions


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root")
    parser.add_argument("--tag", help="Git tag to compare, for example v0.4.0")
    args = parser.parse_args(argv)

    versions = collect_versions(args.root)
    for name, version in versions.items():
        print(f"{name}: {version}")

    ok = len(set(versions.values())) == 1
    if not ok:
        print("ERROR: version strings are inconsistent", file=sys.stderr)

    if args.tag:
        expected = normalize_tag(args.tag)
        print(f"tag: {args.tag} -> {expected}")
        if any(version != expected for version in versions.values()):
            print(
                f"ERROR: tag does not match the packaged version (expected {expected})",
                file=sys.stderr,
            )
            ok = False

    if not ok:
        return 1
    print("OK: version strings match")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
