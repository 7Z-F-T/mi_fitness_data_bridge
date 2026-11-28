"""Extract a CHANGELOG section for the GitHub Release body.

The release workflow calls this after checking that the tag matches the
packaged version. Release notes always repeat the unofficial/experimental and
Android caveats.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

NOTICE = """> **非官方 / 实验性 / Unofficial & experimental.** 本项目与小米无关联，也不受其认可或支持。
> 本版本不提供 Android 客户端；桌面端只监听本机回环地址，不含遥测、托管服务或公网部署。
>
> Verify downloads with `SHA256SUMS.txt`. Windows and macOS artifacts are
> Authenticode/Developer ID signed and notarized when the release signing
> secrets are configured; otherwise they are unsigned. Linux artifacts are
> unsigned. See the packaging documentation before installing.
"""


def extract_section(changelog: str, version: str) -> str | None:
    """Return the body of ``## [version]`` (without the heading)."""
    pattern = re.compile(
        rf"^## \[{re.escape(version)}\](?: - [^\n]*)?\s*$", re.MULTILINE
    )
    match = pattern.search(changelog)
    if match is None:
        return None
    start = match.end()
    next_heading = re.search(r"^## ", changelog[start:], re.MULTILINE)
    end = start + next_heading.start() if next_heading else len(changelog)
    body = changelog[start:end].strip()
    return body or None


def render_release_notes(changelog: str, version: str) -> str | None:
    section = extract_section(changelog, version)
    if section is None:
        return None
    return f"{NOTICE}\n{section}\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="version without the v prefix")
    parser.add_argument(
        "--changelog",
        type=Path,
        default=ROOT / "CHANGELOG.md",
        help="CHANGELOG.md path",
    )
    parser.add_argument("--output", type=Path, help="write notes to this file")
    args = parser.parse_args(argv)

    changelog = args.changelog.read_text(encoding="utf-8")
    notes = render_release_notes(changelog, args.version)
    if notes is None:
        print(
            f"ERROR: CHANGELOG.md has no [{args.version}] section",
            file=sys.stderr,
        )
        return 1
    if args.output is not None:
        args.output.write_text(notes, encoding="utf-8")
        print(f"wrote {args.output}")
    else:
        print(notes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
