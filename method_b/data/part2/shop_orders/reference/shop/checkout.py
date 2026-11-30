"""Placing and cancelling orders."""
from __future__ import annotations

from dataclasses import dataclass

from shop.errors import InvalidCoupon, InvalidOrder
from shop.orders import Order
from shop.pricing import PriceBreakdown, PricingEngine
from shop.products import Inventory
from shop.shipping import ShippingCalculator


@dataclass
class Receipt:
    order_id: str
    breakdown: PriceBreakdown
    shipping: float
    grand_total: float


@dataclass
class Refund:
    order_id: str
    items: dict[str, int]
    merchandise: float
    tax: float
    shipping: float
    amount: float


class CheckoutService:
    def __init__(self, inventory: Inventory, pricing: PricingEngine, shipping: ShippingCalculator) -> None:
        self.inventory = inventory
        self.pricing = pricing
        self.shipping = shipping
        self._orders: dict[str, Order] = {}
        self._receipts: dict[str, Receipt] = {}
        self._line_discounts: dict[str, list[float]] = {}
        self._returned: dict[str, dict[str, int]] = {}
        self._refunds: dict[str, list[Refund]] = {}

    def place_order(self, order: Order) -> Receipt:
        if not order.lines or order.status != "open":
            raise InvalidOrder(f"order {order.order_id} cannot be placed")
        self._reserve_all(order)
        try:
            breakdown = self.pricing.price(order)
        except InvalidCoupon:
            for line in order.lines:
                self.inventory.release(line.product.sku, line.quantity)
            raise
        self._line_discounts[order.order_id] = [self.pricing._line_discount(l) for l in order.lines]
        self._returned[order.order_id] = {}
        self._refunds[order.order_id] = []
        shipping = self.shipping.cost(order.total_weight(), breakdown.subtotal - breakdown.discount)
        receipt = Receipt(order.order_id, breakdown, shipping, round(breakdown.total + shipping, 2))
        order.status = "placed"
        self._orders[order.order_id] = order
        self._receipts[order.order_id] = receipt
        return receipt

    def _reserve_all(self, order: Order) -> None:
        reserved = []
        try:
            for line in order.lines:
                self.inventory.reserve(line.product.sku, line.quantity)
                reserved.append(line)
        except Exception:
            for line in reserved:
                self.inventory.release(line.product.sku, line.quantity)
            raise

    def cancel(self, order_id: str) -> None:
        order = self._orders.get(order_id)
        if order is None or order.status != "placed":
            raise InvalidOrder(f"order {order_id} cannot be cancelled")
        returned = self._returned[order_id]
        for line in order.lines:
            self.inventory.release(line.product.sku, line.quantity - returned.get(line.product.sku, 0))
        order.status = "cancelled"

    def _cumulative(self, order: Order, returned: dict[str, int]) -> tuple[float, float]:
        """Net merchandise and tax refunded in total once `returned` units are back."""
        b = self._receipts[order.order_id].breakdown
        if all(returned.get(l.product.sku, 0) == l.quantity for l in order.lines):
            return round(b.subtotal - b.discount, 2), b.tax
        disc = self._line_discounts[order.order_id]
        qty = [returned.get(l.product.sku, 0) for l in order.lines]
        gross = round(sum(round(l.product.unit_price * q, 2) for l, q in zip(order.lines, qty)), 2)
        line_disc = round(sum(round(d * q / l.quantity, 2) for l, d, q in zip(order.lines, disc, qty)), 2)
        all_line_disc = round(sum(disc), 2)
        base = round(b.subtotal - all_line_disc, 2)
        order_disc_total = round(b.discount - all_line_disc, 2)
        net1 = round(gross - line_disc, 2)
        order_disc = round(order_disc_total * net1 / base, 2) if base else 0.0
        net = round(net1 - order_disc, 2)
        return net, round(self.pricing.tax_rate * net, 2)

    def return_items(self, order_id: str, items: dict[str, int]) -> Refund:
        order = self._orders.get(order_id)
        if order is None or order.status != "placed" or not items:
            raise InvalidOrder(f"order {order_id} cannot be returned")
        ordered = {l.product.sku: l.quantity for l in order.lines}
        done = self._returned[order_id]
        for sku, qty in items.items():
            if sku not in ordered or qty <= 0 or qty > ordered[sku] - done.get(sku, 0):
                raise InvalidOrder(f"cannot return {qty} of {sku}")
        after = dict(done)
        for sku, qty in items.items():
            after[sku] = after.get(sku, 0) + qty
        complete = all(after.get(sku, 0) == q for sku, q in ordered.items())
        net0, tax0 = self._cumulative(order, done)
        net1, tax1 = self._cumulative(order, after)
        shipping = self._receipts[order_id].shipping if complete else 0.0
        merchandise, tax = round(net1 - net0, 2), round(tax1 - tax0, 2)
        refund = Refund(order_id, dict(items), merchandise, tax, shipping, round(merchandise + tax + shipping, 2))
        for sku, qty in items.items():
            self.inventory.release(sku, qty)
        self._returned[order_id] = after
        self._refunds[order_id].append(refund)
        if complete:
            order.status = "returned"
        return refund

    def get_refunds(self, order_id: str) -> list[Refund]:
        if order_id not in self._refunds:
            raise InvalidOrder(f"unknown order {order_id}")
        return list(self._refunds[order_id])

    def get_receipt(self, order_id: str) -> Receipt:
        try:
            return self._receipts[order_id]
        except KeyError:
            raise InvalidOrder(f"no receipt for {order_id}") from None
