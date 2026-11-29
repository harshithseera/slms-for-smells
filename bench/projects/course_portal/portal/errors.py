class PortalError(Exception):
    pass


class UnknownEntity(PortalError):
    pass


class CourseFull(PortalError):
    pass


class InvalidWeight(PortalError):
    pass


class IncompleteGrades(PortalError):
    pass
