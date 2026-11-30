def parcel_weight(lines) -> float:
    return round(sum(line.product.weight_kg * line.quantity for line in lines), 3)


def _is_free(free_over: float, amount: float) -> bool:
    return amount >= free_over


class ShippingCalculator:
    def __init__(self, base_fee: float = 4.99, per_kg: float = 1.5, free_over: float = 100.0):
        self.base_fee = base_fee
        self.per_kg = per_kg
        self.free_over = free_over

    def cost(self, weight_kg: float, amount: float) -> float:
        if _is_free(self.free_over, amount):
            return 0.0
        return round(self.base_fee + self.per_kg * weight_kg, 2)
