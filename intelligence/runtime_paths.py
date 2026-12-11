"""Locate executable runtimes for native media and browser workers."""
import os
from pathlib import Path
import shutil


def node_binary():
    candidates = (shutil.which("node"),
                  Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node",
                  "/Applications/ChatGPT.app/Contents/Resources/node",
                  "/opt/homebrew/bin/node", "/usr/local/bin/node")
    return next((str(p) for p in candidates if p and Path(p).is_file() and os.access(p, os.X_OK)), None)
