"""Frozen entry point.

Double-clicking the packaged executable (no arguments) starts desktop mode.
Explicit commands keep the normal CLI behavior, so `serve`, `sync`, `export`
and `coach` remain available from the same binary.
"""

import sys

from mi_fitness_mcp.main import main

if __name__ == "__main__":
    main(["desktop"] if len(sys.argv) == 1 else None)
