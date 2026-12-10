import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from logtool import load_config  # noqa: E402
from logtool.ingest import list_logs  # noqa: E402


@pytest.fixture(scope="session")
def cfg():
    return load_config()


@pytest.fixture(scope="session")
def result(cfg):
    from logtool import pipeline
    return pipeline.run(list_logs(ROOT / "sample_data"), cfg)
