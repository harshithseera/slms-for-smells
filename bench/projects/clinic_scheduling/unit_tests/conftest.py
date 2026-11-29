from datetime import datetime

import pytest

from clinic.service import Clinic

START = datetime(2025, 3, 10, 9, 0)


@pytest.fixture
def clinic():
    return Clinic()


@pytest.fixture
def setup(clinic):
    p = clinic.register_patient("Ann Lee", "ann@x.org", "555-0101", 1990)
    d = clinic.add_doctor("Rao", "cardiology", 100.0)
    s = clinic.add_slot(d, START)
    return clinic, p, d, s
