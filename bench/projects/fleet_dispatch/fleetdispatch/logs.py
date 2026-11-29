from dataclasses import dataclass


@dataclass
class TripLog:
    job_id: str
    vehicle_id: str
    driver_id: str
    route_id: str
    distance_km: float
    fuel_litres: float
    hours: float


class LogBook:
    def __init__(self):
        self.trips: list[TripLog] = []

    def add(self, trip):
        self.trips.append(trip)

    def total_km(self, vehicle_id=None):
        return sum(t.distance_km for t in self.trips if vehicle_id in (None, t.vehicle_id))

    def total_fuel(self, vehicle_id=None):
        return sum(t.fuel_litres for t in self.trips if vehicle_id in (None, t.vehicle_id))
