#!/usr/bin/env python3
"""Keep gitea-cli/recipe.yaml in sync with the upstream Gitea CLI Release.

Upstream publishes, next to every platform binary, both an ``.xz`` archive and
an ``.xz.sha256`` file.  This script is the only thing that writes the version
and the per-platform hashes into recipe.yaml, so they are never typed by hand:

    python update-recipe.py            # sync version + three sha256 values
    python update-recipe.py --verify   # download each .xz and check it against
                                       # the Release .xz.sha256 and the recipe

``--verify`` is also what CI runs per platform before building, so a build can
only happen when the checksum in the recipe matches the published archive.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.request
from pathlib import Path

RECIPE = Path(__file__).resolve().parent / "recipe.yaml"
API_LATEST = "https://gitea.com/api/v1/repos/gitea/cli/releases/latest"
DOWNLOAD = "https://gitea.com/gitea/cli/releases/download"

# pixi platform -> (upstream asset suffix, recipe context key for its sha256)
PLATFORMS = {
    "linux-64": ("linux-amd64", "sha256_linux_64"),
    "linux-aarch64": ("linux-arm64", "sha256_linux_aarch64"),
    "osx-arm64": ("darwin-arm64", "sha256_osx_arm64"),
}

CHECKSUM_LINE = re.compile(r"^(?P<sha256>[0-9a-f]{64})\s+(?P<name>\S+)$")


def fetch_bytes(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=180) as response:
        return response.read()


def latest_version() -> str:
    with urllib.request.urlopen(API_LATEST, timeout=60) as response:
        release = json.load(response)
    if release.get("draft") or release.get("prerelease"):
        raise SystemExit(f"latest release {release.get('tag_name')!r} is not stable")
    return release["tag_name"].removeprefix("v")


def asset_url(version: str, platform: str, suffix: str = "") -> str:
    asset = PLATFORMS[platform][0]
    return f"{DOWNLOAD}/v{version}/gitea-cli-{version}-{asset}{suffix}"


def release_sha256(version: str, platform: str) -> str:
    """Read the hash out of the Release's .xz.sha256 file for one platform."""
    asset = PLATFORMS[platform][0]
    url = asset_url(version, platform, ".xz.sha256")
    text = fetch_bytes(url).decode("utf-8").strip()
    match = CHECKSUM_LINE.match(text)
    if not match:
        raise SystemExit(f"unexpected checksum format in {url}: {text!r}")

    expected_name = f"gitea-cli-{version}-{asset}.xz"
    if match["name"] != expected_name:
        raise SystemExit(f"{url} names {match['name']!r}, expected {expected_name!r}")
    return match["sha256"]


def download_sha256(version: str, platform: str) -> str:
    """Stream the .xz asset and hash it without keeping it on disk."""
    digest = hashlib.sha256()
    with urllib.request.urlopen(asset_url(version, platform, ".xz"), timeout=600) as response:
        for chunk in iter(lambda: response.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def recipe_version() -> str:
    match = re.search(r"(?m)^  version: (\S+)$", RECIPE.read_text(encoding="utf-8"))
    if not match:
        raise SystemExit("recipe.yaml has no top-level 'version:' line")
    return match.group(1)


def recipe_hashes() -> dict[str, str]:
    """The per-platform sha256 values currently recorded in recipe.yaml."""
    recipe = RECIPE.read_text(encoding="utf-8")
    hashes = {}
    for platform, (_, key) in PLATFORMS.items():
        match = re.search(rf"(?m)^  {key}: ([0-9a-f]{{64}})$", recipe)
        if not match:
            raise SystemExit(f"recipe.yaml has no '{key}' line; run update first")
        hashes[platform] = match.group(1)
    return hashes


def update() -> int:
    version = latest_version()
    hashes = {platform: release_sha256(version, platform) for platform in PLATFORMS}

    recipe = RECIPE.read_text(encoding="utf-8")
    updated, count = re.subn(r"(?m)^  version: \S+$", f"  version: {version}", recipe, count=1)
    if count != 1:
        raise SystemExit("recipe.yaml must contain exactly one 'version:' line")

    for platform, (_, key) in PLATFORMS.items():
        updated, count = re.subn(
            rf"(?m)^  {key}: [0-9a-f]*$", f"  {key}: {hashes[platform]}", updated
        )
        if count != 1:
            raise SystemExit(f"recipe.yaml must contain exactly one '{key}' line")
        print(f"{platform}: {hashes[platform]}")

    if updated == recipe:
        print(f"recipe already at {version}")
    else:
        RECIPE.write_text(updated, encoding="utf-8")
        print(f"updated recipe to {version}")
    return 0


def verify(platforms: list[str]) -> int:
    version = recipe_version()
    recorded = recipe_hashes()

    failures = []
    for platform in platforms:
        asset = PLATFORMS[platform][0]
        try:
            published = release_sha256(version, platform)
            if published != recorded[platform]:
                raise SystemExit(
                    f"recipe sha256 {recorded[platform]} != Release .xz.sha256 {published}"
                )
            actual = download_sha256(version, platform)
            if actual != published:
                raise SystemExit(f"downloaded .xz {actual} != Release .xz.sha256 {published}")
            print(f"{platform}: ok  {asset}.xz  sha256={actual}")
        except Exception as exc:  # noqa: BLE001 - report every platform, then fail
            failures.append(platform)
            print(f"{platform}: FAIL  {exc}", file=sys.stderr)

    if failures:
        print(f"checksum verification failed for: {', '.join(failures)}", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify",
        action="store_true",
        help="check the .xz archives against the Release checksums instead of updating",
    )
    parser.add_argument(
        "--platform",
        default="all",
        choices=[*PLATFORMS, "all"],
        help="platform to verify (default: all)",
    )
    args = parser.parse_args()

    if args.verify:
        platforms = list(PLATFORMS) if args.platform == "all" else [args.platform]
        return verify(platforms)
    return update()


if __name__ == "__main__":
    sys.exit(main())
