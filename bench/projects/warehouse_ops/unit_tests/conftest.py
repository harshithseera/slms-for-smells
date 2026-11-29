import pytest

from warehouse.api import Warehouse


@pytest.fixture
def wh():
    w = Warehouse()
    w.receive("BOLT", 30, "B-02")
    w.receive("BOLT", 10, "A-01")
    w.receive("NUT", 20, "A-02")
    w.receive("DRILL", 4, "C-01")
    w.set_weight("DRILL", 3.0)
    return w
