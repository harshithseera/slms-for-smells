# UML sequence

```mermaid
sequenceDiagram
    participant Client
    participant F as Fleet
    participant JI as JobIntake
    participant D as Dispatcher
    participant L as LogBook
    participant R as ReportBuilder

    Client->>F: add_jobs(rows)
    F->>JI: submit(rows)
    loop each row
        JI->>D: create_job(...)
        D-->>JI: DeliveryJob or error (row rejected)
    end
    JI-->>Client: {"created": [...], "rejected": [...]}

    Client->>F: assign_all()
    F->>D: assign_all()
    loop pending jobs ordered by (priority, deadline_hour, job_id)
        D->>D: pick route of the job's zone, smallest fitting vehicle, least-loaded driver
        D->>D: link vehicle, driver, route and job; job becomes "assigned"
    end
    D-->>Client: ids of the jobs assigned

    Client->>F: complete(job_id, distance_km)
    F->>D: complete(job_id, distance_km)
    D->>L: add(TripLog)
    D->>D: odometer, driver hours; vehicle and driver become free; job "done"

    Client->>F: daily_report(label)
    F->>R: daily(label)
    R->>D: jobs, drivers
    R->>L: total_km(), total_fuel()
    R-->>Client: report text
```
