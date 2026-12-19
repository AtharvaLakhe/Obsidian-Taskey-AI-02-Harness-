"""Find the same Microsoft Edge install for Taskey and its browsing profile."""
import os
from pathlib import Path


def edge_executable() -> Path:
    for folder in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        root = os.getenv(folder)
        if root:
            candidate = Path(root) / "Microsoft/Edge/Application/msedge.exe"
            if candidate.is_absolute() and candidate.is_file():
                return candidate
    raise OSError("Taskey needs Microsoft Edge. Install Edge and reopen Taskey.")
