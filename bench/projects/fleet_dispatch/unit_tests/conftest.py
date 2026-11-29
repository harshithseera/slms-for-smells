import pytest

from fleetdispatch.fleet import Fleet


def job(job_id, weight_kg=100, **kw):
    return dict(job_id=job_id, customer="Acme", address="1 Main St", weight_kg=weight_kg, **kw)


@pytest.fixture
def fleet():
    f = Fleet()
    f.add_vehicle("V1", 500, 10)
    f.add_vehicle("V2", 1000, 8)
    f.add_driver("D1", "Ann")
    f.add_driver("D2", "Bob")
    f.add_route("R1", "north", 80)
    f.add_route("R2", "central", 40)
    return f
