import pytest

from fleetdispatch.errors import FleetError, NotFound, Unavailable
from fleetdispatch.fleet import Fleet

from conftest import job


def test_error_hierarchy():
    assert issubclass(NotFound, FleetError) and issubclass(Unavailable, FleetError)


def test_add_jobs_created_and_rejected(fleet):
    rows = [job("J1"), job("J2", weight_kg=0), job("J3", priority=5), {"customer": "x"}, job("J1"), job("J4")]
    assert fleet.add_jobs(rows) == {"created": ["J1", "J4"], "rejected": ["J2", "J3", None, "J1"]}
    assert fleet.status("job", "J1") == "pending"


def test_registration_errors(fleet):
    with pytest.raises(FleetError):
        fleet.add_vehicle("V1", 100, 5)
    with pytest.raises(FleetError):
        fleet.add_driver("D1", "Again")
    with pytest.raises(ValueError):
        fleet.add_route("R9", "south", 0)


def test_defaults_use_central_zone_and_smallest_vehicle(fleet):
    fleet.add_jobs([job("J1", weight_kg=400)])
    assert fleet.assign_all() == ["J1"]
    assert (fleet.status("job", "J1"), fleet.status("vehicle", "V1"), fleet.status("vehicle", "V2")) == (
        "assigned", "assigned", "available")
    assert fleet.status("driver", "D1") == "busy" and fleet.status("driver", "D2") == "free"


def test_heavy_job_needs_larger_vehicle(fleet):
    fleet.add_jobs([job("J1", weight_kg=800)])
    fleet.assign_all()
    assert fleet.status("vehicle", "V2") == "assigned" and fleet.status("vehicle", "V1") == "available"


def test_priority_then_deadline_then_id_order(fleet):
    fleet.add_vehicle("V3", 500, 10)
    fleet.add_driver("D3", "Cy")
    fleet.add_jobs([job("A", priority=2, deadline_hour=12), job("B", priority=2, deadline_hour=9),
                    job("C", priority=1, deadline_hour=20)])
    assert fleet.assign_all() == ["C", "B", "A"]


def test_job_stays_pending_without_capacity(fleet):
    fleet.add_jobs([job("J1", weight_kg=5000), job("J2", zone="mars")])
    assert fleet.assign_all() == []
    assert fleet.status("job", "J1") == "pending" and fleet.status("job", "J2") == "pending"


def test_equal_vehicles_tie_by_id():
    f = Fleet()
    f.add_vehicle("VB", 500, 10)
    f.add_vehicle("VA", 500, 10)
    f.add_driver("D1", "Ann")
    f.add_route("R", "central", 10)
    f.add_jobs([job("J1")])
    f.assign_all()
    assert f.status("vehicle", "VA") == "assigned" and f.status("vehicle", "VB") == "available"


def test_driver_hours_limit_and_first_route_of_zone():
    f = Fleet()
    f.add_vehicle("V1", 500, 10)
    f.add_driver("D1", "Ann", max_hours=1.5)
    f.add_route("R1", "north", 80)
    f.add_route("R2", "north", 40)
    f.add_jobs([job("J1", zone="north")])
    assert f.assign_all() == []


def test_least_worked_driver_is_chosen(fleet):
    fleet.add_jobs([job("J1")])
    fleet.assign_all()
    fleet.complete("J1", 40)
    fleet.add_jobs([job("J2")])
    fleet.assign_all()
    assert fleet.status("driver", "D2") == "busy" and fleet.status("driver", "D1") == "free"


def test_complete_records_trip(fleet):
    fleet.add_jobs([job("J1", zone="north")])
    fleet.assign_all()
    fleet.complete("J1", 55)
    assert fleet.status("job", "J1") == "done"
    assert fleet.status("vehicle", "V1") == "available" and fleet.status("driver", "D1") == "free"
    assert fleet.fuel_efficiency("V1") == 10.0


def test_complete_errors(fleet):
    fleet.add_jobs([job("J1")])
    with pytest.raises(FleetError):
        fleet.complete("J1", 10)
    fleet.assign_all()
    with pytest.raises(ValueError):
        fleet.complete("J1", 0)
    with pytest.raises(NotFound):
        fleet.complete("nope", 10)
    fleet.complete("J1", 10)
    with pytest.raises(FleetError):
        fleet.complete("J1", 10)


def test_fuel_efficiency_rounding_and_none():
    f = Fleet()
    f.add_vehicle("V1", 500, 7)
    f.add_driver("D1", "Ann")
    f.add_route("R", "central", 10)
    assert f.fuel_efficiency("V1") is None
    f.add_jobs([job("J1")])
    f.assign_all()
    f.complete("J1", 3)
    assert f.fuel_efficiency("V1") == 6.98
    with pytest.raises(NotFound):
        f.fuel_efficiency("zzz")


def test_service_cycle(fleet):
    fleet.add_jobs([job("J1")])
    fleet.assign_all()
    with pytest.raises(Unavailable):
        fleet.service("V1")
    fleet.complete("J1", 10000)
    assert fleet.service_due() == ["V1"]
    fleet.add_jobs([job("J2")])
    assert fleet.assign_all() == ["J2"]
    assert fleet.status("vehicle", "V2") == "assigned"
    fleet.service("V1")
    assert fleet.service_due() == []


def test_status_errors(fleet):
    with pytest.raises(ValueError):
        fleet.status("route", "R1")
    with pytest.raises(NotFound):
        fleet.status("vehicle", "V9")


def test_daily_report(fleet):
    fleet.add_jobs([job("J1", zone="north"), job("J2"), job("J3", weight_kg=9999)])
    fleet.assign_all()
    fleet.complete("J1", 60)
    assert fleet.daily_report("Mon") == (
        "Daily report: Mon\n"
        "Jobs: 3 total, 1 done, 1 assigned, 1 pending\n"
        "Distance: 60.0 km\n"
        "Fuel: 6.00 L\n"
        "Service due: none\n"
        "Drivers: D1=1.50h, D2=0.00h"
    )


def test_daily_report_empty():
    assert Fleet().daily_report("Tue") == (
        "Daily report: Tue\nJobs: 0 total, 0 done, 0 assigned, 0 pending\n"
        "Distance: 0.0 km\nFuel: 0.00 L\nService due: none\nDrivers: none"
    )
