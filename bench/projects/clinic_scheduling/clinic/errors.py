class ClinicError(Exception):
    pass


class NotFound(ClinicError):
    pass


class SlotUnavailable(ClinicError):
    pass


class InvalidBooking(ClinicError):
    pass
