from __future__ import annotations

import hashlib
import io
import tarfile
from pathlib import Path

import pytest

from scripts.install_model_bundle import EXPECTED_MEMBERS, install_bundle


def _bundle(path: Path, members: set[str] = EXPECTED_MEMBERS) -> str:
    with tarfile.open(path, "w:gz") as archive:
        for name in sorted(members):
            payload = f"verified:{name}".encode()
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_install_bundle_requires_exact_artifact_set(tmp_path: Path) -> None:
    archive = tmp_path / "models.tar.gz"
    digest = _bundle(archive)

    installed = install_bundle(archive.as_uri(), digest, tmp_path / "image")

    assert {path.relative_to(tmp_path / "image").as_posix() for path in installed} == (
        EXPECTED_MEMBERS
    )


def test_install_bundle_rejects_checksum_mismatch(tmp_path: Path) -> None:
    archive = tmp_path / "models.tar.gz"
    _bundle(archive)

    with pytest.raises(RuntimeError, match="checksum mismatch"):
        install_bundle(archive.as_uri(), "0" * 64, tmp_path / "image")


def test_install_bundle_rejects_unexpected_members(tmp_path: Path) -> None:
    archive = tmp_path / "models.tar.gz"
    digest = _bundle(archive, EXPECTED_MEMBERS | {"artifacts/accounts.sqlite3"})

    with pytest.raises(RuntimeError, match="unexpected=.*accounts.sqlite3"):
        install_bundle(archive.as_uri(), digest, tmp_path / "image")


def test_package_release_bundle_creates_deterministic_cqr_archive(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import json

    import joblib

    from ml.train import SUPPORTED_HORIZONS, UCI_MODEL_VERSION_PREFIX
    from scripts import package_release_bundle

    monkeypatch.setattr(package_release_bundle, "ROOT", tmp_path)
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "0.4.0"\n', encoding="utf-8")
    (tmp_path / "artifacts").mkdir()
    (tmp_path / "reports").mkdir()

    def art_path(h: int) -> Path:
        return tmp_path / "artifacts" / f"traffic_volume_{h}h.joblib"

    def rep_path(h: int) -> Path:
        name = "model_metrics.json" if h == 1 else f"model_metrics_{h}h.json"
        return tmp_path / "reports" / name

    for h in SUPPORTED_HORIZONS:
        cqr = {
            "80": {
                "level": 0.8,
                "lower_quantile": 0.1,
                "upper_quantile": 0.9,
                "quantile_adjustment": 1.0,
                "test_coverage": 84.0,
                "mean_width": 500.0,
            }
        }
        joblib.dump(
            {
                "model_version": f"{UCI_MODEL_VERSION_PREFIX}-h{h}",
                "champion": "random_forest",
                "horizon_hours": h,
                "trained_at": "2026-12-14T00:00:00+00:00",
                "quantile_models": {"0.5": object()},
                "cqr_intervals": cqr,
                "prediction_intervals": {},
                "cqr_subgroup_coverage": {},
            },
            art_path(h),
        )
        rep_path(h).write_text(json.dumps({"test": {"champion": {"mae": 135.0}}}))

    monkeypatch.setattr(package_release_bundle, "artifact_path", art_path)
    monkeypatch.setattr(package_release_bundle, "report_path", rep_path)

    m1 = package_release_bundle.build_uci_release_bundle(tmp_path / "out", verify_install=True)
    m2 = package_release_bundle.build_uci_release_bundle(tmp_path / "out", verify_install=False)
    assert m1["bundle_sha256"] == m2["bundle_sha256"]
    assert m1["interval_method"] == "cqr"
    assert m1["horizons"]["1"]["model_version"] == f"{UCI_MODEL_VERSION_PREFIX}-h1"
