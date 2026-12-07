"""One-command Northline reproduction; never contacts a remote service or publishes data."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from ml.northline.data import evaluate_cleaning_treatments, prepare
from ml.northline.report import generate
from ml.northline.service import DATA


def run(source: Path, epochs: int = 10):
    """Prepare data, train every model family and regenerate local evidence."""
    source = source.expanduser().resolve()
    if epochs < 1:
        raise ValueError("epochs must be at least 1")
    frame, quality, rejected = prepare(source)
    quality["causal_treatment_ablation"] = evaluate_cleaning_treatments(frame)
    DATA.mkdir(parents=True, exist_ok=True)
    frame.to_csv(DATA / "observations.csv", index=False)
    rejected.to_csv(DATA / "rejected.csv", index=False)
    (DATA / "quality.json").write_text(json.dumps(quality, indent=2) + "\n")
    # Run classical and PyTorch training in isolated processes to avoid dual-OpenMP locks.
    subprocess.run(
        [sys.executable, "-m", "ml.northline.train", "--data", str(DATA / "observations.csv")],
        check=True,
    )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "ml.northline.sequence",
            "--data",
            str(DATA / "observations.csv"),
            "--epochs",
            str(epochs),
        ],
        check=True,
    )
    generate()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=10)
    args = parser.parse_args()
    run(args.source, args.epochs)


if __name__ == "__main__":
    main()
