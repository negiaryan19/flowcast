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
