from .errors import (ApprovalDenied, InsufficientFunds, InvalidClaim, LedgerError,
                     UnknownAccount, UnknownClaim, UnknownCurrency)
from .models import Account, Claim
from .statements import StatementBuilder


class ApprovalWorkflow:
    def __init__(self, ledger, approval_limit):
        self.ledger = ledger
        self.approval_limit = approval_limit

    def check(self, claim, approver):
        if approver == claim.employee:
            raise ApprovalDenied("cannot approve own claim")
        if self.ledger.converted_amount(claim) > self.approval_limit and approver != "manager":
            raise ApprovalDenied("manager approval required")


class LedgerManager:
    def __init__(self, converter, taxes, approval_limit):
        self.converter = converter
        self.taxes = taxes
        self.statements = StatementBuilder()
        self.workflow = ApprovalWorkflow(self, approval_limit)
        self.accounts = {}
        self.claims = {}

    def open_account(self, account_id, owner, currency, iban):
        if account_id in self.accounts:
            raise LedgerError(f"duplicate account {account_id}")
        if not self.converter.has(currency):
            raise UnknownCurrency(currency)
        self.accounts[account_id] = Account(account_id, owner, currency, iban)

    def get_account(self, account_id):
        if account_id not in self.accounts:
            raise UnknownAccount(account_id)
        return self.accounts[account_id]

    def deposit(self, account_id, amount):
        if amount <= 0:
            raise ValueError("deposit must be positive")
        acc = self.get_account(account_id)
        acc.balance = round(acc.balance + amount, 2)
        return acc.balance

    def balance(self, account_id):
        return self.get_account(account_id).balance

    def submit(self, account_id, employee, amount, currency, date, description):
        self.get_account(account_id)
        if amount <= 0:
            raise InvalidClaim("amount must be positive")
        if not self.converter.has(currency):
            raise UnknownCurrency(currency)
        claim_id = f"C{len(self.claims) + 1}"
        self.claims[claim_id] = Claim(claim_id, account_id, employee, amount, currency, date, description)
        return claim_id

    def get_claim(self, claim_id):
        if claim_id not in self.claims:
            raise UnknownClaim(claim_id)
        return self.claims[claim_id]

    def converted_amount(self, claim):
        acc = self.get_account(claim.account_id)
        return self.converter.convert(claim.amount, claim.currency, acc.currency)

    def claim_total(self, claim):
        converted = self.converted_amount(claim)
        return round(converted + self.taxes.tax(converted) + self.taxes.commission(converted), 2)

    def approve(self, claim_id, approver):
        claim = self.get_claim(claim_id)
        if claim.status != "pending":
            raise InvalidClaim(f"claim is {claim.status}")
        self.workflow.check(claim, approver)
        total = self.claim_total(claim)
        acc = self.get_account(claim.account_id)
        if acc.balance < total:
            raise InsufficientFunds(claim_id)
        acc.balance = round(acc.balance - total, 2)
        claim.status = "approved"
        claim.total = total
        return total

    def reject(self, claim_id, approver):
        claim = self.get_claim(claim_id)
        if claim.status != "pending":
            raise InvalidClaim(f"claim is {claim.status}")
        claim.status = "rejected"

    def claims_for(self, account_id):
        return [c for c in self.claims.values() if c.account_id == account_id]

    def statement(self, account_id, month):
        acc = self.get_account(account_id)
        done = [c for c in self.claims_for(account_id) if c.status == "approved" and c.date.startswith(month)]
        return self.statements.render(acc, month, done)

    def status(self, claim_id):
        return self.get_claim(claim_id).status

    def convert(self, amount, source, target):
        return self.converter.convert(amount, source, target)
