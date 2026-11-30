from dataclasses import dataclass
from typing import List, Optional

from shop.orders import Order, OrderLine
from shop.errors import InvalidCoupon


@dataclass
class Coupon:
    code: str
    kind: str
    value: float
    min_subtotal: float = 0.0

    def __post_init__(self):
        if self.kind not in ("percent", "fixed"):
            raise ValueError(f"Invalid coupon kind: {self.kind}")
        if self.value <= 0:
            raise ValueError("Coupon value must be greater than 0.")
        if self.kind == "percent" and self.value > 100:
            raise ValueError("Percent coupon value cannot exceed 100.")

    def discount_on(self, base: float) -> float:
        if self.kind == "percent":
            return round(base * (self.value / 100.0), 2)
        return round(min(self.value, base), 2)


def _tier_rate(tier: str) -> float:
    if tier == "gold":
        return 0.05
    if tier == "silver":
        return 0.02
    return 0.0


def _below_minimum(base: float, min_subtotal: float) -> bool:
    return base < min_subtotal


def _tax_for(subtotal: float, discount: float, tax_rate: float) -> float:
    taxable = round(subtotal - discount, 2)
    return round(taxable * tax_rate, 2)


def _total_for(subtotal: float, discount: float, tax_rate: float) -> float:
    return round(subtotal - discount + _tax_for(subtotal, discount, tax_rate), 2)


class CategoryDiscount:
    def __init__(self, category: str, percent: float):
        self.category = category
        self.percent = percent

    def discount_for(self, line: OrderLine) -> float:
        if line.product.category == self.category:
            return round(line.line_total() * (self.percent / 100.0), 2)
        return 0.0


class BulkDiscount:
    def __init__(self, sku: str, min_quantity: int, percent: float):
        self.sku = sku
        self.min_quantity = min_quantity
        self.percent = percent

    def discount_for(self, line: OrderLine) -> float:
        if line.product.sku == self.sku and line.quantity >= self.min_quantity:
            return round(line.line_total() * (self.percent / 100.0), 2)
        return 0.0


@dataclass
class PriceBreakdown:
    subtotal: float
    discount: float
    tax: float
    total: float
    coupon_discount: float = 0.0


class PricingEngine:
    def __init__(self, rules: Optional[List] = None, tax_rate: float = 0.2, coupons: Optional[List[Coupon]] = None):
        self.rules = rules if rules is not None else []
        self.tax_rate = tax_rate
        self._coupons_map = {}
        if coupons is not None:
            for coupon in coupons:
                self._coupons_map[coupon.code] = coupon

    def price(self, order: Order) -> PriceBreakdown:
        if order.tier not in {"standard", "silver", "gold"}:
            raise ValueError(f"Unknown tier: {order.tier}")

        subtotal = round(sum(line.line_total() for line in order.lines), 2)

        total_line_discounts = 0.0
        for line in order.lines:
            line_total = line.line_total()
            best_discount = 0.0
            for rule in self.rules:
                d = rule.discount_for(line)
                if d > best_discount:
                    best_discount = d
            total_line_discounts += best_discount

        total_line_discounts = round(total_line_discounts, 2)

        amount_after_lines = round(subtotal - total_line_discounts, 2)
        tier_rate = _tier_rate(order.tier)
        tier_discount = round(amount_after_lines * tier_rate, 2)

        before_coupon = round(total_line_discounts + tier_discount, 2)
        base = round(subtotal - before_coupon, 2)

        coupon_discount = 0.0
        if order.coupon_code is not None:
            coupon = self._coupons_map.get(order.coupon_code)
            if coupon is None or _below_minimum(base, coupon.min_subtotal):
                raise InvalidCoupon(f"Invalid or inapplicable coupon code: {order.coupon_code}")

            coupon_discount = coupon.discount_on(base)

        discount = round(before_coupon + coupon_discount, 2)

        tax = _tax_for(subtotal, discount, self.tax_rate)

        total = _total_for(subtotal, discount, self.tax_rate)

        return PriceBreakdown(
            subtotal=subtotal,
            discount=discount,
            tax=tax,
            total=total,
            coupon_discount=coupon_discount,
        )
