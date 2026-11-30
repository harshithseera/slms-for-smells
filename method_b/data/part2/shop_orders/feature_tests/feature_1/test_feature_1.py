import pytest
from conftest import MUG, NOTEBOOK, RULES

from shop.checkout import CheckoutService
from shop.errors import InvalidCoupon, InvalidOrder, ShopError
from shop.invoices import render_text
from shop.orders import Order
from shop.pricing import Coupon, PricingEngine
from shop.shipping import ShippingCalculator


def engine(*coupons):
    return PricingEngine(RULES, coupons=list(coupons))


def mug_order(qty, code=None, tier="standard"):
    o = Order("c1", "Ada", tier=tier)
    o.add_line(MUG, qty)
    if code is not None:
        o.apply_coupon(code)
    return o


def test_percent_coupon_and_receipt(inventory):
    svc = CheckoutService(inventory, engine(Coupon("SAVE10", "percent", 10)), ShippingCalculator())
    o = mug_order(5, "SAVE10")
    r = svc.place_order(o)
    b = r.breakdown
    assert (b.subtotal, b.discount, b.coupon_discount) == pytest.approx((40.0, 4.0, 4.0))
    assert (b.tax, b.total) == pytest.approx((7.2, 43.2))
    assert r.shipping == pytest.approx(7.99)
    assert r.grand_total == pytest.approx(51.19)


def test_fixed_coupon():
    b = engine(Coupon("FIVE", "fixed", 5)).price(mug_order(5, "FIVE"))
    assert (b.discount, b.coupon_discount, b.tax, b.total) == pytest.approx((5.0, 5.0, 7.0, 42.0))


def test_fixed_coupon_capped_at_base():
    b = engine(Coupon("BIG", "fixed", 20)).price(mug_order(1, "BIG"))
    assert (b.coupon_discount, b.discount, b.tax, b.total) == pytest.approx((8.0, 8.0, 0.0, 0.0))


def test_coupon_applies_after_rules_and_tier():
    o = Order("c2", "Gus", tier="gold")
    o.add_line(NOTEBOOK, 10)
    o.apply_coupon("P10")
    b = engine(Coupon("P10", "percent", 10)).price(o)
    # 40.00 - 4.00 (category) - 1.80 (gold) = 34.20; coupon 10% = 3.42
    assert b.coupon_discount == pytest.approx(3.42)
    assert b.discount == pytest.approx(9.22)
    assert (b.tax, b.total) == pytest.approx((6.16, 36.94))


def test_min_subtotal_boundary():
    ok = engine(Coupon("MIN", "percent", 10, min_subtotal=40.0)).price(mug_order(5, "MIN"))
    assert ok.coupon_discount == pytest.approx(4.0)
    with pytest.raises(InvalidCoupon):
        engine(Coupon("MIN", "percent", 10, min_subtotal=40.01)).price(mug_order(5, "MIN"))


def test_unknown_coupon_leaves_stock_and_order_untouched(inventory):
    svc = CheckoutService(inventory, engine(Coupon("SAVE10", "percent", 10)), ShippingCalculator())
    o = mug_order(2, "NOPE")
    with pytest.raises(InvalidCoupon):
        svc.place_order(o)
    assert inventory.stock("MUG") == 20
    assert o.status == "open"
    o.apply_coupon("SAVE10")
    r = svc.place_order(o)
    assert r.grand_total == pytest.approx(23.47)
    assert inventory.stock("MUG") == 18


def test_no_coupon_behaves_as_before():
    o = mug_order(5)
    assert o.coupon_code is None
    b = engine(Coupon("SAVE10", "percent", 10)).price(o)
    assert (b.subtotal, b.discount, b.tax, b.total, b.coupon_discount) == pytest.approx(
        (40.0, 0.0, 8.0, 48.0, 0.0))


def test_coupon_validation_and_error_type():
    assert issubclass(InvalidCoupon, ShopError)
    for args in [("X", "bogus", 5), ("X", "fixed", 0), ("X", "percent", -1), ("X", "percent", 100.5)]:
        with pytest.raises(ValueError):
            Coupon(*args)
    assert Coupon("X", "percent", 100).min_subtotal == 0.0


def test_apply_coupon_only_while_open(inventory):
    svc = CheckoutService(inventory, engine(Coupon("SAVE10", "percent", 10)), ShippingCalculator())
    o = mug_order(1)
    o.apply_coupon("A")
    o.apply_coupon("SAVE10")
    assert o.coupon_code == "SAVE10"
    svc.place_order(o)
    with pytest.raises(InvalidOrder):
        o.apply_coupon("A")
    assert o.coupon_code == "SAVE10"


def test_coupon_counts_for_free_shipping_threshold(inventory):
    svc = CheckoutService(inventory, engine(Coupon("FIVE", "fixed", 5)), ShippingCalculator())
    r = svc.place_order(mug_order(13, "FIVE"))
    # 104.00 - 5.00 = 99.00 < 100, so shipping is charged: 4.99 + 1.5 * 5.2
    assert r.shipping == pytest.approx(12.79)
    assert r.breakdown.total == pytest.approx(118.8)
    assert r.grand_total == pytest.approx(131.59)
    # the same order without a coupon: 104.00 >= 100 ships free
    inventory.restock("MUG", 20)
    second = mug_order(13)
    second.order_id = "c3"
    assert svc.place_order(second).shipping == 0.0


def test_invoice_shows_coupon_in_discount(inventory):
    svc = CheckoutService(inventory, engine(Coupon("SAVE10", "percent", 10)), ShippingCalculator())
    o = mug_order(5, "SAVE10")
    text = render_text(o, svc.place_order(o))
    assert text.split("\n") == ["Order c1", "Mug x5 @ 8.00 = 40.00", "Subtotal: 40.00",
                                "Discount: -4.00", "Tax: 7.20", "Shipping: 7.99", "Total: 51.19"]
