# UML class

```mermaid
classDiagram
    class FleetError {
    }
    class NotFound {
    }
    class Unavailable {
    }
    FleetError <|-- NotFound
    FleetError <|-- Unavailable

    class Vehicle {
        +vehicle_id str
        +capacity_kg float
        +km_per_litre float
        +odometer float
        +last_service_km float
        +status str
        +route Route
        +needs_service() bool
        +can_carry(weight_kg float) bool
    }
    class Driver {
        +driver_id str
        +name str
        +max_hours float
        +hours_today float
        +vehicle Vehicle
        +can_work(hours float) bool
    }
    class DeliveryJob {
        +job_id str
        +customer str
        +address str
        +weight_kg float
        +priority int
        +deadline_hour int
        +zone str
        +status str
        +driver Driver
        +is_urgent() bool
    }
    class Route {
        +route_id str
        +zone str
        +distance_km float
        +jobs list
    }
    class TripLog {
        +job_id str
        +vehicle_id str
        +driver_id str
        +route_id str
        +distance_km float
        +fuel_litres float
        +hours float
    }
    class LogBook {
        +trips list
        +add(trip TripLog)
        +total_km(vehicle_id str) float
        +total_fuel(vehicle_id str) float
    }
    class Dispatcher {
        +vehicles dict
        +drivers dict
        +jobs dict
        +routes list
        +find(kind str, ident str) object
        +add_vehicle(vehicle_id str, capacity_kg float, km_per_litre float)
        +add_driver(driver_id str, name str, max_hours float)
        +add_route(route_id str, zone str, distance_km float)
        +create_job(job_id str, customer str, address str, weight_kg float, priority int, deadline_hour int, zone str) DeliveryJob
        +assign(job_id str) DeliveryJob
        +assign_all() list
        +complete(job_id str, distance_km float)
    }
    class MaintenancePlanner {
        +due() list
        +service(vehicle_id str)
    }
    class FuelAnalyzer {
        +efficiency(vehicle_id str) float
    }
    class JobIntake {
        +submit(rows list) dict
    }
    class ReportBuilder {
        +daily(label str) str
    }
    class Fleet {
        +add_vehicle(vehicle_id str, capacity_kg float, km_per_litre float)
        +add_driver(driver_id str, name str, max_hours float)
        +add_route(route_id str, zone str, distance_km float)
        +add_jobs(rows list) dict
        +assign_all() list
        +complete(job_id str, distance_km float)
        +service_due() list
        +service(vehicle_id str)
        +status(kind str, ident str) str
        +fuel_efficiency(vehicle_id str) float
        +daily_report(label str) str
    }

    Vehicle --> Route
    Route o-- DeliveryJob
    DeliveryJob --> Driver
    Driver --> Vehicle
    LogBook o-- TripLog
    Dispatcher --> Vehicle
    Dispatcher --> Driver
    Dispatcher --> DeliveryJob
    Dispatcher --> Route
    Dispatcher --> LogBook
    Dispatcher --> TripLog
    MaintenancePlanner --> Dispatcher
    FuelAnalyzer --> Dispatcher
    FuelAnalyzer --> LogBook
    JobIntake --> Dispatcher
    ReportBuilder --> Dispatcher
    ReportBuilder --> LogBook
    ReportBuilder --> MaintenancePlanner
    Fleet --> Dispatcher
    Fleet --> LogBook
    Fleet --> MaintenancePlanner
    Fleet --> FuelAnalyzer
    Fleet --> JobIntake
    Fleet --> ReportBuilder
```
