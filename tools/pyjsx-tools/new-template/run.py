#!/usr/bin/env python3
"""Build and serve __NAME__ with the velopyjsx CLI."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = Path(os.environ.get("VELOPYJSX_PATH", HERE.parent / "VeloPyJSX")).resolve()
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
