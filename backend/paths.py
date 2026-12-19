"""Per-user files are independent of the installed program and its updates."""
import os
import sys
from pathlib import Path

DESKTOP = getattr(sys, "frozen", False)
ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ["LOCALAPPDATA"]) / "Taskey" if DESKTOP else ROOT
CACHE = DATA / ".cache"
