"""Universal cross-platform launcher for LocalFlow (macOS, Windows, Linux)."""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent


def resolve_platform_entrypoint(platform_name: str | None = None) -> Path:
    """Return the main.py path corresponding to the host operating system."""
    plat = (platform_name or sys.platform).lower()
    if plat == "darwin":
        return REPO_ROOT / "macos" / "main.py"
    if plat.startswith("win"):
        return REPO_ROOT / "windows" / "main.py"
    if plat.startswith("linux"):
        return REPO_ROOT / "linux" / "main.py"
    raise RuntimeError(f"Unsupported operating system: {plat!r}")


def main() -> int:
    target = resolve_platform_entrypoint()
    target_dir = str(target.parent)
    root_dir = str(REPO_ROOT)
    for path in (root_dir, target_dir):
        if path not in sys.path:
            sys.path.insert(0, path)

    runpy.run_path(str(target), run_name="__main__")
    return 0


if __name__ == "__main__":
    sys.exit(main())
