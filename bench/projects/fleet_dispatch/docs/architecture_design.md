# Architecture Design

File tree:
```bash
├── fleetdispatch
│   ├── __init__.py
│   ├── errors.py
│   ├── models.py
│   ├── logs.py
│   ├── dispatch.py
│   ├── services.py
│   └── fleet.py
```

Layering (a module only imports modules listed before it):
`errors`, `models`, `logs` → `dispatch` → `services` → `fleet`.

`errors.py`: `FleetError`, `NotFound`, `Unavailable`.

`models.py`: dataclasses `Vehicle`, `Driver`, `DeliveryJob`, `Route`; constant `SERVICE_INTERVAL_KM = 10000.0`.
A vehicle points to its current route, a route lists its jobs, a job points to its driver and a driver to
the vehicle being driven.

`logs.py`: `TripLog` (dataclass, attributes only) and `LogBook`.

`dispatch.py`: `Dispatcher(log)` holding the registries and doing all assignment and completion work;
constant `AVERAGE_SPEED_KMH = 40.0`.

`services.py`: `MaintenancePlanner(dispatcher)`, `FuelAnalyzer(dispatcher, log)`, `JobIntake(dispatcher)`,
`ReportBuilder(dispatcher, log, planner)`.

`fleet.py`: `Fleet()`, the entry point; it builds a `LogBook`, a `Dispatcher` and the four services.
