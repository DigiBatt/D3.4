#!/usr/bin/env python3
"""Review dependency patch scope before patches are committed or applied.

This script does not modify any Git repository.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

PROTECTED_PREFIXES = (
    ".github/",
    "docs/assets/",
    "docs/scripts/output/",
    "examples/",
    "altair/",
    "sphinx/images/",
)
PROTECTED_NAMES = {"LICENSE", "NOTICE"}
BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg",
    ".parquet", ".ipynb", ".html", ".js",
}
PATCH_PATH_RE = re.compile(r"^\+\+\+ b/(.+)$")


def patch_paths(path: Path) -> list[str]:
    result: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = PATCH_PATH_RE.match(line)
        if match:
            value = match.group(1)
            if value != "/dev/null" and value not in result:
                result.append(value)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("patches", nargs="+", type=Path)
    parser.add_argument("--allow-large", action="store_true")
    args = parser.parse_args()

    failed = False
    for patch in args.patches:
        print(f"\n=== {patch} ===")
        if not patch.is_file():
            print("ERROR: patch does not exist")
            failed = True
            continue

        paths = patch_paths(patch)
        print(f"Files referenced: {len(paths)}")
        protected = []
        binary_like = []

        for value in paths:
            print(f"  {value}")
            name = Path(value).name
            suffix = Path(value).suffix.lower()
            if name in PROTECTED_NAMES or value.startswith(PROTECTED_PREFIXES):
                protected.append(value)
            if suffix in BINARY_SUFFIXES:
                binary_like.append(value)

        if len(paths) > 50 and not args.allow_large:
            print("\nERROR: patch touches more than 50 files.")
            failed = True

        if protected:
            print("\nREVIEW REQUIRED: protected or usually unrelated paths:")
            for value in protected:
                print(f"  {value}")
            failed = True

        if binary_like:
            print("\nREVIEW REQUIRED: binary/generated-looking files:")
            for value in binary_like:
                print(f"  {value}")
            failed = True

    if failed:
        print("\nPatch review failed. Do not commit or apply these patches yet.")
        return 1

    print("\nPatch review passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
