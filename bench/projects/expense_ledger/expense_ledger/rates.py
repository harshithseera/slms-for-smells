from .errors import UnknownCurrency


class CurrencyConverter:
    def __init__(self, rates):
        self.rates = dict(rates)

    def has(self, currency):
        return currency in self.rates

    def convert(self, amount, source, target):
        for c in (source, target):
            if not self.has(c):
                raise UnknownCurrency(c)
        return round(amount * self.rates[source] / self.rates[target], 2)


class TaxCalculator:
    def __init__(self, tax_rate, commission_rate):
        self.tax_rate = tax_rate
        self.commission_rate = commission_rate

    def tax(self, amount):
        return round(amount * self.tax_rate, 2)

    def commission(self, amount):
        return round(amount * self.commission_rate, 2)
