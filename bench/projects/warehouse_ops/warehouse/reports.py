from warehouse.desk import FulfilmentDesk


class WaveRunner:
    def __init__(self, desk: FulfilmentDesk):
        self.desk = desk

    def run(self, order_ids):
        return [self.desk.pick_and_pack_and_ship(oid) for oid in order_ids]


class ShiftReport:
    def __init__(self, desk: FulfilmentDesk):
        self.desk = desk

    def summary(self):
        ships = self.desk.shipments
        cost = sum(s.cost for s in ships)
        return f"shipped={len(ships)} cartons={sum(s.cartons for s in ships)} cost={cost:.2f}"


class DockDoor:
    def __init__(self, desk: FulfilmentDesk):
        self.desk = desk

    def manifest(self, carrier):
        return [s.tracking for s in self.desk.shipments if s.carrier == carrier]


class Dashboard:
    def __init__(self, desk: FulfilmentDesk):
        self.desk = desk

    def low_stock(self):
        return list(self.desk.replenisher.alerts)
