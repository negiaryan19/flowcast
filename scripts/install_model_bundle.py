"""Install a checksum-pinned FlowCast model bundle during container builds."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import tarfile
import tempfile
import urllib.request
from pathlib import Path, PurePosixPath

SUPPORTED_HORIZONS = (1, 3, 6, 12, 24)
EXPECTED_MEMBERS = {
    f"artifacts/traffic_volume_{horizon}h.joblib" for horizon in SUPPORTED_HORIZONS
}


def _download(url: str, destination: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "FlowCast-container-build"})
    with urllib.request.urlopen(request, timeout=180) as response, destination.open("wb") as out:
        shutil.copyfileobj(response, out)


def install_bundle(url: str, expected_sha256: str, destination: Path) -> list[Path]:
    """Download, verify, and extract exactly the five supported model artifacts."""
    if len(expected_sha256) != 64 or any(c not in "0123456789abcdef" for c in expected_sha256):
        raise ValueError("Expected SHA-256 must be a 64-character lowercase hexadecimal digest.")

    destination = destination.resolve()
    artifact_dir = destination / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="flowcast-models-") as temp_dir:
        archive = Path(temp_dir) / "models.tar.gz"
        _download(url, archive)
        actual_sha256 = hashlib.sha256(archive.read_bytes()).hexdigest()
        if actual_sha256 != expected_sha256:
            raise RuntimeError(
                f"Model bundle checksum mismatch: expected {expected_sha256}, got {actual_sha256}."
            )

        with tarfile.open(archive, "r:gz") as bundle:
            files = [member for member in bundle.getmembers() if member.isfile()]
            names = {str(PurePosixPath(member.name)) for member in files}
            if names != EXPECTED_MEMBERS:
                missing = sorted(EXPECTED_MEMBERS - names)
                unexpected = sorted(names - EXPECTED_MEMBERS)
                raise RuntimeError(
                    f"Model bundle members are invalid; missing={missing}, unexpected={unexpected}."
                )

            installed: list[Path] = []
            for member in files:
                source = bundle.extractfile(member)
                if source is None:
                    raise RuntimeError(f"Unable to read model artifact {member.name}.")
                target = destination / PurePosixPath(member.name)
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("wb") as output:
                    shutil.copyfileobj(source, output)
                installed.append(target)

    return sorted(installed)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    installed = install_bundle(args.url, args.sha256, args.destination)
    print(f"Installed {len(installed)} verified FlowCast model artifacts.")


if __name__ == "__main__":
    main()
