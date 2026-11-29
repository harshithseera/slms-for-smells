from dataclasses import dataclass
from datetime import datetime


@dataclass
class PatientRecord:
    patient_id: str
    name: str
    email: str
    phone: str
    birth_year: int
    notes: str


@dataclass
class Doctor:
    doctor_id: str
    name: str
    specialty: str
    fee: float


@dataclass
class Slot:
    slot_id: str
    doctor_id: str
    start: datetime
    booked: bool = False


@dataclass
class Booking:
    booking_id: str
    patient_id: str
    doctor_id: str
    slot_id: str
    reason: str
    urgent: bool
    reminder_hours: int
    price: float
    status: str = "confirmed"
