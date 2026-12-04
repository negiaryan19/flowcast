"""Explicit, opt-in training controller for a trusted local workstation dashboard."""

import os
import subprocess
import sys
import threading
from pathlib import Path

from ml.northline.data import FILES
from ml.northline.service import ARTIFACTS, ROOT

_lock = threading.Lock()
_process = None


def status():
    with _lock:
        return {
            "configured": bool(os.getenv("FLOWCAST_LOCAL_TRAINING_SOURCE")),
            "running": _process is not None and _process.poll() is None,
            "exit_code": None if _process is None else _process.poll(),
        }


def start():
    """Only the owner-configured source path is used; no request-supplied shell command."""
    global _process
    with _lock:
        if _process is not None and _process.poll() is None:
            raise ValueError("A training run is already active")
        configured = os.getenv("FLOWCAST_LOCAL_TRAINING_SOURCE")
        if not configured:
            raise ValueError("Local training is disabled; configure the source directory first")
        source = Path(configured).resolve()
        if not all((source / name).is_file() for name in FILES):
            raise ValueError("Configured source directory must contain all three CSVs")
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
        with (ARTIFACTS / "training.log").open("w") as log:
            _process = subprocess.Popen(
                [sys.executable, "-m", "ml.northline.pipeline", "--source", str(source)],
                cwd=ROOT,
                stdout=log,
                stderr=subprocess.STDOUT,
                env={**os.environ, "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"},
            )
        return {"started": True}
