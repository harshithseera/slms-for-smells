# UML class

```mermaid
classDiagram
    class WarehouseError {
    }
    class InsufficientStock {
    }
    class UnknownOrder {
    }
    WarehouseError <|-- InsufficientStock
    WarehouseError <|-- UnknownOrder

    class PickLine {
        +location str
        +sku str
        +quantity int
    }
    class StockLedger {
        +locations dict
        +weights dict
        +replenisher ReplenishmentPlanner
        +receive(sku str, quantity int, location str)
        +on_hand(sku str) int
        +holders(sku str) list
        +weight(sku str) float
        +take(location str, sku str, quantity int)
    }
    class ReplenishmentPlanner {
        +points dict
        +alerts list
        +picker PickPlanner
        +set_point(sku str, minimum int, target int)
        +low_stock_alert(sku str, on_hand int)
        +needs() list
    }
    class PickPlanner {
        +orders dict
        +ledger StockLedger
        +submit(order_id str, lines dict)
        +open_demand(sku str) int
        +available(sku str) int
        +plan(order_id str) list
        +close(order_id str)
    }
    class Label {
        +tracking str
        +carrier str
        +cost float
    }
    class Packer {
        +pack(unit_weights list) tuple
    }
    class CarrierLabeler {
        +counter int
        +check(carrier str)
        +label(carrier str, cartons int, weight_kg float) Label
    }
    class Shipment {
        +order_id str
        +tracking str
        +carrier str
        +cartons int
        +weight_kg float
        +cost float
    }
    class FulfilmentDesk {
        +carriers dict
        +shipments list
        +receive(sku str, quantity int, location str)
        +submit_order(order_id str, lines dict, carrier str)
        +pick_list(order_id str) list
        +pick_and_pack_and_ship(order_id str) Shipment
    }
    class WaveRunner {
        +run(order_ids list) list
    }
    class ShiftReport {
        +summary() str
    }
    class DockDoor {
        +manifest(carrier str) list
    }
    class Dashboard {
        +low_stock() list
    }
    class Warehouse {
        +receive(sku str, quantity int, location str)
        +set_weight(sku str, kg float)
        +set_reorder_point(sku str, minimum int, target int)
        +submit_order(order_id str, lines dict, carrier str)
        +pick_list(order_id str) list
        +fulfil(order_id str) Shipment
        +fulfil_wave(order_ids list) list
        +on_hand(sku str) int
        +location_stock(location str) dict
        +replenishment_needs() list
        +low_stock_alerts() list
        +shipped_orders() list
        +manifest(carrier str) list
        +report() str
    }

    StockLedger --> ReplenishmentPlanner
    ReplenishmentPlanner --> PickPlanner
    PickPlanner --> StockLedger
    PickPlanner ..> PickLine
    CarrierLabeler ..> Label
    FulfilmentDesk --> StockLedger
    FulfilmentDesk --> PickPlanner
    FulfilmentDesk --> ReplenishmentPlanner
    FulfilmentDesk --> Packer
    FulfilmentDesk --> CarrierLabeler
    FulfilmentDesk ..> Shipment
    WaveRunner --> FulfilmentDesk
    ShiftReport --> FulfilmentDesk
    DockDoor --> FulfilmentDesk
    Dashboard --> FulfilmentDesk
    Warehouse --> FulfilmentDesk
    Warehouse --> WaveRunner
    Warehouse --> ShiftReport
    Warehouse --> DockDoor
    Warehouse --> Dashboard
```
