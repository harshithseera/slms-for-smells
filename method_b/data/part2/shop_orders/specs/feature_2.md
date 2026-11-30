# Feature 2: Partial returns and refunds

Builds on feature 1 (coupons). A customer can return some units of a placed order and gets
a refund. Everything in the original docs and in `feature_1.md` stays as is, except where
this spec says otherwise.

## Public names

### `shop/checkout.py`
- `Refund`, a dataclass with attributes `order_id` (str), `items` (dict sku → quantity
  returned in this return), `merchandise` (float), `tax` (float), `shipping` (float),
  `amount` (float).
- `CheckoutService.return_items(order_id, items)` → `Refund`. `items` is a dict mapping SKU
  to the number of units returned.
- `CheckoutService.get_refunds(order_id)` → list of `Refund`, oldest first (a new list
  each call). It is empty for a placed order with no returns. An order id that was never
  placed raises `InvalidOrder`. Cancelled and fully returned orders still list their refunds.

### Order status
A new status `"returned"` exists: an order gets it when every unit of every line has been
returned. A partial return leaves the status `"placed"`.

## `return_items(order_id, items)`

Errors (all `InvalidOrder`; when any is raised nothing changes: no stock, status or refund
record):
- the order id is unknown, or the order is not `"placed"` (so cancelled and fully returned
  orders cannot be returned);
- `items` is empty;
- a SKU is not a line of the order;
- a quantity is ≤ 0;
- a quantity is more than the units of that SKU not yet returned (ordered quantity minus
  units returned in earlier returns).

Otherwise the units go back into stock (`Inventory.release`), the return is remembered, and
the refund is computed as below. Order lines and the original receipt are never changed.

## Refund calculation

Let `n_i` be the ordered quantity of line `i`, `price_i` its unit price, `d_i` the line
discount it got when the order was placed (PRD step 2: the largest rule discount of the
full line, rounded to 2 decimals), and `r_i` the units of line `i` returned **in total so
far, including this return**. Let `b` be the receipt's `PriceBreakdown`, and `rate` the
pricing engine's `tax_rate`. All rounding is to 2 decimals.

Cumulative values for a set of total returned units `r`:
1. `gross` = sum over lines of `round(price_i × r_i)`, rounded.
2. `line_disc` = sum over lines of `round(d_i × r_i / n_i)`, rounded. A line discount is
   refunded pro rata per unit, using the discount the customer actually got. It is never
   recomputed for the smaller quantity (a bulk discount stays even if the remaining
   quantity is below the bulk minimum).
3. `L` = sum of all `d_i`, rounded. `base` = `b.subtotal − L`, rounded.
   `O` = `b.discount − L`, rounded: the order-level discount, i.e. tier discount plus
   coupon discount, as given at placement.
4. `net1` = `gross − line_disc`, rounded.
5. `order_disc` = `O × net1 / base`, rounded (`0.0` if `base` is `0`). Tier discount and
   coupon are therefore refunded in proportion to the discounted value of the returned
   goods.
6. `net` = `net1 − order_disc`, rounded. `tax_total` = `rate × net`, rounded.
7. Special case: if every unit of every line is returned, `net` = `b.subtotal − b.discount`
   (rounded) and `tax_total` = `b.tax`.

Let `(net_before, tax_before)` be these values for the units returned before this return
(`0.0, 0.0` if none) and `(net_after, tax_after)` for the total including this return.
The refund is:
- `merchandise` = `net_after − net_before`, rounded;
- `tax` = `tax_after − tax_before`, rounded;
- `shipping` = the receipt's `shipping` if this return brings the total returned to every
  unit of the order, otherwise `0.0`. Shipping is never refunded for a partial return and
  is refunded once, with the return that completes the order;
- `amount` = `merchandise + tax + shipping`, rounded.

So the refunds of all returns of an order add up exactly to `receipt.grand_total` once
everything is returned.

## Cancellation

`cancel(order_id)` keeps its behaviour for orders without returns. For a `"placed"` order
with earlier partial returns it releases only the units not yet returned (`n_i − r_i` per
line), so returned units are not restocked twice. Cancelling does not create a refund. A
`"returned"` order cannot be cancelled (`InvalidOrder`, as it is not `"placed"`).
