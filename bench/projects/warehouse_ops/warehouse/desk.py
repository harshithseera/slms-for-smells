from dataclasses import dataclass

from warehouse.errors import UnknownOrder, WarehouseError
from warehouse.inventory import PickPlanner, ReplenishmentPlanner, StockLedger
from warehouse.shipping import CarrierLabeler, Packer


@dataclass
class Shipment:
    order_id: str
    tracking: str
    carrier: str
    cartons: int
    weight_kg: float
    cost: float


class FulfilmentDesk:
    def __init__(self):
        self.ledger = StockLedger()
        self.picker = PickPlanner()
        self.replenisher = ReplenishmentPlanner()
        self.packer = Packer()
        self.labeler = CarrierLabeler()
        self.ledger.replenisher = self.replenisher
        self.replenisher.picker = self.picker
        self.picker.ledger = self.ledger
        self.carriers = {}
        self.shipments = []

    def receive(self, sku, quantity, location):
        self.ledger.receive(sku, quantity, location)

    def submit_order(self, order_id, lines, carrier):
        self.labeler.check(carrier)
        self.picker.submit(order_id, lines)
        self.carriers[order_id] = carrier

    def pick_list(self, order_id):
        return self.picker.plan(order_id)

    def pick_and_pack_and_ship(self, order_id):
        if order_id not in self.picker.orders:
            if any(s.order_id == order_id for s in self.shipments):
                raise WarehouseError("already shipped " + order_id)
            raise UnknownOrder(order_id)
        picks = self.picker.plan(order_id)
        units = []
        for pick in picks:
            weight = self.ledger.weight(pick.sku)
            for _ in range(pick.quantity):
                units.append(weight)
        for pick in picks:
            self.ledger.take(pick.location, pick.sku, pick.quantity)
        cartons, total_weight = self.packer.pack(units)
        carrier = self.carriers[order_id]
        label = self.labeler.label(carrier, cartons, total_weight)
        shipment = Shipment(order_id, label.tracking, label.carrier, cartons, total_weight, label.cost)
        self.shipments.append(shipment)
        self.picker.close(order_id)
        del self.carriers[order_id]
        for sku in self.replenisher.points:
            self.replenisher.low_stock_alert(sku, self.ledger.on_hand(sku))
        return shipment
