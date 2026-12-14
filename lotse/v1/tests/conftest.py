import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lotse import app as core  # noqa: E402
from lotse.config import Config  # noqa: E402


@pytest.fixture
def ctx(tmp_path):
    cfg = Config(demo=True, db_path=str(tmp_path / "t.db"), rules_path="gibt-es-nicht.yaml",
                 providers={"zusammenfassen": "aus", "loesung": "aus"})
    c = core.build(cfg)
    core.sync_once(c)
    return c
