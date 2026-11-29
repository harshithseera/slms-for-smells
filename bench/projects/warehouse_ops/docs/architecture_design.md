# Architecture Design

File tree:
```bash
├── warehouse
│   ├── __init__.py
│   ├── errors.py
│   ├── inventory.py
│   ├── shipping.py
│   ├── desk.py
│   ├── reports.py
│   └── api.py
```

Layering (a module only imports modules listed before it):
`errors` → `inventory`, `shipping` → `desk` → `reports` → `api`.

`errors.py`: `WarehouseError`, `InsufficientStock`, `UnknownOrder` (the latter two subclass `WarehouseError`).

`inventory.py`: `PickLine` (dataclass), `StockLedger`, `ReplenishmentPlanner`, `PickPlanner`. The three
planners/ledgers hold references to each other (`StockLedger.replenisher`, `ReplenishmentPlanner.picker`,
`PickPlanner.ledger`), which are assigned after construction by `FulfilmentDesk`.

`shipping.py`: `Label` (dataclass), `Packer`, `CarrierLabeler`.

`desk.py`: `Shipment` (dataclass) and `FulfilmentDesk`, which builds and wires all of the above and
carries an order through picking, packing and labelling in `pick_and_pack_and_ship`.

`reports.py`: `WaveRunner`, `ShiftReport`, `DockDoor`, `Dashboard`; each takes a `FulfilmentDesk`.

`api.py`: `Warehouse`, the facade that callers use.
