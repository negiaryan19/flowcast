"""Rebuild the local Northline dataset, models, evaluation and reports."""

import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        required=True,
        type=Path,
        help="Folder containing the three supplied Northline CSV files",
    )
    parser.add_argument(
        "--epochs",
        type=int,
        default=10,
        help="Maximum epochs for each sequence-model trial (default: 10)",
    )
    args = parser.parse_args()
    from ml.northline.pipeline import run

    run(args.source, args.epochs)


if __name__ == "__main__":
    main()
