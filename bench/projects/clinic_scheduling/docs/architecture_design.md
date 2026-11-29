# Architecture Design

File tree:
```bash
├── clinic
│   ├── __init__.py
│   ├── errors.py
│   ├── models.py
│   ├── fees.py
│   ├── messages.py
│   ├── frontdesk.py
│   └── service.py
```

Layering (a module only imports modules listed before it):
`errors`, `models`, `fees` -> `messages` -> `frontdesk` -> `service`.

`errors.py`: `ClinicError`, `NotFound`, `SlotUnavailable`, `InvalidBooking`.

`models.py`: dataclasses `PatientRecord`, `Doctor`, `Slot`, `Booking` (fields as in the class diagram).

`fees.py`: `class FeePolicy(discount_percent=10.0, senior_age=65)` with `price` and `cancellation_fee`.

`messages.py`: `class ReminderBuilder` with `build`.

`frontdesk.py`: `class FrontDesk(policy=None)` holding the in-memory dictionaries and implementing every
operation listed in the class diagram; it uses `FeePolicy` and `ReminderBuilder`.

`service.py`: `class Clinic()`, the entry point for callers; it creates one `FrontDesk` and forwards each call.
`Clinic` methods take the same arguments as the matching `FrontDesk` methods, with defaults
`notes=""`, `reason=""`, `urgent=False`, `reminder_hours=24` (the `FrontDesk` methods have no defaults).

All state is in memory. Time values are supplied by the caller as `datetime` objects; nothing reads the system clock.
