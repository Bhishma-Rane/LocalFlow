"""macOS configuration bridge re-exporting shared.core_config."""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from shared.core_config import *  # noqa: F401, F403, E402
