# Product Requirements Document: Clinic Appointment Booking

## 1. Overview
A Python package (`clinic`) for a small outpatient clinic. The front desk registers patients and doctors,
publishes appointment slots, books and cancels appointments (cancellations can carry a fee) and produces
reminder messages. Everything is in memory; there is no UI, network or database.

## 2. Constraints
- Python 3.12, standard library only.
- Money amounts are `float`s rounded to 2 decimals with `round(x, 2)`.
- Nothing reads the system clock: every time value is passed in by the caller as a `datetime`.

## 3. Functional requirements

### 3.1 Errors (`clinic/errors.py`)
`ClinicError` is the base class of `NotFound`, `SlotUnavailable` and `InvalidBooking`.

### 3.2 Entities (`clinic/models.py`)
Dataclasses with the fields shown in the class diagram: `PatientRecord` (patient_id, name, email, phone,
birth_year, notes), `Doctor` (doctor_id, name, specialty, fee), `Slot` (slot_id, doctor_id, start, booked)
and `Booking` (booking_id, patient_id, doctor_id, slot_id, reason, urgent, reminder_hours, price, status).

### 3.3 Fees (`clinic/fees.py`)
`FeePolicy(discount_percent=10.0, senior_age=65)`:
- `price(base_fee, age, urgent)`: start from `base_fee`; if `age >= senior_age` multiply by
  `(1 - discount_percent / 100)`; if `urgent` multiply by 1.2; round to 2 decimals.
- `cancellation_fee(price, start, now)`: let `h` = hours from `now` to `start` (may be fractional or
  negative). `h >= 24` gives 0.0; `2 <= h < 24` gives 25% of `price`; `h < 2` gives 50% of `price`; rounded
  to 2 decimals.

### 3.4 Reminder text (`clinic/messages.py`)
`ReminderBuilder.build(patient, doctor, slot, reason)` returns
`Reminder: <patient name>, you have an appointment with Dr. <doctor name> (<specialty>) on <YYYY-MM-DD> at <HH:MM>.`
and, only when `reason` is not empty, appends ` Reason: <reason>.` (a space, then the text).

### 3.5 Front desk (`clinic/frontdesk.py`)
`FrontDesk` keeps everything in memory and implements the operations of the class diagram. Ids are
sequential per kind, counted from 1: patients `"P1"`, `"P2"`, ..., doctors `"D1"`, slots `"S1"`, bookings
`"B1"`. An unknown id of any kind raises `NotFound`.
- `add_slot` requires an existing doctor. `open_slots(doctor_id)` returns the ids of that doctor's slots
  that are not booked, sorted by start time.
- Age is `slot.start.year - patient.birth_year`. A booking's price is `FeePolicy.price(doctor.fee, age, urgent)`.
- `book_appointment`: checks patient, doctor and slot exist (`NotFound`); the slot must belong to the doctor
  (otherwise `InvalidBooking`); the slot must not be booked (otherwise `SlotUnavailable`); `reminder_hours`
  must be >= 0 (otherwise `InvalidBooking`). It stores a booking with status `"confirmed"`, marks the slot
  booked and returns the booking id.
- `cancel_appointment(booking_id, now)`: a booking already `"cancelled"` raises `InvalidBooking`. Otherwise
  the status becomes `"cancelled"`, the slot becomes free again, and the cancellation fee from
  `FeePolicy.cancellation_fee(price, slot.start, now)` is returned.
- `bookings_for_patient(patient_id)`: all of the patient's booking ids (cancelled too), in booking order.
- `reminder_for(booking_id)`: the reminder text. `reminder_time(booking_id)`: the slot start minus
  `reminder_hours` hours.
- `due_reminders(now)`: ids of `"confirmed"` bookings with `reminder_time <= now < slot start`, in booking order.

### 3.6 Entry point (`clinic/service.py`)
`Clinic` forwards each call to one `FrontDesk` (see architecture design for defaults); `booking_price(booking_id)`
returns the booking's price and `booking_status(booking_id)` its status string.

## Public API
Callers use only:
- `clinic.service.Clinic` with `register_patient`, `add_doctor`, `add_slot`, `open_slots`, `book`,
  `booking_price`, `booking_status`, `cancel`, `patient_bookings`, `reminder`, `reminder_time`, `due_reminders`
- `clinic.fees.FeePolicy` with `price` and `cancellation_fee`
- `clinic.errors.ClinicError`, `clinic.errors.NotFound`, `clinic.errors.SlotUnavailable`, `clinic.errors.InvalidBooking`

Short names used by callers: `Clinic`, `FeePolicy`, `ClinicError`, `NotFound`, `SlotUnavailable`, `InvalidBooking`.
