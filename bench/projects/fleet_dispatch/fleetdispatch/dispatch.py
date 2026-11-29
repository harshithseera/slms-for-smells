from .errors import FleetError, NotFound, Unavailable
from .logs import LogBook, TripLog
from .models import DeliveryJob, Driver, Route, Vehicle

AVERAGE_SPEED_KMH = 40.0


class Dispatcher:
    def __init__(self, log):
        self.log = log
        self.vehicles = {}
        self.drivers = {}
        self.jobs = {}
        self.routes = []

    def find(self, kind, ident):
        table = {"vehicle": self.vehicles, "driver": self.drivers, "job": self.jobs}[kind]
        if ident not in table:
            raise NotFound(f"unknown {kind} {ident}")
        return table[ident]

    def add_vehicle(self, vehicle_id, capacity_kg, km_per_litre):
        if vehicle_id in self.vehicles:
            raise FleetError(f"duplicate vehicle {vehicle_id}")
        self.vehicles[vehicle_id] = Vehicle(vehicle_id, capacity_kg, km_per_litre)

    def add_driver(self, driver_id, name, max_hours):
        if driver_id in self.drivers:
            raise FleetError(f"duplicate driver {driver_id}")
        self.drivers[driver_id] = Driver(driver_id, name, max_hours)

    def add_route(self, route_id, zone, distance_km):
        if distance_km <= 0:
            raise ValueError("distance must be positive")
        self.routes.append(Route(route_id, zone, distance_km))

    def create_job(self, job_id, customer, address, weight_kg, priority, deadline_hour, zone):
        if weight_kg <= 0 or priority not in (1, 2, 3):
            raise ValueError("invalid job")
        if job_id in self.jobs:
            raise FleetError(f"duplicate job {job_id}")
        job = DeliveryJob(job_id, customer, address, weight_kg, priority, deadline_hour, zone)
        self.jobs[job_id] = job
        return job

    def assign(self, job_id):
        job = self.find("job", job_id)
        if job.status != "pending":
            raise FleetError(f"job {job_id} is {job.status}")
        route = next((r for r in self.routes if r.zone == job.zone), None)
        if route is None:
            raise NotFound(f"no route for zone {job.zone}")
        hours = round(route.distance_km / AVERAGE_SPEED_KMH, 2)
        vehicles = [v for v in self.vehicles.values()
                    if v.status == "available" and v.can_carry(job.weight_kg) and not v.needs_service()]
        drivers = [d for d in self.drivers.values() if d.vehicle is None and d.can_work(hours)]
        if not vehicles or not drivers:
            raise Unavailable(f"no vehicle or driver for job {job_id}")
        vehicle = min(vehicles, key=lambda v: (v.capacity_kg, v.vehicle_id))
        driver = min(drivers, key=lambda d: (d.hours_today, d.driver_id))
        vehicle.status = "assigned"
        vehicle.route = route
        driver.vehicle = vehicle
        job.status = "assigned"
        job.driver = driver
        route.jobs.append(job)
        return job

    def assign_all(self):
        pending = sorted((j for j in self.jobs.values() if j.status == "pending"),
                         key=lambda j: (j.priority, j.deadline_hour, j.job_id))
        done = []
        for job in pending:
            try:
                self.assign(job.job_id)
            except FleetError:
                continue
            done.append(job.job_id)
        return done

    def complete(self, job_id, distance_km):
        job = self.find("job", job_id)
        if job.status != "assigned":
            raise FleetError(f"job {job_id} is {job.status}")
        if distance_km <= 0:
            raise ValueError("distance must be positive")
        driver = job.driver
        vehicle = driver.vehicle
        route = vehicle.route
        fuel = round(distance_km / vehicle.km_per_litre, 2)
        hours = round(distance_km / AVERAGE_SPEED_KMH, 2)
        self.log.add(TripLog(job_id, vehicle.vehicle_id, driver.driver_id, route.route_id,
                             distance_km, fuel, hours))
        vehicle.odometer += distance_km
        vehicle.status = "available"
        vehicle.route = None
        driver.hours_today = round(driver.hours_today + hours, 2)
        driver.vehicle = None
        job.status = "done"
