from datetime import datetime


class FeePolicy:
    def __init__(self, discount_percent=10.0, senior_age=65):
        self.discount_percent = discount_percent
        self.senior_age = senior_age

    def price(self, base_fee, age, urgent):
        amount = base_fee
        if age >= self.senior_age:
            amount = amount * (1 - self.discount_percent / 100)
        if urgent:
            amount = amount * 1.2
        return round(amount, 2)

    def cancellation_fee(self, price, start, now):
        hours = (start - now).total_seconds() / 3600
        if hours >= 24:
            return 0.0
        if hours >= 2:
            return round(price * 0.25, 2)
        return round(price * 0.5, 2)
