# UML class

```mermaid
classDiagram
    class ClinicError {
    }
    class NotFound {
    }
    class SlotUnavailable {
    }
    class InvalidBooking {
    }
    ClinicError <|-- NotFound
    ClinicError <|-- SlotUnavailable
    ClinicError <|-- InvalidBooking

    class PatientRecord {
        +patient_id: str
        +name: str
        +email: str
        +phone: str
        +birth_year: int
        +notes: str
    }
    class Doctor {
        +doctor_id: str
        +name: str
        +specialty: str
        +fee: float
    }
    class Slot {
        +slot_id: str
        +doctor_id: str
        +start: datetime
        +booked: bool
    }
    class Booking {
        +booking_id: str
        +patient_id: str
        +doctor_id: str
        +slot_id: str
        +reason: str
        +urgent: bool
        +reminder_hours: int
        +price: float
        +status: str
    }
    class FeePolicy {
        +discount_percent: float
        +senior_age: int
        +price(base_fee float, age int, urgent bool) float
        +cancellation_fee(price float, start datetime, now datetime) float
    }
    class ReminderBuilder {
        +build(patient PatientRecord, doctor Doctor, slot Slot, reason str) str
    }
    class FrontDesk {
        +policy: FeePolicy
        +reminders: ReminderBuilder
        +patients: dict
        +doctors: dict
        +slots: dict
        +bookings: dict
        +add_patient(name str, email str, phone str, birth_year int, notes str) str
        +get_patient(patient_id str) PatientRecord
        +add_doctor(name str, specialty str, fee float) str
        +get_doctor(doctor_id str) Doctor
        +add_slot(doctor_id str, start datetime) str
        +get_slot(slot_id str) Slot
        +open_slots(doctor_id str) list
        +price_for(patient_id str, slot_id str, urgent bool) float
        +book_appointment(patient_id str, doctor_id str, slot_id str, reason str, urgent bool, reminder_hours int) str
        +get_booking(booking_id str) Booking
        +cancel_appointment(booking_id str, now datetime) float
        +bookings_for_patient(patient_id str) list
        +reminder_for(booking_id str) str
        +reminder_time(booking_id str) datetime
        +due_reminders(now datetime) list
    }
    class Clinic {
        +desk: FrontDesk
        +register_patient(name str, email str, phone str, birth_year int, notes str) str
        +add_doctor(name str, specialty str, fee float) str
        +add_slot(doctor_id str, start datetime) str
        +open_slots(doctor_id str) list
        +book(patient_id str, doctor_id str, slot_id str, reason str, urgent bool, reminder_hours int) str
        +booking_price(booking_id str) float
        +booking_status(booking_id str) str
        +cancel(booking_id str, now datetime) float
        +patient_bookings(patient_id str) list
        +reminder(booking_id str) str
        +reminder_time(booking_id str) datetime
        +due_reminders(now datetime) list
    }

    ReminderBuilder ..> PatientRecord
    ReminderBuilder ..> Doctor
    ReminderBuilder ..> Slot
    FrontDesk --> FeePolicy
    FrontDesk --> ReminderBuilder
    FrontDesk o-- PatientRecord
    FrontDesk o-- Doctor
    FrontDesk o-- Slot
    FrontDesk o-- Booking
    Clinic --> FrontDesk
```
