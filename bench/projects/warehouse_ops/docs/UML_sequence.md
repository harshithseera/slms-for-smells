# UML sequence

```mermaid
sequenceDiagram
    participant Client
    participant W as Warehouse
    participant FD as FulfilmentDesk
    participant PP as PickPlanner
    participant SL as StockLedger
    participant RP as ReplenishmentPlanner
    participant PK as Packer
    participant CL as CarrierLabeler

    Client->>W: submit_order(order_id, lines, carrier)
    W->>FD: submit_order(...)
    FD->>CL: check(carrier)
    FD->>PP: submit(order_id, lines)

    Client->>W: fulfil(order_id)
    W->>FD: pick_and_pack_and_ship(order_id)
    FD->>PP: plan(order_id)
    PP->>SL: on_hand(sku), holders(sku)
    PP-->>FD: pick lines
    loop each pick line
        FD->>SL: take(location, sku, quantity)
        SL->>RP: low_stock_alert(sku, on_hand)
    end
    FD->>PK: pack(unit_weights)
    PK-->>FD: cartons, weight
    FD->>CL: label(carrier, cartons, weight)
    CL-->>FD: Label
    FD->>PP: close(order_id)
    FD-->>W: Shipment
    W-->>Client: Shipment

    Client->>W: replenishment_needs()
    W->>RP: needs()
    RP->>PP: available(sku)
    PP->>SL: on_hand(sku)
```
