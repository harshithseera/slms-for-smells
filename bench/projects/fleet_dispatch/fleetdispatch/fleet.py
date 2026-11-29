from .dispatch import Dispatcher
from .logs import LogBook
from .services import FuelAnalyzer, JobIntake, MaintenancePlanner, ReportBuilder


class Fleet:
    def __init__(self):
        self.log = LogBook()
        self.dispatcher = Dispatcher(self.log)
        self.planner = MaintenancePlanner(self.dispatcher)
        self.fuel = FuelAnalyzer(self.dispatcher, self.log)
        self.intake = JobIntake(self.dispatcher)
        self.reports = ReportBuilder(self.dispatcher, self.log, self.planner)

    def add_vehicle(self, vehicle_id, capacity_kg, km_per_litre):
        self.dispatcher.add_vehicle(vehicle_id, capacity_kg, km_per_litre)

    def add_driver(self, driver_id, name, max_hours=8.0):
        self.dispatcher.add_driver(driver_id, name, max_hours)

    def add_route(self, route_id, zone, distance_km):
        self.dispatcher.add_route(route_id, zone, distance_km)

    def add_jobs(self, rows):
        return self.intake.submit(rows)

    def assign_all(self):
        return self.dispatcher.assign_all()

    def complete(self, job_id, distance_km):
        self.dispatcher.complete(job_id, distance_km)

    def service_due(self):
        return self.planner.due()

    def service(self, vehicle_id):
        self.planner.service(vehicle_id)

    def status(self, kind, ident):
        if kind not in ("job", "vehicle", "driver"):
            raise ValueError(f"unknown kind {kind}")
        obj = self.dispatcher.find(kind, ident)
        return ("free" if obj.vehicle is None else "busy") if kind == "driver" else obj.status

    def fuel_efficiency(self, vehicle_id):
        return self.fuel.efficiency(vehicle_id)

    def daily_report(self, label):
        return self.reports.daily(label)
