from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fake_xbox import FakeXbox


@pytest.fixture
def fake_xbox():
    xbox = FakeXbox()
    yield xbox
    xbox.close()
