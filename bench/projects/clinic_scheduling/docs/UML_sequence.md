# UML sequence

```mermaid
sequenceDiagram
    participant Client
    participant C as Clinic
    participant FD as FrontDesk
    participant FP as FeePolicy
    participant RB as ReminderBuilder

    Client->>C: register_patient(...), add_doctor(...), add_slot(...)
    C->>FD: add_patient / add_doctor / add_slot
    FD-->>Client: ids "P1", "D1", "S1"

    Client->>C: book(patient_id, doctor_id, slot_id, reason, urgent, reminder_hours)
    C->>FD: book_appointment(...)
    FD->>FD: patient, doctor, slot exist? slot belongs to doctor? slot free?
    alt problem
        FD-->>Client: raise NotFound / InvalidBooking / SlotUnavailable
    end
    FD->>FP: price(doctor.fee, age, urgent)
    FP-->>FD: price
    FD->>FD: store Booking (status "confirmed"), mark slot booked
    FD-->>Client: booking id "B1"

    Client->>C: cancel(booking_id, now)
    C->>FD: cancel_appointment(booking_id, now)
    FD->>FP: cancellation_fee(price, slot.start, now)
    FP-->>FD: fee
    FD->>FD: status = "cancelled"; slot free again
    FD-->>Client: fee

    Client->>C: reminder(booking_id)
    C->>FD: reminder_for(booking_id)
    FD->>RB: build(patient, doctor, slot, reason)
    RB-->>Client: reminder text
```
