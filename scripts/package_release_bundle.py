"""Package verified FlowCast UCI model artifacts into an immutable, deterministic tarball."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import subprocess
import tarfile
import tempfile
import tomllib
from pathlib import Path

import joblib

from ml.intervals import active_interval_calibration
from ml.train import SUPPORTED_HORIZONS, UCI_MODEL_VERSION_PREFIX, artifact_path, report_path

if __package__:
    from .install_model_bundle import install_bundle
else:
    from install_model_bundle import install_bundle

ROOT = Path(__file__).resolve().parents[1]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git_head() -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
        return out or None
    except Exception:
        return None


def _packaging_source() -> dict:
    """Identify the actual packaging source without claiming unknown training provenance."""
    tracked_sources = (
        "ml/train.py", "ml/data.py", "ml/intervals.py", "ml/forecast.py",
        "scripts/package_release_bundle.py", "requirements.txt", "pyproject.toml",
    )
    return {
        "commit": _git_head(),
        "files_sha256": {
            name: _sha256(ROOT / name) for name in tracked_sources if (ROOT / name).is_file()
        },
        "training_source_commit": None,
        "training_provenance_note": (
            "The input artifacts did not record a training commit. Packaging source hashes "
            "identify the verification code, not a proven training source revision."
        ),
    }


def build_uci_release_bundle(
    output_dir: Path,
    *,
    release_tag: str = f"models-v{UCI_MODEL_VERSION_PREFIX}",
    verify_install: bool = True,
) -> dict:
    """Create a deterministic tar.gz bundle + external provenance manifest for UCI horizons."""
    output_dir.mkdir(parents=True, exist_ok=True)
    archive_name = f"flowcast-{release_tag}.clean.tar.gz"
    archive_path = output_dir / archive_name

    horizon_entries: dict[str, dict] = {}
    member_paths: list[tuple[str, Path]] = []
    for horizon in SUPPORTED_HORIZONS:
        model_file = artifact_path(horizon)
        if not model_file.is_file():
            raise FileNotFoundError(f"Missing UCI artifact for horizon {horizon}: {model_file}")
        art = joblib.load(model_file)
        expected_version = f"{UCI_MODEL_VERSION_PREFIX}-h{horizon}"
        if art.get("model_version") != expected_version:
            raise ValueError(
                f"Horizon {horizon} model_version {art.get('model_version')} != {expected_version}"
            )
        active = active_interval_calibration(art)
        if active["method"] != "cqr":
            raise ValueError(f"Horizon {horizon} active interval method is {active['method']!r}")
        report_file = report_path(horizon)
        metrics_data = json.loads(report_file.read_text(encoding="utf-8"))
        horizon_entries[str(horizon)] = {
            "model_version": expected_version,
            "champion": art["champion"],
            "trained_at": art.get("trained_at"),
            "artifact_member": f"artifacts/traffic_volume_{horizon}h.joblib",
            "artifact_sha256": _sha256(model_file),
            "artifact_size_bytes": model_file.stat().st_size,
            "evaluation_report_sha256": _sha256(report_file),
            "interval_method": active["method"],
            "test_metrics": metrics_data.get("test", {}).get("champion", {}),
            "prediction_intervals": art.get("prediction_intervals", {}),
            "cqr_intervals": art.get("cqr_intervals", {}),
            "cqr_subgroup_coverage": art.get("cqr_subgroup_coverage", {}),
        }
        member_paths.append((f"artifacts/traffic_volume_{horizon}h.joblib", model_file))

    with (
        archive_path.open("wb") as raw_out,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw_out, mtime=0) as gz_out,
        tarfile.open(fileobj=gz_out, mode="w") as tar,
    ):
        for arcname, src in sorted(member_paths, key=lambda item: item[0]):
            info = tar.gettarinfo(str(src), arcname=arcname)
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            info.mode = 0o644
            info.mtime = 0
            with src.open("rb") as src_handle:
                tar.addfile(info, src_handle)

    bundle_sha = _sha256(archive_path)
    if verify_install:
        with tempfile.TemporaryDirectory(prefix="flowcast-verify-bundle-") as tmp_dir:
            installed = install_bundle(archive_path.resolve().as_uri(), bundle_sha, Path(tmp_dir))
            assert len(installed) == len(SUPPORTED_HORIZONS)
            for path in installed:
                loaded = joblib.load(path)
                horizon = int(loaded["horizon_hours"])
                assert loaded["model_version"] == f"{UCI_MODEL_VERSION_PREFIX}-h{horizon}"
                assert active_interval_calibration(loaded)["method"] == "cqr"

    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    source_meta_path = ROOT / "data" / "raw" / "source.json"
    source_meta = (
        json.loads(source_meta_path.read_text(encoding="utf-8"))
        if source_meta_path.is_file()
        else None
    )
    manifest = {
        "schema_version": 1,
        "release_tag": release_tag,
        "app_version": pyproject["project"]["version"],
        "source_commit": _git_head(),
        "packaging_source": _packaging_source(),
        "model_version_prefix": UCI_MODEL_VERSION_PREFIX,
        "interval_method": "cqr",
        "bundle_file": archive_name,
        "bundle_sha256": bundle_sha,
        "bundle_size_bytes": archive_path.stat().st_size,
        "uci_dataset": source_meta,
        "northline_scope": "excluded_from_public_bundle_local_or_authorized_handover_only",
        "horizons": horizon_entries,
    }
    manifest_path = output_dir / f"release-manifest-v{UCI_MODEL_VERSION_PREFIX}.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def build_northline_manifest(output_dir: Path) -> dict | None:
    """Record checksums/provenance for local Northline artifacts without copying binaries."""
    nl_root = ROOT / "artifacts" / "northline"
    if not nl_root.is_dir():
        return None
    horizons: dict[str, dict] = {}
    for horizon in (30, 60, 90, 120):
        h_dir = nl_root / f"h{horizon}"
        eval_file = h_dir / "evaluation.json"
        if not eval_file.is_file():
            continue
        eval_data = json.loads(eval_file.read_text(encoding="utf-8"))
        target_files = {
            p.stem: {
                "file": str(p.relative_to(ROOT)),
                "sha256": _sha256(p),
                "size_bytes": p.stat().st_size,
            }
            for p in sorted(h_dir.glob("*.joblib"))
        }
        seq_files = {
            p.stem: {
                "file": str(p.relative_to(ROOT)),
                "sha256": _sha256(p),
                "size_bytes": p.stat().st_size,
            }
            for p in sorted((h_dir / "sequences").glob("*.pt"))
        }
        horizons[str(horizon)] = {
            "version": eval_data.get("version"),
            "evaluation_sha256": _sha256(eval_file),
            "classical_artifacts": target_files,
            "sequence_checkpoints": seq_files,
        }
    quality_path = ROOT / "data" / "processed" / "northline" / "quality.json"
    manifest = {
        "schema_version": 1,
        "scope": "local_private_northline_provenance_manifest",
        "source_commit": _git_head(),
        "quality_file": (
            str(quality_path.relative_to(ROOT)) if quality_path.is_file() else None
        ),
        "horizons": horizons,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / "northline-manifest-v1.json"
    out_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "submission")
    parser.add_argument("--skip-verify", action="store_true")
    args = parser.parse_args()
    manifest = build_uci_release_bundle(args.output_dir, verify_install=not args.skip_verify)
    nl_manifest = build_northline_manifest(args.output_dir)
    print(
        json.dumps(
            {
                "bundle_file": manifest["bundle_file"],
                "bundle_sha256": manifest["bundle_sha256"],
                "horizons": sorted(manifest["horizons"]),
                "northline_manifest": bool(nl_manifest),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
