"""Keep recipe.yaml's wheel URLs and digests in sync with PyPI.

    pixi run update             # rewrite the context block from PyPI
    pixi run verify             # --check: exit non-zero if recipe.yaml drifted

consistent with the sibling recipes: nothing here is hand-copied from the
release page. Only `context:` is rewritten; the rest of the file is left alone.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

VERSION = "144.1"
RECIPE = Path(__file__).with_name("recipe.yaml")

# conda platform -> wheel platform tag
PLATFORMS = {
    "linux_64": "manylinux_2_28_x86_64",
    "osx_arm64": "macosx_11_0_arm64",
}
PYTHONS = ("3.12", "3.13", "3.14")


def wheels() -> dict[str, tuple[str, str]]:
    url = f"https://pypi.org/pypi/skia-python/{VERSION}/json"
    with urllib.request.urlopen(url, timeout=60) as response:
        data = json.load(response)
    found: dict[str, tuple[str, str]] = {}
    for entry in data["urls"]:
        name = entry["filename"]
        for conda_platform, wheel_tag in PLATFORMS.items():
            for python in PYTHONS:
                tag = f"cp{python.replace('.', '')}"
                if f"-{tag}-{tag}-" in name and wheel_tag in name:
                    key = f"{conda_platform}_{tag}"
                    found[key] = (entry["url"], entry["digests"]["sha256"])
    missing = [
        key
        for conda_platform in PLATFORMS
        for python in PYTHONS
        if (key := f"{conda_platform}_cp{python.replace('.', '')}") not in found
    ]
    if missing:
        raise SystemExit(f"skia-python {VERSION} has no wheel for: {missing}")
    return found


def render(found: dict[str, tuple[str, str]]) -> str:
    lines = ["context:", "  name: skia-python", f'  version: "{VERSION}"']
    for conda_platform, wheel_tag in PLATFORMS.items():
        for python in PYTHONS:
            tag = f"cp{python.replace('.', '')}"
            url, digest = found[f"{conda_platform}_{tag}"]
            # Jinja identifiers cannot contain `-` or `.`, hence `linux_64_py312`.
            lines.append(f"  whl_{conda_platform}_py{python.replace('.', '')}: {url}")
            lines.append(f"  sha_{conda_platform}_py{python.replace('.', '')}: {digest}")
    return "\n".join(lines) + "\n"


def main() -> int:
    check = "--check" in sys.argv[1:]
    text = RECIPE.read_text(encoding="utf-8")
    match = re.search(r"^context:\n(?:  .*\n)+", text, re.MULTILINE)
    if match is None:
        raise SystemExit("recipe.yaml: no context block")
    fresh = render(wheels())
    if fresh == match.group(0):
        print(f"skia-python {VERSION}: recipe.yaml matches PyPI")
        return 0
    if check:
        system = __import__("difflib").unified_diff(
            match.group(0).splitlines(True), fresh.splitlines(True), "recipe.yaml", "pypi"
        )
        sys.stdout.writelines(system)
        print("recipe.yaml drifted from PyPI; run `pixi run update`", file=sys.stderr)
        return 1
    RECIPE.write_text(text[: match.start()] + fresh + text[match.end():], encoding="utf-8")
    print(f"skia-python {VERSION}: recipe.yaml context rewritten from PyPI")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
