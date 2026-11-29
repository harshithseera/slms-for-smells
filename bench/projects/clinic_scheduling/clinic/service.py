from clinic.frontdesk import FrontDesk


class Clinic:
    def __init__(self):
        self.desk = FrontDesk()

    def register_patient(self, name, email, phone, birth_year, notes=""):
        return self.desk.add_patient(name, email, phone, birth_year, notes)

    def add_doctor(self, name, specialty, fee):
        return self.desk.add_doctor(name, specialty, fee)

    def add_slot(self, doctor_id, start):
        return self.desk.add_slot(doctor_id, start)

    def open_slots(self, doctor_id):
        return self.desk.open_slots(doctor_id)

    def book(self, patient_id, doctor_id, slot_id, reason="", urgent=False, reminder_hours=24):
        return self.desk.book_appointment(patient_id, doctor_id, slot_id, reason, urgent, reminder_hours)

    def booking_price(self, booking_id):
        return self.desk.get_booking(booking_id).price

    def booking_status(self, booking_id):
        return self.desk.get_booking(booking_id).status

    def cancel(self, booking_id, now):
        return self.desk.cancel_appointment(booking_id, now)

    def patient_bookings(self, patient_id):
        return self.desk.bookings_for_patient(patient_id)

    def reminder(self, booking_id):
        return self.desk.reminder_for(booking_id)

    def reminder_time(self, booking_id):
        return self.desk.reminder_time(booking_id)

    def due_reminders(self, now):
        return self.desk.due_reminders(now)
