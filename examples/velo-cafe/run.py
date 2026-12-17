#!/usr/bin/env python3
"""Build and serve velo-cafe with the velopyjsx CLI."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _repo_root() -> Path:
    configured = os.environ.get("VELOPYJSX_PATH")
    if configured:
        return Path(configured).resolve()
    candidates = [HERE.parent / "VeloPyJSX"]
    if len(HERE.parents) > 1:
        candidates.append(HERE.parents[1])
    for candidate in candidates:
        if (candidate / "tools" / "pyjsx-tools" / "Cargo.toml").is_file():
            return candidate.resolve()
    return candidates[0].resolve()


REPO = _repo_root()
TOOLS = REPO / "tools" / "pyjsx-tools" / "Cargo.toml"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--no-serve",
        action="store_true",
        help="build the WASM bundle only, do not start the dev server",
    )
    parser.add_argument(
        "--out",
        default=str(HERE / "target" / "viewer"),
        help="generated viewer directory",
    )
    args = parser.parse_args()

    command = "build" if args.no_serve else "dev"
    subprocess.run(
        [
            "cargo",
            "run",
            "--quiet",
            "--manifest-path",
            str(TOOLS),
            "--bin",
            "velopyjsx",
            "--",
            command,
            str(HERE / "app.px"),
            "--python",
            sys.executable,
            "--out",
            args.out,
        ],
        check=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
