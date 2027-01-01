"""Where the history is read from and where the pages are written."""
import os
from pathlib import Path

CODE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
OUT = Path(os.environ.get("CLAUDE_USAGE_DIR") or Path.home() / "claude-usage")
OUT.mkdir(parents=True, exist_ok=True)
