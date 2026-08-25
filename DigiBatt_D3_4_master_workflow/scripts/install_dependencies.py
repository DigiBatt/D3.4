#!/usr/bin/env python3
"""Clone and install pinned BDAT and COLD revisions for DigiBatt D3.4.

This script never runs git add, git commit, or git push.
It uses separate dependency clones and disables their push URLs.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any


def run(command: list[str], *, cwd: Path | None = None) -> None:
    print("+ " + " ".join(command), flush=True)
    subprocess.run(command, cwd=cwd, check=True)


def capture(command: list[str], *, cwd: Path | None = None) -> str:
    return subprocess.check_output(
        command,
        cwd=cwd,
        text=True,
    ).strip()


def install_one(
    name: str,
    config: dict[str, Any],
    source_root: Path,
) -> None:
    repository = str(config["repository"])
    commit = str(config["commit"])
    destination = (source_root / name).resolve()

    if destination.exists() and not (destination / ".git").is_dir():
        raise RuntimeError(
            f"{destination} exists but is not a Git clone"
        )

    if not destination.exists():
        run(["git", "clone", repository, str(destination)])

    run(
        ["git", "remote", "set-url", "origin", repository],
        cwd=destination,
    )
    run(
        ["git", "remote", "set-url", "--push", "origin", "DISABLED"],
        cwd=destination,
    )
    run(
        ["git", "fetch", "--all", "--tags", "--prune"],
        cwd=destination,
    )
    run(["git", "reset", "--hard"], cwd=destination)
    run(["git", "clean", "-fdx"], cwd=destination)
    run(["git", "checkout", "--detach", commit], cwd=destination)

    actual_commit = capture(
        ["git", "rev-parse", "HEAD"],
        cwd=destination,
    )
    if actual_commit != commit:
        raise RuntimeError(
            f"{name}: expected commit {commit}, got {actual_commit}"
        )

    if shutil.which("uv"):
        run(["uv", "pip", "install", "-e", str(destination)])
    else:
        run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "-e",
                str(destination),
            ]
        )

    push_url = capture(
        ["git", "remote", "get-url", "--push", "origin"],
        cwd=destination,
    )
    if push_url != "DISABLED":
        raise RuntimeError(
            f"{name}: push protection was not installed"
        )

    print(
        f"{name}: installed clean upstream commit {actual_commit}"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--lock",
        type=Path,
        default=Path("dependencies/dependencies.lock.toml"),
    )
    parser.add_argument(
        "--source-root",
        type=Path,
        default=(
            Path.home()
            / "Developer"
            / "DigiBatt_D3_4_dependencies"
        ),
    )
    args = parser.parse_args()

    repository_root = Path(__file__).resolve().parents[1]

    if args.lock.is_absolute():
        lock_path = args.lock
    else:
        lock_path = repository_root / args.lock

    with lock_path.open("rb") as stream:
        lock = tomllib.load(stream)

    args.source_root = args.source_root.resolve()
    args.source_root.mkdir(parents=True, exist_ok=True)

    for name in ("bdat", "cold"):
        install_one(
            name,
            lock[name],
            args.source_root,
        )

    if shutil.which("uv"):
        run(["uv", "pip", "check"])
    else:
        run([sys.executable, "-m", "pip", "check"])

    run(
        [
            sys.executable,
            "-c",
            (
                "import bdat, cold; "
                "print('BDAT', bdat.get_version(), bdat.__file__); "
                "print('COLD', cold.__version__, cold.__file__)"
            ),
        ]
    )

    print("Clean pinned dependencies installed successfully.")
    print("No commit or push command was executed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
