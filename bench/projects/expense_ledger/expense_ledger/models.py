from dataclasses import dataclass


@dataclass
class Account:
    account_id: str
    owner: str
    currency: str
    iban: str
    balance: float = 0.0


@dataclass
class Claim:
    claim_id: str
    account_id: str
    employee: str
    amount: float
    currency: str
    date: str
    description: str
    status: str = "pending"
    total: float = 0.0
