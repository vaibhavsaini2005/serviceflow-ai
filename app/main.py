"""Convenience CLI entrypoints for ServiceFlow AI."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "dashboard"
    if cmd == "dashboard":
        subprocess.run(
            [sys.executable, "-m", "streamlit", "run", str(ROOT / "app" / "dashboard" / "dashboard.py")],
            check=True,
        )
    elif cmd == "api":
        subprocess.run(
            [sys.executable, "-m", "uvicorn", "app.api.main:app", "--reload", "--port", "8000"],
            check=True,
        )
    else:
        print("Usage: python -m app.main [dashboard|api]")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
