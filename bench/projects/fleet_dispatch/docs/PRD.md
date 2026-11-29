# Product Requirements Document: Fleet Dispatch

## 1. Overview
A Python package (`fleetdispatch`) for a small delivery company. It keeps vehicles, drivers and routes,
accepts delivery jobs, assigns each job a vehicle and a driver, records finished trips with their fuel
use, tracks when vehicles need maintenance and prints a daily report. Everything is in memory.

## 2. Goals
- Assign jobs predictably: urgent jobs first, the smallest vehicle that fits, the least-worked driver.
- Never use a vehicle that is overdue for maintenance or a driver beyond their daily hours.
- Keep a trip history from which fuel efficiency and totals can be reported.

## 3. Constraints
- Python 3.12, standard library only; no clock, randomness or I/O.
- Distances in km, weights in kg, fuel in litres, time in hours.
- Hours of a trip = `round(distance_km / 40, 2)`; fuel of a trip = `round(distance_km / km_per_litre, 2)`.

## 4. Functional requirements

### 4.1 Errors (`fleetdispatch/errors.py`)
`FleetError` is the base class of `NotFound` (unknown id) and `Unavailable` (nothing free or the
state does not allow the operation).

### 4.2 Fleet entry point (`fleetdispatch/fleet.py`)
`Fleet()` is the only object clients use. Unknown ids raise `NotFound`; a duplicate vehicle or driver id
raises `FleetError`.
- `add_vehicle(vehicle_id, capacity_kg, km_per_litre)`; a new vehicle is `"available"`, odometer 0.
- `add_driver(driver_id, name, max_hours=8.0)`.
- `add_route(route_id, zone, distance_km)`: `distance_km <= 0` raises `ValueError`. A zone has the
  routes added for it; the first one added is used for its jobs.
- `add_jobs(rows)`: `rows` is a list of dicts with keys `job_id`, `customer`, `address`, `weight_kg` and
  optional `priority` (1 urgent, 2 normal, 3 low; default 2), `deadline_hour` (default 18), `zone`
  (default `"central"`). Returns `{"created": [job ids], "rejected": [job ids]}`, both in row order. A row
  is rejected (and the others still created) when a key is missing (its id is then `None`), `weight_kg <= 0`,
  `priority` not 1-3, or the `job_id` already exists. New jobs are `"pending"`.
- `assign_all()`: goes through pending jobs ordered by `(priority, deadline_hour, job_id)` and returns the
  ids of the jobs it assigned, in that order. For a job it needs a route in the job's zone, a vehicle and
  a driver; a job for which any is missing stays pending and is skipped without error.
  - vehicle: status `"available"`, `capacity_kg >=` job weight, not due for service; the smallest
    `capacity_kg` wins, ties by `vehicle_id`.
  - driver: not currently driving, and `hours_today + round(route distance / 40, 2) <= max_hours`; the
    smallest `hours_today` wins, ties by `driver_id`.
  - the job becomes `"assigned"`, the vehicle `"assigned"`, the driver `"busy"`.
- `complete(job_id, distance_km)`: the job must be `"assigned"` (otherwise `FleetError`);
  `distance_km <= 0` raises `ValueError`. Records a trip, adds the distance to the vehicle's odometer,
  adds the trip hours to the driver's `hours_today`, sets the job `"done"` and frees vehicle and driver.
- `service_due()`: sorted ids of vehicles whose `odometer - last_service_km >= 10000`.
- `service(vehicle_id)`: only for an `"available"` vehicle (otherwise `Unavailable`); afterwards it is no
  longer due.
- `status(kind, ident)`: `kind` is `"job"`, `"vehicle"` or `"driver"` (otherwise `ValueError`). Returns the
  job or vehicle status string, or `"free"` / `"busy"` for a driver.
- `fuel_efficiency(vehicle_id)`: total trip km divided by total trip litres of that vehicle, rounded to
  2 decimals; `None` when it has no trips.
- `daily_report(label)`: the text below, lines joined with `"\n"`, no trailing newline:
  ```
  Daily report: <label>
  Jobs: <n> total, <n> done, <n> assigned, <n> pending
  Distance: <total trip km, 1 decimal> km
  Fuel: <total litres, 2 decimals> L
  Service due: <ids joined by ", " or none>
  Drivers: <driver_id>=<hours_today, 2 decimals>h joined by ", ", ordered by driver id, or none>
  ```

## Public API
`fleetdispatch.fleet`, `Fleet`, `fleetdispatch.errors`, `FleetError`, `NotFound`, `Unavailable`.
Only the methods listed in 4.2 are called by clients; they take and return plain values, lists and dicts.
