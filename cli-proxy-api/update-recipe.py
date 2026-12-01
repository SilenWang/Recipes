#!/usr/bin/env python3
"""Update cli-proxy-api/recipe.yaml to an upstream CLIProxyAPI release.

rattler-build's `bump-recipe` cannot rewrite this recipe: `version` is a
quoted string and `source.sha256` is Jinja, and a single run only touches
one context variable, so the two platform checksums could never be right at
the same time. This script resolves the release tag from GitHub's
`/releases/latest` redirect (no API token, no rate-limited API call) and
reads each asset's SHA256 from the release's own checksums.txt, then
rewrites `version` and both `sha256_*` context variables in one pass.

Run through pixi: `pixi run update` or `pixi run update --version 8.1.11`.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import urllib.request
from pathlib import Path

REPO = "router-for-me/CLIProxyAPI"
RECIPE = Path(__file__).with_name("recipe.yaml")

# conda platform -> upstream asset, mirroring recipe.yaml's `asset` expression.
ASSETS = {
    "linux-64": "CLIProxyAPI_{version}_linux_amd64.tar.gz",
    "osx-arm64": "CLIProxyAPI_{version}_darwin_aarch64.tar.gz",
}
SHA_VARS = {"linux-64": "sha256_linux_64", "osx-arm64": "sha256_osx_arm64"}


def latest_version() -> str:
    """Read the latest non-prerelease tag without the GitHub API."""
    url = f"https://github.com/{REPO}/releases/latest"
    request = urllib.request.Request(url, method="HEAD")
    with urllib.request.urlopen(request, timeout=60) as response:
        final = response.geturl()
    match = re.search(r"/releases/tag/v?([^/]+)/?$", final)
    if match is None:
        raise SystemExit(f"no release tag in {final}")
    return match.group(1)


def parse_checksums(text: str) -> dict[str, str]:
    sums = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2:
            sums[parts[1].lstrip("*")] = parts[0].lower()
    return sums


def fetch_checksums(version: str) -> dict[str, str]:
    url = f"https://github.com/{REPO}/releases/download/v{version}/checksums.txt"
    with urllib.request.urlopen(url, timeout=60) as response:
        return parse_checksums(response.read().decode())


def replace_var(text: str, name: str, value: str) -> str:
    """Replace one `  name: value` context line, keeping its quoting style."""
    pattern = rf"(?m)^  {re.escape(name)}: (?P<value>\S.*)$"
    match = re.search(pattern, text)
    if match is None:
        raise SystemExit(f"context variable {name!r} not found in {RECIPE}")
    current = match.group("value")
    if len(current) > 1 and current[0] == current[-1] and current[0] in "\"'":
        value = f"{current[0]}{value}{current[0]}"
    return text.replace(match.group(0), f"  {name}: {value}", 1)


def self_check() -> int:
    sums = parse_checksums(
        "413014c2c65798a49ba4d2727c981da440fb856a8416ca92cd0a0b96aaa65af2"
        "  CLIProxyAPI_8.1.11_linux_amd64.tar.gz\n"
        "4994f1238622e926bc2434ae4491d5bcadc1153726bc389da638d915de7d6ae4"
        " *CLIProxyAPI_8.1.11_darwin_aarch64.tar.gz\n"
    )
    assert sums["CLIProxyAPI_8.1.11_linux_amd64.tar.gz"].startswith("413014")
    assert sums["CLIProxyAPI_8.1.11_darwin_aarch64.tar.gz"].startswith("4994f1")
    text = '  version: "1.0.0"\n  sha256_linux_64: abc\n'
    assert replace_var(text, "version", "2.0.0").splitlines()[0] == '  version: "2.0.0"'
    assert replace_var(text, "sha256_linux_64", "def").splitlines()[1] == "  sha256_linux_64: def"
    print("self-check OK")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--version", help="release tag to pin instead of the latest one")
    parser.add_argument("--self-check", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.self_check:
        return self_check()

    version = args.version or latest_version()
    sums = fetch_checksums(version)

    updates = {"version": version}
    for platform, asset_template in ASSETS.items():
        asset = asset_template.format(version=version)
        if asset not in sums:
            raise SystemExit(f"{asset} missing from checksums.txt for {version}")
        updates[SHA_VARS[platform]] = sums[asset]

    old = RECIPE.read_text(encoding="utf-8")
    new = old
    for name, value in updates.items():
        new = replace_var(new, name, value)

    if new == old:
        print(f"cli-proxy-api {version} is already pinned in {RECIPE}")
    else:
        RECIPE.write_text(new, encoding="utf-8")
        print(f"updated {RECIPE} to cli-proxy-api {version}")
        for platform, asset_template in ASSETS.items():
            print(f"  {platform}: {asset_template.format(version=version)} {updates[SHA_VARS[platform]]}")

    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as handle:
            handle.write(f"version={version}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
