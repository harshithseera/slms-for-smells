from clinic.models import Doctor, PatientRecord, Slot


class ReminderBuilder:
    def build(self, patient: PatientRecord, doctor: Doctor, slot: Slot, reason: str) -> str:
        text = (f"Reminder: {patient.name}, you have an appointment with Dr. {doctor.name} "
                f"({doctor.specialty}) on {slot.start.strftime('%Y-%m-%d')} "
                f"at {slot.start.strftime('%H:%M')}.")
        if reason:
            text += f" Reason: {reason}."
        return text
