from warehouse.desk import FulfilmentDesk
from warehouse.reports import Dashboard, DockDoor, ShiftReport, WaveRunner


class Warehouse:
    def __init__(self):
        self.desk = FulfilmentDesk()
        self.waves = WaveRunner(self.desk)
        self.report_view = ShiftReport(self.desk)
        self.dock = DockDoor(self.desk)
        self.dashboard = Dashboard(self.desk)

    def receive(self, sku, quantity, location):
        self.desk.receive(sku, quantity, location)

    def set_weight(self, sku, kg):
        self.desk.ledger.weights[sku] = kg

    def set_reorder_point(self, sku, minimum, target):
        self.desk.replenisher.set_point(sku, minimum, target)

    def submit_order(self, order_id, lines, carrier="ground"):
        self.desk.submit_order(order_id, lines, carrier)

    def pick_list(self, order_id):
        return [(p.location, p.sku, p.quantity) for p in self.desk.pick_list(order_id)]

    def fulfil(self, order_id):
        return self.desk.pick_and_pack_and_ship(order_id)

    def fulfil_wave(self, order_ids):
        return self.waves.run(order_ids)

    def on_hand(self, sku):
        return self.desk.ledger.on_hand(sku)

    def location_stock(self, location):
        return dict(self.desk.ledger.locations.get(location, {}))

    def replenishment_needs(self):
        return self.desk.replenisher.needs()

    def low_stock_alerts(self):
        return self.dashboard.low_stock()

    def shipped_orders(self):
        return [s.order_id for s in self.desk.shipments]

    def manifest(self, carrier):
        return self.dock.manifest(carrier)

    def report(self):
        return self.report_view.summary()
