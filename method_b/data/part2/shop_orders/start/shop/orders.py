from dataclasses import dataclass, field
from typing import List, Optional
from shop.errors import InvalidOrder
from shop.products import Product


@dataclass
class OrderLine:
    product: Product
    quantity: int

    def line_total(self) -> float:
        return round(self.product.unit_price * self.quantity, 2)


class Order:
    def __init__(self, order_id: str, customer: str, tier: str = "standard") -> None:
        self.order_id = order_id
        self.customer = customer
        self.tier = tier
        self.lines: List[OrderLine] = []
        self.status = "open"
        self.coupon_code: Optional[str] = None

    def add_line(self, product: Product, quantity: int) -> None:
        if self.status != "open":
            raise InvalidOrder("Cannot modify an order that is not open.")
        if quantity <= 0:
            raise InvalidOrder("Quantity must be greater than 0.")

        # Check if product is already in the order lines
        for line in self.lines:
            if line.product.sku == product.sku:
                line.quantity += quantity
                return

        self.lines.append(OrderLine(product=product, quantity=quantity))

    def apply_coupon(self, code: str) -> None:
        if self.status != "open":
            raise InvalidOrder("Cannot apply a coupon to an order that is not open.")
        self.coupon_code = code

    def total_weight(self) -> float:
        return round(sum(line.product.weight_kg * line.quantity for line in self.lines), 3)
