from dataclasses import dataclass
from typing import Dict, List
from shop.errors import InvalidOrder, OutOfStock, InvalidCoupon
from shop.orders import Order
from shop.pricing import PriceBreakdown, PricingEngine
from shop.products import Inventory
from shop.shipping import ShippingCalculator, parcel_weight

_MONEY_DIGITS = 2


def _line_map(order: Order) -> dict:
    return {line.product.sku: line for line in order.lines}


def _refund_amount(merchandise: float, tax: float, shipping: float) -> float:
    return round(merchandise + tax + shipping, _MONEY_DIGITS)


@dataclass
class Receipt:
    order_id: str
    breakdown: PriceBreakdown
    shipping: float
    grand_total: float


@dataclass
class Refund:
    order_id: str
    items: Dict[str, int]
    merchandise: float
    tax: float
    shipping: float
    amount: float


class CheckoutService:
    def __init__(self, inventory: Inventory, pricing: PricingEngine, shipping: ShippingCalculator):
        self.inventory = inventory
        self.pricing = pricing
        self.shipping = shipping
        self._receipts: Dict[str, Receipt] = {}
        self._order_reservations: Dict[str, List[tuple[str, int]]] = {}
        self._orders: Dict[str, Order] = {}
        self._refunds: Dict[str, List[Refund]] = {}
        self._returned_quantities: Dict[str, Dict[str, int]] = {}
        # Store individual line discounts per order when placed
        self._line_discounts: Dict[str, Dict[str, float]] = {}

    def place_order(self, order: Order) -> Receipt:
        if not order.lines or order.status != "open":
            raise InvalidOrder("Order must be open and have at least one line")

        reserved: List[tuple[str, int]] = []
        try:
            for line in order.lines:
                self.inventory.reserve(line.product.sku, line.quantity)
                reserved.append((line.product.sku, line.quantity))
        except OutOfStock:
            self._give_back(reserved, {}, False)
            raise

        try:
            breakdown = self.pricing.price(order)
            merchandise_value = round(breakdown.subtotal - breakdown.discount, 2)
            weight = parcel_weight(order.lines)
            if merchandise_value >= self.shipping.free_over:
                shipping_cost = 0.0
            else:
                shipping_cost = round(self.shipping.base_fee + self.shipping.per_kg * weight, 2)
            grand_total = round(breakdown.total + shipping_cost, 2)

            # Calculate individual line discounts for refunds later
            line_discs = {}
            for line in order.lines:
                best_d = 0.0
                for rule in self.pricing.rules:
                    d = rule.discount_for(line)
                    if d > best_d:
                        best_d = d
                line_discs[line.product.sku] = best_d
            self._line_discounts[order.order_id] = line_discs

            order.status = "placed"
            receipt = Receipt(
                order_id=order.order_id,
                breakdown=breakdown,
                shipping=shipping_cost,
                grand_total=grand_total,
            )
            self._receipts[order.order_id] = receipt
            self._order_reservations[order.order_id] = reserved
            self._orders[order.order_id] = order
            self._refunds[order.order_id] = []
            self._returned_quantities[order.order_id] = {line.product.sku: 0 for line in order.lines}
            return receipt
        except InvalidCoupon:
            self._give_back(reserved, {}, False)
            raise
        except Exception:
            self._give_back(reserved, {}, False)
            raise

    def _give_back(self, reservations: List[tuple[str, int]], returned_map: Dict[str, int], net_of_returns: bool) -> None:
        for sku, qty in reservations:
            if net_of_returns:
                to_release = qty - returned_map.get(sku, 0)
                if to_release > 0:
                    self.inventory.release(sku, to_release)
            else:
                self.inventory.release(sku, qty)

    def _make_refund(self, order_id: str, items: Dict[str, int], merchandise: float,
                     tax: float, shipping: float, amount: float) -> Refund:
        return Refund(
            order_id=order_id,
            items=items.copy(),
            merchandise=merchandise,
            tax=tax,
            shipping=shipping,
            amount=amount,
        )

    def _full_return_amounts(self, order_id: str) -> tuple[float, float]:
        net = round(self._receipts[order_id].breakdown.subtotal - self._receipts[order_id].breakdown.discount, 2)
        return net, self._receipts[order_id].breakdown.tax

    def cancel(self, order_id: str) -> None:
        if order_id not in self._receipts or self._orders.get(order_id).status != "placed":
            raise InvalidOrder(f"Unknown or unplaced order id: {order_id}")

        order = self._orders.get(order_id)
        returned_map = self._returned_quantities.get(order_id, {})
        reservations = self._order_reservations.pop(order_id, None)
        
        if reservations:
            self._give_back(reservations, returned_map, True)

        if order:
            order.status = "cancelled"
        
        self._receipts.pop(order_id, None)

    def get_receipt(self, order_id: str) -> Receipt:
        receipt = self._receipts.get(order_id)
        if not receipt:
            raise InvalidOrder(f"Receipt not found for order id: {order_id}")
        return receipt

    def get_refunds(self, order_id: str) -> List[Refund]:
        if order_id not in self._orders:
            raise InvalidOrder(f"Unknown order id: {order_id}")
        return list(self._refunds.get(order_id, []))

    def return_items(self, order_id: str, items: Dict[str, int]) -> Refund:
        order = self._orders.get(order_id)
        if not order or order.status != "placed":
            raise InvalidOrder(f"Order {order_id} cannot be returned.")
        if not items:
            raise InvalidOrder("No items provided for return.")

        order_line_map = _line_map(order)
        returned_map = self._returned_quantities.get(order_id, {})

        for sku, qty in items.items():
            if sku not in order_line_map:
                raise InvalidOrder(f"SKU {sku} is not part of the order.")
            if qty <= 0:
                raise InvalidOrder("Return quantity must be greater than 0.")
            max_returnable = order_line_map[sku].quantity - returned_map.get(sku, 0)
            if qty > max_returnable:
                raise InvalidOrder(f"Cannot return {qty} of {sku}; max returnable is {max_returnable}.")

        # Calculate refund values
        def compute_cumulative_values(r_dict):
            gross = 0.0
            line_disc_sum = 0.0
            line_discs = self._line_discounts[order_id]
            
            for line in order.lines:
                sku = line.product.sku
                n_i = line.quantity
                r_i = r_dict.get(sku, 0)
                price_i = line.product.unit_price
                d_i = line_discs.get(sku, 0.0)

                gross += round(price_i * r_i, 2)
                if n_i > 0:
                    line_disc_sum += round(d_i * r_i / n_i, 2)
            
            gross = round(gross, 2)
            line_disc_sum = round(line_disc_sum, 2)

            b = self._receipts[order_id].breakdown
            L = round(sum(line_discs.values()), 2)
            base = round(b.subtotal - L, 2)
            O = round(b.discount - L, 2)

            net1 = round(gross - line_disc_sum, 2)
            order_disc = round(O * net1 / base, 2) if base > 0 else 0.0
            net = round(net1 - order_disc, 2)
            
            rate = self.pricing.tax_rate
            tax_total = round(rate * net, 2)

            # Check if all units are returned
            all_returned = True
            for line in order.lines:
                if r_dict.get(line.product.sku, 0) < line.quantity:
                    all_returned = False
                    break

            if all_returned:
                net, tax_total = self._full_return_amounts(order_id)

            return net, tax_total, all_returned

        # Before return state
        net_before, tax_before, _ = compute_cumulative_values(returned_map)

        # New state including this return
        new_returned_map = returned_map.copy()
        for sku, qty in items.items():
            new_returned_map[sku] = new_returned_map.get(sku, 0) + qty

        net_after, tax_after, all_returned = compute_cumulative_values(new_returned_map)

        merchandise = round(net_after - net_before, 2)
        tax = round(tax_after - tax_before, 2)

        # Shipping logic: refunded once when fully returned
        # Check if it was NOT fully returned before, but IS fully returned now
        was_all_returned = True
        for line in order.lines:
            if returned_map.get(line.product.sku, 0) < line.quantity:
                was_all_returned = False
                break

        shipping_refund = 0.0
        if all_returned and not was_all_returned:
            shipping_refund = self._receipts[order_id].shipping

        amount = _refund_amount(merchandise, tax, shipping_refund)

        # Execute changes
        for sku, qty in items.items():
            self.inventory.release(sku, qty)
            returned_map[sku] = new_returned_map[sku]

        if all_returned:
            order.status = "returned"

        refund = self._make_refund(order_id, items, merchandise, tax, shipping_refund, amount)
        self._refunds[order_id].append(refund)
        return refund
