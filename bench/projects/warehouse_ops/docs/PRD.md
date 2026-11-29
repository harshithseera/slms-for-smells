# Product Requirements Document: Warehouse Order Fulfilment

## 1. Overview
A Python package (`warehouse`) for a small distribution centre. It tracks stock by shelf location, turns
customer orders into pick lists, packs picked units into cartons, issues carrier labels and shipments, and
reports which products need replenishing. Everything is in memory; there is no UI, network or database.

## 2. Goals
- Never ship an order the shelves cannot cover, and leave stock untouched when an order fails.
- Make picking predictable so that pickers walk locations in a fixed order.
- Give the dock and the shift lead simple views: manifests, a shift summary and low-stock alerts.

## 3. Constraints
- Python 3.12, standard library only; fully deterministic (no clock, no randomness).
- Weights are kilograms, money amounts are `float`s rounded to 2 decimals.

## 4. Functional requirements

### 4.1 Errors (`warehouse/errors.py`)
`WarehouseError` is the base class of `InsufficientStock` and `UnknownOrder`.

### 4.2 Stock
- Stock is kept per location code (a string such as `"A-01"`) and SKU. `receive(sku, quantity, location)`
  adds stock; a location is created on first use; `quantity <= 0` raises `ValueError`.
- Every SKU weighs 1.0 kg per unit unless `set_weight(sku, kg)` says otherwise.
- `on_hand(sku)` is the total across all locations.
- `location_stock(location)` returns a new `dict` of sku -> quantity (only quantities > 0; empty for an
  unknown location).

### 4.3 Orders and pick lists
- `submit_order(order_id, lines, carrier="ground")`: `lines` is a dict sku -> quantity. A duplicate order id
  raises `WarehouseError`; empty `lines` or any quantity <= 0 raises `ValueError`; a carrier other than
  `"ground"` or `"air"` raises `ValueError`.
- `pick_list(order_id)` returns a list of `(location, sku, quantity)` tuples. SKUs are visited in ascending
  order; within a SKU, locations are visited in ascending location code and each is emptied before the next
  is used, until the quantity is covered. Unknown order id -> `UnknownOrder`; if a SKU's total on-hand is
  below the quantity ordered -> `InsufficientStock`.

### 4.4 Fulfilment
`fulfil(order_id)` picks, packs and ships an order and returns a shipment with the attributes `order_id`,
`tracking`, `carrier`, `cartons` (int), `weight_kg` and `cost`.
1. Errors as for `pick_list`; an order that was already shipped raises `WarehouseError`. On any error stock
   is unchanged.
2. The picked quantities are removed from their locations.
3. Packing: units are taken in pick-list order (one unit at a time) and placed in the current carton until
   adding the next unit would exceed 10.0 kg, then a new carton is started (the first unit always opens the
   first carton). A single unit heavier than 10.0 kg raises `WarehouseError`. `weight_kg` is the sum of unit
   weights rounded to 2 decimals.
4. Rates: `ground` costs 5.00 per carton plus 1.20 per kg; `air` costs 12.00 per carton plus 3.50 per kg;
   `cost` is rounded to 2 decimals.
5. Tracking numbers are `GND-` or `AIR-` (by carrier) followed by a six-digit, zero-padded counter that is
   shared by both carriers and starts at 1 (for example `GND-000001`, then `AIR-000002`).
6. The order is no longer open and appears in `shipped_orders()` in shipping order.

`fulfil_wave(order_ids)` fulfils the orders in the given sequence and returns the list of shipments; the
first error is raised and orders already shipped in the wave stay shipped.

### 4.5 Replenishment and views
- `set_reorder_point(sku, minimum, target)`: needs `0 <= minimum <= target`, otherwise `ValueError`.
- `replenishment_needs()` returns `(sku, quantity)` tuples sorted by SKU for every SKU with a reorder point
  whose available stock is below its minimum, where available = on-hand minus the quantity of that SKU in
  all submitted but not yet shipped orders, and quantity = target minus available.
- `low_stock_alerts()` returns the SKUs, without duplicates and in the order first raised, whose on-hand
  total fell below their minimum right after a pick or at the end of a fulfilment.
- `manifest(carrier)` returns the tracking numbers of shipped orders of that carrier in shipping order.
- `report()` returns `"shipped=<orders> cartons=<cartons> cost=<total cost with 2 decimals>"` over all
  shipments so far.

## Public API
- `warehouse.api.Warehouse` with `receive`, `set_weight`, `set_reorder_point`, `submit_order`, `pick_list`,
  `fulfil`, `fulfil_wave`, `on_hand`, `location_stock`, `replenishment_needs`, `low_stock_alerts`,
  `shipped_orders`, `manifest` and `report`
- `warehouse.errors.WarehouseError`, `warehouse.errors.InsufficientStock`, `warehouse.errors.UnknownOrder`

Importable names: `Warehouse`, `WarehouseError`, `InsufficientStock`, `UnknownOrder`.
