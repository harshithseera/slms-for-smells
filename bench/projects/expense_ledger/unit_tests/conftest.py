import pytest

from expense_ledger.service import ExpenseService

RATES = {"USD": 1.0, "EUR": 1.25, "GBP": 1.5}


@pytest.fixture
def svc():
    s = ExpenseService(RATES)
    s.open_account("A1", "Acme", "USD", "DE89370400440532013000")
    s.deposit("A1", 1000)
    return s
