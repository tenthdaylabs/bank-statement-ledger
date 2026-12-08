import json
from pathlib import Path

import pytest

from bankledger.store import SAMPLES


@pytest.fixture(scope="session")
def truth():
    return json.loads((SAMPLES / "truth.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def samples():
    return SAMPLES

