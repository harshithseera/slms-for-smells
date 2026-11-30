# Feature 1: Coupons

A customer can apply one coupon code to an open order. The pricing engine knows a list of
coupons and turns the code into an extra discount. Everything in the original docs stays
as is, except where this spec says otherwise.

## Public names

### `shop/errors.py`
- `InvalidCoupon(ShopError)`.

### `shop/pricing.py`
- `Coupon(code, kind, value, min_subtotal=0.0)`, a dataclass with those four attributes.
  - `code`: str. `kind`: `"percent"` or `"fixed"`. `value`: float. `min_subtotal`: float.
  - Creating a coupon raises `ValueError` if `kind` is neither `"percent"` nor `"fixed"`,
    if `value <= 0`, or if `kind == "percent"` and `value > 100`.
- `PricingEngine(rules=None, tax_rate=0.2, coupons=None)`: new third parameter `coupons`, a
  list of `Coupon` (`None` means no coupons). If two coupons share a code, the later one in
  the list is used.
- `PriceBreakdown` gets a fifth field `coupon_discount` (float, default `0.0`), after
  `total`. The first four fields are unchanged.

### `shop/orders.py`
- `Order.coupon_code`: public attribute, `None` for a new order.
- `Order.apply_coupon(code)`: sets `coupon_code` to `code`, replacing any earlier code. If
  the order status is not `"open"` it raises `InvalidOrder` and changes nothing. The code
  is not checked here.

## Pricing with a coupon

`PricingEngine.price(order)` follows the original steps 1-3 (subtotal, line discounts, tier
discount; an unknown tier still raises `ValueError` first). Then:

4. `before_coupon` = line discounts + tier discount, rounded to 2 decimals.
5. `base` = `subtotal − before_coupon`, rounded to 2 decimals.
6. If `order.coupon_code` is `None`, `coupon_discount` = `0.0`. Otherwise:
   - if no coupon in the engine has that code, or `base < min_subtotal` of that coupon,
     raise `InvalidCoupon` (a `base` equal to `min_subtotal` is accepted);
   - `"percent"`: `coupon_discount` = `base × value / 100`, rounded to 2 decimals;
   - `"fixed"`: `coupon_discount` = the smaller of `value` and `base`, rounded to
     2 decimals (the coupon never makes the order negative).
7. `discount` = `before_coupon + coupon_discount`, rounded to 2 decimals. So `discount`
   includes the coupon.
8. `tax` and `total` are computed from `subtotal` and `discount` exactly as in the PRD
   (steps 5 and 6). Shipping, `Receipt`, and invoices use `discount` as before, so the
   coupon also counts for the free-shipping threshold and appears in the `Discount:` line.

Without a coupon every result is identical to before.

## Checkout

`CheckoutService.place_order(order)` checks, in this order: the order has lines and is
`"open"` (`InvalidOrder`); stock can be reserved (`OutOfStock`); the order can be priced.
If pricing raises `InvalidCoupon`, all stock reserved for this order is released again,
the order stays `"open"` with its coupon code, and `InvalidCoupon` is raised. The customer
can then call `apply_coupon` again and place the order.
