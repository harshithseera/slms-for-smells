from datetime import datetime, timedelta

import pytest

from clinic.errors import ClinicError, InvalidBooking, NotFound, SlotUnavailable
from clinic.fees import FeePolicy

START = datetime(2025, 3, 10, 9, 0)


def test_error_hierarchy():
    for e in (NotFound, SlotUnavailable, InvalidBooking):
        assert issubclass(e, ClinicError)


def test_ids_sequential(clinic):
    assert clinic.register_patient("A", "a@x", "1", 1980) == "P1"
    assert clinic.register_patient("B", "b@x", "2", 1981, "n") == "P2"
    assert clinic.add_doctor("R", "gp", 50.0) == "D1"
    assert clinic.add_slot("D1", START) == "S1"


def test_add_slot_unknown_doctor(clinic):
    with pytest.raises(NotFound):
        clinic.add_slot("D9", START)


def test_open_slots_sorted(setup):
    c, p, d, s = setup
    s2 = c.add_slot(d, START - timedelta(hours=2))
    assert c.open_slots(d) == [s2, s]


def test_book_returns_id_and_hides_slot(setup):
    c, p, d, s = setup
    assert c.book(p, d, s) == "B1"
    assert c.open_slots(d) == []
    assert c.booking_status("B1") == "confirmed"


def test_price_plain(setup):
    c, p, d, s = setup
    b = c.book(p, d, s)
    assert c.booking_price(b) == 100.0


def test_price_urgent(setup):
    c, p, d, s = setup
    b = c.book(p, d, s, urgent=True)
    assert c.booking_price(b) == 120.0


def test_price_senior_discount_and_urgent(clinic):
    p = clinic.register_patient("Old", "o@x", "3", 1950)  # age 75
    d = clinic.add_doctor("R", "gp", 80.0)
    s = clinic.add_slot(d, START)
    s2 = clinic.add_slot(d, START + timedelta(days=1))
    assert clinic.booking_price(clinic.book(p, d, s)) == 72.0
    assert clinic.booking_price(clinic.book(p, d, s2, urgent=True)) == 86.4


def test_double_booking(setup):
    c, p, d, s = setup
    c.book(p, d, s)
    with pytest.raises(SlotUnavailable):
        c.book(p, d, s)


def test_book_errors(setup):
    c, p, d, s = setup
    d2 = c.add_doctor("Other", "gp", 10.0)
    with pytest.raises(NotFound):
        c.book("P9", d, s)
    with pytest.raises(NotFound):
        c.book(p, "D9", s)
    with pytest.raises(NotFound):
        c.book(p, d, "S9")
    with pytest.raises(InvalidBooking):
        c.book(p, d2, s)
    with pytest.raises(InvalidBooking):
        c.book(p, d, s, reminder_hours=-1)
    assert c.open_slots(d) == [s]


def test_cancel_early_free_and_frees_slot(setup):
    c, p, d, s = setup
    b = c.book(p, d, s)
    assert c.cancel(b, START - timedelta(hours=24)) == 0.0
    assert c.booking_status(b) == "cancelled"
    assert c.open_slots(d) == [s]
    assert c.book(p, d, s) == "B2"


def test_cancel_partial_fee(setup):
    c, p, d, s = setup
    b = c.book(p, d, s)
    assert c.cancel(b, START - timedelta(hours=23, minutes=59)) == 25.0


def test_cancel_late_fee(setup):
    c, p, d, s = setup
    b = c.book(p, d, s)
    assert c.cancel(b, START - timedelta(hours=1)) == 50.0


def test_cancel_twice_and_unknown(setup):
    c, p, d, s = setup
    b = c.book(p, d, s)
    c.cancel(b, START - timedelta(days=3))
    with pytest.raises(InvalidBooking):
        c.cancel(b, START - timedelta(days=3))
    with pytest.raises(NotFound):
        c.cancel("B99", START)


def test_fee_policy_direct():
    fp = FeePolicy()
    assert fp.price(100.0, 65, False) == 90.0
    assert fp.price(100.0, 64, False) == 100.0
    assert FeePolicy(discount_percent=50.0, senior_age=60).price(10.0, 60, False) == 5.0
    assert fp.cancellation_fee(10.0, START, START - timedelta(hours=2)) == 2.5
    assert fp.cancellation_fee(10.0, START, START + timedelta(hours=1)) == 5.0


def test_reminder_text(setup):
    c, p, d, s = setup
    b = c.book(p, d, s)
    assert c.reminder(b) == ("Reminder: Ann Lee, you have an appointment with Dr. Rao "
                             "(cardiology) on 2025-03-10 at 09:00.")


def test_reminder_with_reason(setup):
    c, p, d, s = setup
    b = c.book(p, d, s, reason="check-up")
    assert c.reminder(b).endswith("at 09:00. Reason: check-up.")


def test_reminder_time_and_due(setup):
    c, p, d, s = setup
    s2 = c.add_slot(d, START + timedelta(hours=1))
    b1 = c.book(p, d, s)
    b2 = c.book(p, d, s2, reminder_hours=2)
    assert c.reminder_time(b1) == START - timedelta(hours=24)
    assert c.reminder_time(b2) == START - timedelta(hours=1)
    assert c.due_reminders(START - timedelta(hours=25)) == []
    assert c.due_reminders(START - timedelta(hours=24)) == [b1]
    assert c.due_reminders(START - timedelta(hours=1)) == [b1, b2]
    assert c.due_reminders(START) == [b2]
    c.cancel(b1, START - timedelta(days=5))
    assert c.due_reminders(START - timedelta(hours=1)) == [b2]


def test_patient_bookings_in_order(setup):
    c, p, d, s = setup
    s2 = c.add_slot(d, START + timedelta(days=1))
    b1 = c.book(p, d, s)
    c.cancel(b1, START - timedelta(days=3))
    b2 = c.book(p, d, s2)
    assert c.patient_bookings(p) == [b1, b2]
    with pytest.raises(NotFound):
        c.patient_bookings("P9")
