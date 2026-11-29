class FleetError(Exception):
    pass


class NotFound(FleetError):
    pass


class Unavailable(FleetError):
    pass
