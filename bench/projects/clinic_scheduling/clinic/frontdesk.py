from datetime import timedelta

from clinic.errors import InvalidBooking, NotFound, SlotUnavailable
from clinic.fees import FeePolicy
from clinic.messages import ReminderBuilder
from clinic.models import Booking, Doctor, PatientRecord, Slot


class FrontDesk:
    def __init__(self, policy=None):
        self.policy = policy or FeePolicy()
        self.reminders = ReminderBuilder()
        self.patients = {}
        self.doctors = {}
        self.slots = {}
        self.bookings = {}

    def add_patient(self, name, email, phone, birth_year, notes):
        pid = f"P{len(self.patients) + 1}"
        self.patients[pid] = PatientRecord(pid, name, email, phone, birth_year, notes)
        return pid

    def get_patient(self, patient_id):
        if patient_id not in self.patients:
            raise NotFound(patient_id)
        return self.patients[patient_id]

    def add_doctor(self, name, specialty, fee):
        did = f"D{len(self.doctors) + 1}"
        self.doctors[did] = Doctor(did, name, specialty, fee)
        return did

    def get_doctor(self, doctor_id):
        if doctor_id not in self.doctors:
            raise NotFound(doctor_id)
        return self.doctors[doctor_id]

    def add_slot(self, doctor_id, start):
        self.get_doctor(doctor_id)
        sid = f"S{len(self.slots) + 1}"
        self.slots[sid] = Slot(sid, doctor_id, start)
        return sid

    def get_slot(self, slot_id):
        if slot_id not in self.slots:
            raise NotFound(slot_id)
        return self.slots[slot_id]

    def open_slots(self, doctor_id):
        self.get_doctor(doctor_id)
        free = [s for s in self.slots.values() if s.doctor_id == doctor_id and not s.booked]
        return [s.slot_id for s in sorted(free, key=lambda s: s.start)]

    def price_for(self, patient_id, slot_id, urgent):
        patient = self.get_patient(patient_id)
        slot = self.get_slot(slot_id)
        doctor = self.get_doctor(slot.doctor_id)
        return self.policy.price(doctor.fee, slot.start.year - patient.birth_year, urgent)

    def book_appointment(self, patient_id, doctor_id, slot_id, reason, urgent, reminder_hours):
        self.get_patient(patient_id)
        self.get_doctor(doctor_id)
        slot = self.get_slot(slot_id)
        if slot.doctor_id != doctor_id:
            raise InvalidBooking("slot belongs to another doctor")
        if slot.booked:
            raise SlotUnavailable(slot_id)
        if reminder_hours < 0:
            raise InvalidBooking("reminder_hours must be >= 0")
        price = self.price_for(patient_id, slot_id, urgent)
        bid = f"B{len(self.bookings) + 1}"
        self.bookings[bid] = Booking(bid, patient_id, doctor_id, slot_id, reason, urgent, reminder_hours, price)
        slot.booked = True
        return bid

    def get_booking(self, booking_id):
        if booking_id not in self.bookings:
            raise NotFound(booking_id)
        return self.bookings[booking_id]

    def cancel_appointment(self, booking_id, now):
        booking = self.get_booking(booking_id)
        if booking.status == "cancelled":
            raise InvalidBooking("already cancelled")
        slot = self.get_slot(booking.slot_id)
        fee = self.policy.cancellation_fee(booking.price, slot.start, now)
        booking.status = "cancelled"
        slot.booked = False
        return fee

    def bookings_for_patient(self, patient_id):
        self.get_patient(patient_id)
        return [b.booking_id for b in self.bookings.values() if b.patient_id == patient_id]

    def reminder_for(self, booking_id):
        b = self.get_booking(booking_id)
        return self.reminders.build(self.get_patient(b.patient_id), self.get_doctor(b.doctor_id),
                                    self.get_slot(b.slot_id), b.reason)

    def reminder_time(self, booking_id):
        b = self.get_booking(booking_id)
        return self.get_slot(b.slot_id).start - timedelta(hours=b.reminder_hours)

    def due_reminders(self, now):
        due = []
        for b in self.bookings.values():
            start = self.get_slot(b.slot_id).start
            if b.status == "confirmed" and self.reminder_time(b.booking_id) <= now < start:
                due.append(b.booking_id)
        return due
