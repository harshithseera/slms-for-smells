"""Discount rules, tier discounts, tax and the pricing engine."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from shop.errors import InvalidCoupon
from shop.orders import Order, OrderLine

TIER_DISCOUNTS = {"standard": 0.0, "silver": 0.02, "gold": 0.05}


class DiscountRule(Protocol):
    def discount_for(self, line: OrderLine) -> float: ...


@dataclass
class CategoryDiscount:
    category: str
    percent: float

    def discount_for(self, line: OrderLine) -> float:
        if line.product.category != self.category:
            return 0.0
        return line.line_total() * self.percent / 100


@dataclass
class BulkDiscount:
    sku: str
    min_quantity: int
    percent: float

    def discount_for(self, line: OrderLine) -> float:
        if line.product.sku != self.sku or line.quantity < self.min_quantity:
            return 0.0
        return line.line_total() * self.percent / 100


@dataclass
class Coupon:
    code: str
    kind: str
    value: float
    min_subtotal: float = 0.0

    def __post_init__(self) -> None:
        if self.kind not in ("percent", "fixed") or self.value <= 0:
            raise ValueError("invalid coupon")
        if self.kind == "percent" and self.value > 100:
            raise ValueError("percent above 100")


@dataclass
class PriceBreakdown:
    subtotal: float
    discount: float
    tax: float
    total: float
    coupon_discount: float = 0.0


class PricingEngine:
    def __init__(self, rules: list[DiscountRule] | None = None, tax_rate: float = 0.2,
                 coupons: list[Coupon] | None = None) -> None:
        self.rules = list(rules or [])
        self.tax_rate = tax_rate
        self.coupons = {c.code: c for c in coupons or []}

    def _coupon_discount(self, order: Order, base: float) -> float:
        if order.coupon_code is None:
            return 0.0
        coupon = self.coupons.get(order.coupon_code)
        if coupon is None or base < coupon.min_subtotal:
            raise InvalidCoupon(f"coupon {order.coupon_code!r} cannot be used")
        if coupon.kind == "percent":
            return round(base * coupon.value / 100, 2)
        return round(min(coupon.value, base), 2)

    def _line_discount(self, line: OrderLine) -> float:
        return round(max((r.discount_for(line) for r in self.rules), default=0.0), 2)

    def price(self, order: Order) -> PriceBreakdown:
        if order.tier not in TIER_DISCOUNTS:
            raise ValueError(f"unknown tier {order.tier!r}")
        subtotal = round(sum(line.line_total() for line in order.lines), 2)
        line_discounts = sum(self._line_discount(line) for line in order.lines)
        tier_discount = round(TIER_DISCOUNTS[order.tier] * (subtotal - line_discounts), 2)
        before_coupon = round(line_discounts + tier_discount, 2)
        coupon_discount = self._coupon_discount(order, round(subtotal - before_coupon, 2))
        discount = round(before_coupon + coupon_discount, 2)
        tax = round(self.tax_rate * (subtotal - discount), 2)
        return PriceBreakdown(subtotal, discount, tax, round(subtotal - discount + tax, 2), coupon_discount)
