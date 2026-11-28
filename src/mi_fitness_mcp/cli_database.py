"""Non-interactive database path commands.

The Windows installer uses ``database set --path ... --if-missing`` after
copying files. Running through the application itself (instead of hard-coding
platformdirs paths in the installer) keeps the config location correct across
platformdirs versions and preserves any existing configuration on upgrade.
"""

from __future__ import annotations

import sys

from mi_fitness_mcp.config import get_config_path, load_config, save_config
from mi_fitness_mcp.database_paths import normalize_database_path
from mi_fitness_mcp.storage import Database


def run_database(args) -> int:
    command = getattr(args, "database_command", None)
    if command == "set":
        return _set_database(args)
    if command == "status":
        return _database_status()
    print("ERROR: missing database subcommand", file=sys.stderr)
    return 2


def _set_database(args) -> int:
    try:
        path = normalize_database_path(args.path)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    config_path = get_config_path()
    if getattr(args, "if_missing", False) and config_path.exists():
        print("config already exists; keeping the current database path")
        return 0

    try:
        config = load_config()
        config.database_path = path
        save_config(config)
        if getattr(args, "initialize", False):
            Database(path)
    except Exception as exc:
        # Do not print a traceback from the installer's hidden Run entry.
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    print(f"database_path={path}")
    return 0


def _database_status() -> int:
    config_path = get_config_path()
    config = load_config()
    path = config.database_path
    print(f"config={config_path}")
    print(f"database_path={path}")
    print(f"exists={path.expanduser().is_file()}")
    return 0
