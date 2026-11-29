from dataclasses import dataclass

from warehouse.errors import InsufficientStock, UnknownOrder, WarehouseError


@dataclass
class PickLine:
    location: str
    sku: str
    quantity: int


class StockLedger:
    def __init__(self):
        self.locations = {}
        self.weights = {}
        self.replenisher = None

    def receive(self, sku, quantity, location):
        if quantity <= 0:
            raise ValueError("quantity must be > 0")
        loc = self.locations.setdefault(location, {})
        loc[sku] = loc.get(sku, 0) + quantity

    def on_hand(self, sku):
        return sum(loc.get(sku, 0) for loc in self.locations.values())

    def holders(self, sku):
        return sorted((code, loc[sku]) for code, loc in self.locations.items() if loc.get(sku, 0) > 0)

    def weight(self, sku):
        return self.weights.get(sku, 1.0)

    def take(self, location, sku, quantity):
        loc = self.locations[location]
        loc[sku] -= quantity
        if loc[sku] == 0:
            del loc[sku]
        self.replenisher.low_stock_alert(sku, self.on_hand(sku))


class ReplenishmentPlanner:
    def __init__(self):
        self.points = {}
        self.alerts = []
        self.picker = None

    def set_point(self, sku, minimum, target):
        if minimum < 0 or target < minimum:
            raise ValueError("need 0 <= minimum <= target")
        self.points[sku] = (minimum, target)

    def low_stock_alert(self, sku, on_hand):
        point = self.points.get(sku)
        if point and on_hand < point[0] and sku not in self.alerts:
            self.alerts.append(sku)

    def needs(self):
        result = []
        for sku in sorted(self.points):
            minimum, target = self.points[sku]
            available = self.picker.available(sku)
            if available < minimum:
                result.append((sku, target - available))
        return result


class PickPlanner:
    def __init__(self):
        self.orders = {}
        self.ledger = None

    def submit(self, order_id, lines):
        if order_id in self.orders:
            raise WarehouseError("duplicate order " + order_id)
        if not lines or any(q <= 0 for q in lines.values()):
            raise ValueError("order needs lines with quantity > 0")
        self.orders[order_id] = dict(lines)

    def open_demand(self, sku):
        return sum(lines.get(sku, 0) for lines in self.orders.values())

    def available(self, sku):
        return self.ledger.on_hand(sku) - self.open_demand(sku)

    def plan(self, order_id):
        if order_id not in self.orders:
            raise UnknownOrder(order_id)
        picks = []
        for sku, wanted in sorted(self.orders[order_id].items()):
            if self.ledger.on_hand(sku) < wanted:
                raise InsufficientStock(sku)
            for code, qty in self.ledger.holders(sku):
                if wanted == 0:
                    break
                take = min(qty, wanted)
                picks.append(PickLine(code, sku, take))
                wanted -= take
        return picks

    def close(self, order_id):
        del self.orders[order_id]
