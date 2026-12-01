"""Save a repeatable file check separately from a published design review."""

import json
from pathlib import Path


def write_report(root: Path, filename: str, report: dict) -> None:
    directory = root / ".codex-build" / "verification"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / filename
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
