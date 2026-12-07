from pathlib import Path

import yaml


def test_render_uses_readiness_health_check() -> None:
    manifest = yaml.safe_load(Path("render.yaml").read_text(encoding="utf-8"))
    service = next(item for item in manifest["services"] if item["name"] == "flowcast-api")
    assert service["healthCheckPath"] == "/health/ready"
