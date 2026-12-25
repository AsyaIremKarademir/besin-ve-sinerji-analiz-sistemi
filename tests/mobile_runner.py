from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from besin_sinerji.config import PROJECT_ROOT

RUNNER = PROJECT_ROOT / "mobil" / "test" / "run.mjs"


def phone(calls: list[list]) -> list[dict]:
    if shutil.which("node") is None:
        pytest.skip("Node.js kurulu değil")
    result = subprocess.run(
        ["node", "--no-warnings", str(RUNNER)],
        input=json.dumps(calls).encode(),
        capture_output=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    return json.loads(result.stdout)
