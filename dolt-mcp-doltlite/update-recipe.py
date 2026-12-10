#!/usr/bin/env python3
"""Keep dolt-mcp-doltlite/recipe.yaml in sync with the upstream GitHub Release.

GitHub exposes a sha256 digest for every release asset, and that digest is the
only source of truth here: this script is what writes the version and the
per-platform hashes into recipe.yaml, so they are never typed by hand.

    python update-recipe.py            # sync version + both sha256 values
    python update-recipe.py --verify   # download each asset and check it against
                                       # the Release digest and the recipe
    python update-recipe.py --version  # print the latest upstream version

``--verify`` is also what CI runs per platform before building, so a build can
only happen when the checksum in the recipe matches the published archive.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

RECIPE = Path(__file__).resolve().parent / "recipe.yaml"
API = "https://api.github.com/repos/dolthub/dolt-mcp"
DOWNLOAD = "https://github.com/dolthub/dolt-mcp/releases/download"

# pixi platform -> (upstream asset suffix, recipe context key for its sha256)
# doltlite 变体是单独的资产：dolt-mcp-server-doltlite-<os>-<arch>.tar.gz
PLATFORMS = {
    "linux-64": ("doltlite-linux-amd64", "sha256_linux_64"),
    "osx-arm64": ("doltlite-darwin-arm64", "sha256_osx_arm64"),
}


def fetch_bytes(url: str) -> bytes:
    # Unauthenticated api.github.com is rate limited to 60 requests/hour per IP,
    # which GitHub-hosted runners share. CI passes a token.
    headers = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=180) as response:
        return response.read()


def release(version: str | None = None) -> dict:
    url = f"{API}/releases/tags/v{version}" if version else f"{API}/releases/latest"
    data = json.loads(fetch_bytes(url))
    if not version and (data.get("draft") or data.get("prerelease")):
        raise SystemExit(f"latest release {data.get('tag_name')!r} is not stable")
    return data


def asset_name(version: str, platform: str) -> str:
    return f"dolt-mcp-server-{PLATFORMS[platform][0]}.tar.gz"


def release_sha256(version: str, platform: str) -> str:
    """The sha256 GitHub records for one release asset."""
    name = asset_name(version, platform)
    for asset in release(version)["assets"]:
        if asset["name"] == name:
            digest = asset.get("digest") or ""
            if not digest.startswith("sha256:"):
                raise SystemExit(f"Release asset {name!r} has no sha256 digest")
            return digest.removeprefix("sha256:")
    raise SystemExit(f"Release v{version} has no asset named {name!r}")


def download_sha256(version: str, platform: str) -> str:
    """Stream the asset and hash it without keeping it on disk."""
    digest = hashlib.sha256()
    url = f"{DOWNLOAD}/v{version}/{asset_name(version, platform)}"
    with urllib.request.urlopen(url, timeout=600) as response:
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
    text = RECIPE.read_text(encoding="utf-8")
    hashes = {}
    for platform, (_, key) in PLATFORMS.items():
        match = re.search(rf"(?m)^  {key}: ([0-9a-f]{{64}})$", text)
        if not match:
            raise SystemExit(f"recipe.yaml has no '{key}' line; run update first")
        hashes[platform] = match.group(1)
    return hashes


def update() -> int:
    version = release()["tag_name"].removeprefix("v")
    hashes = {platform: release_sha256(version, platform) for platform in PLATFORMS}

    text = RECIPE.read_text(encoding="utf-8")
    updated, count = re.subn(r"(?m)^  version: \S+$", f"  version: {version}", text, count=1)
    if count != 1:
        raise SystemExit("recipe.yaml must contain exactly one 'version:' line")

    for platform, (_, key) in PLATFORMS.items():
        updated, count = re.subn(
            rf"(?m)^  {key}: [0-9a-f]*$", f"  {key}: {hashes[platform]}", updated
        )
        if count != 1:
            raise SystemExit(f"recipe.yaml must contain exactly one '{key}' line")
        print(f"{platform}: {hashes[platform]}")

    if updated == text:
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
        try:
            published = release_sha256(version, platform)
            if published != recorded[platform]:
                raise SystemExit(
                    f"recipe sha256 {recorded[platform]} != Release digest {published}"
                )
            actual = download_sha256(version, platform)
            if actual != published:
                raise SystemExit(f"downloaded asset {actual} != Release digest {published}")
            print(f"{platform}: ok  {asset_name(version, platform)}  sha256={actual}")
        except Exception as exc:  # noqa: BLE001 - report every platform, then fail
            failures.append(platform)
            print(f"{platform}: FAIL  {exc}", file=sys.stderr)

    if failures:
        print(f"checksum verification failed for: {', '.join(failures)}", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--verify",
        action="store_true",
        help="check the release assets against the Release digests instead of updating",
    )
    group.add_argument(
        "--version",
        action="store_true",
        help="print the latest upstream version and exit",
    )
    parser.add_argument(
        "--platform",
        default="all",
        choices=[*PLATFORMS, "all"],
        help="platform to verify (default: all)",
    )
    args = parser.parse_args()

    if args.version:
        print(release()["tag_name"].removeprefix("v"))
        return 0
    if args.verify:
        platforms = list(PLATFORMS) if args.platform == "all" else [args.platform]
        return verify(platforms)
    return update()


if __name__ == "__main__":
    sys.exit(main())
