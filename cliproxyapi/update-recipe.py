#!/usr/bin/env python3
"""Update cliproxyapi/recipe.yaml to the latest CLIProxyAPI release.

rattler-build's `bump-recipe` needs an authenticated GitHub API call and only
rewrites the version/URL, not the per-platform checksums. CLIProxyAPI ships a
`checksums.txt` next to its tarballs, so this script reads the latest release
tag plus that file and rewrites the version and both platform SHA256 values.

Run through pixi: `pixi run update`.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from pathlib import Path

RELEASES = "https://api.github.com/repos/router-for-me/CLIProxyAPI/releases/latest"
CHECKSUMS = "https://github.com/router-for-me/CLIProxyAPI/releases/download/v{version}/checksums.txt"
RECIPE = Path(__file__).with_name("recipe.yaml")

# conda platform -> (release artifact fragment, context variable suffix)
PLATFORMS = {
    "linux-64": ("linux_amd64", "linux_64"),
    "osx-arm64": ("darwin_aarch64", "osx_arm64"),
}


def fetch(url: str) -> str:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "Recipes"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode()


def parse_checksums(text: str) -> dict[str, str]:
    sums = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2:
            sums[parts[1]] = parts[0]
    return sums


def replace_var(text: str, name: str, value: str) -> str:
    pattern = rf"(?m)^  {re.escape(name)}: .*$"
    if not re.search(pattern, text):
        raise SystemExit(f"context variable {name!r} not found in {RECIPE}")
    return re.sub(pattern, f"  {name}: {value}", text, count=1)


def main() -> int:
    version = json.loads(fetch(RELEASES))["tag_name"].lstrip("v")
    sums = parse_checksums(fetch(CHECKSUMS.format(version=version)))

    text = RECIPE.read_text(encoding="utf-8")
    text = replace_var(text, "version", version)
    for artifact, suffix in PLATFORMS.values():
        name = f"CLIProxyAPI_{version}_{artifact}.tar.gz"
        if name not in sums:
            raise SystemExit(f"{name} missing from checksums.txt")
        text = replace_var(text, f"sha256_{suffix}", sums[name])

    if RECIPE.read_text(encoding="utf-8") == text:
        print(f"CLIProxyAPI {version} is already pinned in {RECIPE}")
    else:
        RECIPE.write_text(text, encoding="utf-8")
        print(f"updated {RECIPE} to CLIProxyAPI {version}")

    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as handle:
            handle.write(f"version={version}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
