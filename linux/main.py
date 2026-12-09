"""Linux entry point for LocalFlow."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

_LINUX_DIR = str(Path(__file__).resolve().parent)
_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
for _p in (_REPO_ROOT, _LINUX_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import system_io  # noqa: E402
from shared.desktop_app import DesktopLocalFlowApp  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)


def main() -> int:
    return DesktopLocalFlowApp(system_io).run()


if __name__ == "__main__":
    sys.exit(main())
