class WarehouseError(Exception):
    pass


class InsufficientStock(WarehouseError):
    pass


class UnknownOrder(WarehouseError):
    pass
