from dataclasses import dataclass

from warehouse.errors import WarehouseError

CARTON_LIMIT_KG = 10.0
RATES = {"ground": ("GND", 5.0, 1.2), "air": ("AIR", 12.0, 3.5)}


@dataclass
class Label:
    tracking: str
    carrier: str
    cost: float


class Packer:
    def pack(self, unit_weights):
        cartons, current, total = 0, 0.0, 0.0
        for w in unit_weights:
            if w > CARTON_LIMIT_KG:
                raise WarehouseError("unit too heavy for a carton")
            if cartons == 0 or current + w > CARTON_LIMIT_KG:
                cartons += 1
                current = 0.0
            current += w
            total += w
        return cartons, round(total, 2)


class CarrierLabeler:
    def __init__(self):
        self.counter = 0

    def check(self, carrier):
        if carrier not in RATES:
            raise ValueError("unknown carrier " + carrier)

    def label(self, carrier, cartons, weight_kg):
        self.check(carrier)
        prefix, base, per_kg = RATES[carrier]
        self.counter += 1
        return Label(f"{prefix}-{self.counter:06d}", carrier, round(base * cartons + per_kg * weight_kg, 2))
