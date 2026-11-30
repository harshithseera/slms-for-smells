import pytest
from conftest import MUG, NOTEBOOK, PEN, RULES

from shop.checkout import CheckoutService
from shop.errors import InvalidOrder
from shop.orders import Order
from shop.pricing import Coupon, PricingEngine
from shop.shipping import ShippingCalculator


@pytest.fixture
def svc(inventory):
    coupons = [Coupon("C10", "percent", 10), Coupon("T10", "fixed", 10)]
    return CheckoutService(inventory, PricingEngine(RULES, coupons=coupons), ShippingCalculator())


def mugs(svc, qty=5, order_id="m1", code=None):
    o = Order(order_id, "Ada")
    o.add_line(MUG, qty)
    if code:
        o.apply_coupon(code)
    return o, svc.place_order(o)


def mixed(svc):
    """Gold tier, NB x10, PEN x10, MUG x5, coupon C10.

    subtotal 95.00; line discounts NB 4.00 + PEN 3.00; tier 4.40; coupon 8.36;
    discount 19.76; tax 15.05; total 90.29; shipping 12.79; grand total 103.08.
    """
    o = Order("x1", "Gus", tier="gold")
    o.add_line(NOTEBOOK, 10)
    o.add_line(PEN, 10)
    o.add_line(MUG, 5)
    o.apply_coupon("C10")
    return o, svc.place_order(o)


def check(refund, merchandise, tax, shipping, amount):
    assert (refund.merchandise, refund.tax, refund.shipping, refund.amount) == pytest.approx(
        (merchandise, tax, shipping, amount))


def test_simple_partial_return(svc, inventory):
    o, r = mugs(svc)
    assert r.grand_total == pytest.approx(55.99)
    refund = svc.return_items("m1", {"MUG": 2})
    assert (refund.order_id, refund.items) == ("m1", {"MUG": 2})
    check(refund, 16.0, 3.2, 0.0, 19.2)
    assert inventory.stock("MUG") == 17
    assert o.status == "placed"


def test_completing_return_refunds_shipping(svc, inventory):
    o, r = mugs(svc)
    first = svc.return_items("m1", {"MUG": 2})
    last = svc.return_items("m1", {"MUG": 3})
    check(last, 24.0, 4.8, 7.99, 36.79)
    assert first.amount + last.amount == pytest.approx(r.grand_total)
    assert o.status == "returned"
    assert inventory.stock("MUG") == 20


def test_return_with_line_tier_and_coupon_discounts(svc, inventory):
    o, r = mixed(svc)
    assert r.breakdown.discount == pytest.approx(19.76)
    assert r.grand_total == pytest.approx(103.08)
    # gross 20.00 - line 2.00 = 18.00; order discount 12.76 * 18 / 88 = 2.61; net 15.39
    refund = svc.return_items("x1", {"NB": 5})
    check(refund, 15.39, 3.08, 0.0, 18.47)
    assert inventory.stock("NB") == 5


def test_second_return_uses_cumulative_totals(svc):
    mixed(svc)
    svc.return_items("x1", {"NB": 5})
    # total returned NB 10 + PEN 10: gross 55.00 - line 7.00 = 48.00; order disc 6.96; net 41.04
    second = svc.return_items("x1", {"NB": 5, "PEN": 10})
    check(second, 25.65, 5.13, 0.0, 30.78)


def test_all_returns_add_up_to_grand_total(svc, inventory):
    o, r = mixed(svc)
    refunds = [svc.return_items("x1", {"NB": 5}),
               svc.return_items("x1", {"NB": 5, "PEN": 10})]
    last = svc.return_items("x1", {"MUG": 5})
    check(last, 34.2, 6.84, 12.79, 53.83)
    assert sum(x.amount for x in refunds + [last]) == pytest.approx(r.grand_total)
    assert o.status == "returned"
    assert (inventory.stock("NB"), inventory.stock("PEN"), inventory.stock("MUG")) == (10, 50, 20)


def test_line_discount_not_recomputed_for_smaller_quantity(svc):
    o = Order("p1", "Pat")
    o.add_line(PEN, 10)
    svc.place_order(o)  # 15.00, bulk 20% = 3.00, tax 2.40
    refund = svc.return_items("p1", {"PEN": 4})
    # gross 6.00 - 3.00 * 4 / 10 = 4.80, tax 0.96
    check(refund, 4.8, 0.96, 0.0, 5.76)


def test_coupon_refunded_in_proportion(svc):
    mugs(svc, code="T10")  # 40.00 - 10.00 coupon
    refund = svc.return_items("m1", {"MUG": 2})
    # gross 16.00, coupon share 10 * 16 / 40 = 4.00, net 12.00
    check(refund, 12.0, 2.4, 0.0, 14.4)


def test_invalid_returns_change_nothing(svc, inventory):
    o = Order("v1", "Vi")
    o.add_line(MUG, 3)
    o.add_line(NOTEBOOK, 2)
    svc.place_order(o)
    svc.return_items("v1", {"MUG": 2})
    bad = [{}, {"MUG": 0}, {"MUG": -1}, {"PEN": 1}, {"MUG": 2},
           {"NB": 1, "MUG": 1, "NB2": 1}, {"NB": 1, "MUG": 2}]
    for items in bad:
        with pytest.raises(InvalidOrder):
            svc.return_items("v1", items)
    with pytest.raises(InvalidOrder):
        svc.return_items("nope", {"MUG": 1})
    assert (inventory.stock("MUG"), inventory.stock("NB")) == (19, 8)
    assert len(svc.get_refunds("v1")) == 1
    assert o.status == "placed"
    svc.return_items("v1", {"MUG": 1, "NB": 2})
    assert o.status == "returned"


def test_cancelled_and_returned_orders_cannot_be_returned(svc):
    mugs(svc, order_id="a")
    svc.cancel("a")
    with pytest.raises(InvalidOrder):
        svc.return_items("a", {"MUG": 1})
    mugs(svc, qty=1, order_id="b")
    svc.return_items("b", {"MUG": 1})
    with pytest.raises(InvalidOrder):
        svc.return_items("b", {"MUG": 1})
    with pytest.raises(InvalidOrder):
        svc.cancel("b")


def test_cancel_after_partial_return_releases_only_the_rest(svc, inventory):
    o, _ = mugs(svc)
    svc.return_items("m1", {"MUG": 2})
    svc.cancel("m1")
    assert o.status == "cancelled"
    assert inventory.stock("MUG") == 20
    assert len(svc.get_refunds("m1")) == 1


def test_get_refunds(svc):
    mugs(svc)
    assert svc.get_refunds("m1") == []
    svc.return_items("m1", {"MUG": 1})
    svc.return_items("m1", {"MUG": 2})
    assert [x.items for x in svc.get_refunds("m1")] == [{"MUG": 1}, {"MUG": 2}]
    with pytest.raises(InvalidOrder):
        svc.get_refunds("unknown")
