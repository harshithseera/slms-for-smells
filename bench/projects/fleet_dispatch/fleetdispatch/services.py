from .errors import FleetError, Unavailable


class MaintenancePlanner:
    def __init__(self, dispatcher):
        self.dispatcher = dispatcher

    def due(self):
        return sorted(v.vehicle_id for v in self.dispatcher.vehicles.values() if v.needs_service())

    def service(self, vehicle_id):
        vehicle = self.dispatcher.find("vehicle", vehicle_id)
        if vehicle.status != "available":
            raise Unavailable(f"vehicle {vehicle_id} is {vehicle.status}")
        vehicle.last_service_km = vehicle.odometer


class FuelAnalyzer:
    def __init__(self, dispatcher, log):
        self.dispatcher = dispatcher
        self.log = log

    def efficiency(self, vehicle_id):
        self.dispatcher.find("vehicle", vehicle_id)
        litres = self.log.total_fuel(vehicle_id)
        return round(self.log.total_km(vehicle_id) / litres, 2) if litres else None


class JobIntake:
    def __init__(self, dispatcher):
        self.dispatcher = dispatcher

    def submit(self, rows):
        created, rejected = [], []
        for row in rows:
            try:
                self.dispatcher.create_job(row["job_id"], row["customer"], row["address"], row["weight_kg"],
                                           row.get("priority", 2), row.get("deadline_hour", 18),
                                           row.get("zone", "central"))
                created.append(row["job_id"])
            except (KeyError, ValueError, FleetError):
                rejected.append(row.get("job_id"))
        return {"created": created, "rejected": rejected}


class ReportBuilder:
    def __init__(self, dispatcher, log, planner):
        self.dispatcher = dispatcher
        self.log = log
        self.planner = planner

    def daily(self, label):
        jobs = list(self.dispatcher.jobs.values())
        count = lambda s: sum(1 for j in jobs if j.status == s)
        due = ", ".join(self.planner.due()) or "none"
        drivers = ", ".join(f"{d.driver_id}={d.hours_today:.2f}h"
                            for d in sorted(self.dispatcher.drivers.values(), key=lambda d: d.driver_id)) or "none"
        return "\n".join([
            f"Daily report: {label}",
            f"Jobs: {len(jobs)} total, {count('done')} done, {count('assigned')} assigned, {count('pending')} pending",
            f"Distance: {self.log.total_km():.1f} km",
            f"Fuel: {self.log.total_fuel():.2f} L",
            f"Service due: {due}",
            f"Drivers: {drivers}",
        ])
