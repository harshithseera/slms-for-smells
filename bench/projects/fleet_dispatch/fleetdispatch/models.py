from dataclasses import dataclass, field

SERVICE_INTERVAL_KM = 10000.0


@dataclass
class Vehicle:
    vehicle_id: str
    capacity_kg: float
    km_per_litre: float
    odometer: float = 0.0
    last_service_km: float = 0.0
    status: str = "available"
    route: "Route | None" = None

    def needs_service(self):
        return self.odometer - self.last_service_km >= SERVICE_INTERVAL_KM

    def can_carry(self, weight_kg):
        return weight_kg <= self.capacity_kg


@dataclass
class Driver:
    driver_id: str
    name: str
    max_hours: float = 8.0
    hours_today: float = 0.0
    vehicle: Vehicle | None = None

    def can_work(self, hours):
        return self.hours_today + hours <= self.max_hours


@dataclass
class DeliveryJob:
    job_id: str
    customer: str
    address: str
    weight_kg: float
    priority: int
    deadline_hour: int
    zone: str
    status: str = "pending"
    driver: Driver | None = None

    def is_urgent(self):
        return self.priority == 1


@dataclass
class Route:
    route_id: str
    zone: str
    distance_km: float
    jobs: list[DeliveryJob] = field(default_factory=list)
