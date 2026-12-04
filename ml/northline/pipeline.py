"""One-command Northline reproduction; never contacts a remote service or publishes data."""

import argparse
import json
from pathlib import Path

from threadpoolctl import threadpool_limits

from ml.northline import HORIZONS_MINUTES
from ml.northline.data import prepare
from ml.northline.report import generate
from ml.northline.sequence import train_sequences
from ml.northline.service import ARTIFACTS, DATA
from ml.northline.train import train_horizon


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=8)
    args = parser.parse_args()
    frame, quality, rejected = prepare(args.source)
    DATA.mkdir(parents=True, exist_ok=True)
    frame.to_csv(DATA / "observations.csv", index=False)
    rejected.to_csv(DATA / "rejected.csv", index=False)
    (DATA / "quality.json").write_text(json.dumps(quality, indent=2) + "\n")
    with threadpool_limits(limits=2):
        for horizon in HORIZONS_MINUTES:
            train_horizon(frame, horizon, ARTIFACTS / f"h{horizon}")
            train_sequences(frame, horizon, ARTIFACTS / f"h{horizon}/sequences", args.epochs)
    generate()


if __name__ == "__main__":
    main()
