from .ledger import LedgerManager
from .rates import CurrencyConverter, TaxCalculator


class ExpenseService:
    def __init__(self, rates, tax_rate=0.1, commission_rate=0.02, approval_limit=500.0):
        self.ledger = LedgerManager(CurrencyConverter(rates), TaxCalculator(tax_rate, commission_rate), approval_limit)

    def open_account(self, account_id, owner, currency, iban):
        self.ledger.open_account(account_id, owner, currency, iban)

    def deposit(self, account_id, amount):
        return self.ledger.deposit(account_id, amount)

    def balance(self, account_id):
        return self.ledger.balance(account_id)

    def submit_claim(self, account_id, employee, amount, currency, date, description):
        return self.ledger.submit(account_id, employee, amount, currency, date, description)

    def claim_total(self, claim_id):
        return self.ledger.claim_total(self.ledger.get_claim(claim_id))

    def approve(self, claim_id, approver):
        return self.ledger.approve(claim_id, approver)

    def reject(self, claim_id, approver):
        self.ledger.reject(claim_id, approver)

    def claim_status(self, claim_id):
        return self.ledger.status(claim_id)

    def statement(self, account_id, month):
        return self.ledger.statement(account_id, month)

    def convert(self, amount, source, target):
        return self.ledger.convert(amount, source, target)
