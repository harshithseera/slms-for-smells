class ShopError(Exception):
    """Base class for all shop-related errors."""
    pass


class UnknownProduct(ShopError):
    """Raised when a product SKU is not found in inventory."""
    pass


class OutOfStock(ShopError):
    """Raised when attempting to reserve more stock than is available."""
    pass


class InvalidOrder(ShopError):
    """Raised when an order operation is invalid (e.g., modifying a closed order, bad quantities, etc.)."""
    pass


class InvalidCoupon(ShopError):
    """Raised when a coupon code is unknown or its minimum subtotal requirement is not met."""
    pass
