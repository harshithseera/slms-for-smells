import pytest

from expense_ledger.errors import (ApprovalDenied, InsufficientFunds, InvalidClaim, LedgerError,
                                   UnknownAccount, UnknownClaim, UnknownCurrency)
from expense_ledger.service import ExpenseService


def test_error_hierarchy():
    for e in (UnknownAccount, UnknownClaim, UnknownCurrency, InvalidClaim, InsufficientFunds, ApprovalDenied):
        assert issubclass(e, LedgerError)


def test_open_account_and_deposit(svc):
    assert svc.balance("A1") == 1000.0
    assert svc.deposit("A1", 0.5) == 1000.5


def test_open_account_errors(svc):
    with pytest.raises(LedgerError):
        svc.open_account("A1", "X", "USD", "iban")
    with pytest.raises(UnknownCurrency):
        svc.open_account("A2", "X", "JPY", "iban")


def test_deposit_errors(svc):
    with pytest.raises(ValueError):
        svc.deposit("A1", 0)
    with pytest.raises(UnknownAccount):
        svc.deposit("nope", 5)
    with pytest.raises(UnknownAccount):
        svc.balance("nope")


def test_convert(svc):
    assert svc.convert(100, "USD", "EUR") == 80.0
    assert svc.convert(10, "GBP", "EUR") == 12.0
    assert svc.convert(10, "USD", "GBP") == 6.67
    with pytest.raises(UnknownCurrency):
        svc.convert(1, "USD", "JPY")


def test_claim_ids_and_status(svc):
    assert svc.submit_claim("A1", "ann", 10, "USD", "2024-03-01", "Pens") == "C1"
    assert svc.submit_claim("A1", "ann", 10, "USD", "2024-03-02", "Ink") == "C2"
    assert svc.claim_status("C1") == "pending"
    with pytest.raises(UnknownClaim):
        svc.claim_status("C9")


def test_submit_errors_and_order(svc):
    with pytest.raises(UnknownAccount):
        svc.submit_claim("nope", "ann", -1, "JPY", "2024-03-01", "x")
    with pytest.raises(InvalidClaim):
        svc.submit_claim("A1", "ann", 0, "JPY", "2024-03-01", "x")
    with pytest.raises(UnknownCurrency):
        svc.submit_claim("A1", "ann", 5, "JPY", "2024-03-01", "x")


def test_claim_total_same_currency(svc):
    cid = svc.submit_claim("A1", "ann", 80, "USD", "2024-03-01", "Taxi")
    assert svc.claim_total(cid) == 89.6


def test_claim_total_foreign_currency(svc):
    assert svc.claim_total(svc.submit_claim("A1", "ann", 100, "EUR", "2024-03-01", "Hotel")) == 140.0
    assert svc.claim_total(svc.submit_claim("A1", "ann", 40, "GBP", "2024-03-01", "Train")) == 67.2


def test_custom_rates():
    s = ExpenseService({"USD": 1.0}, tax_rate=0.25, commission_rate=0.0)
    s.open_account("B", "Bee", "USD", "x")
    cid = s.submit_claim("B", "ann", 40, "USD", "2024-01-01", "Lunch")
    assert s.claim_total(cid) == 50.0


def test_approve_debits_balance(svc):
    cid = svc.submit_claim("A1", "ann", 100, "EUR", "2024-03-05", "Hotel")
    assert svc.approve(cid, "bob") == 140.0
    assert svc.balance("A1") == 860.0
    assert svc.claim_status(cid) == "approved"


def test_approve_twice_or_unknown(svc):
    cid = svc.submit_claim("A1", "ann", 10, "USD", "2024-03-05", "Pens")
    svc.approve(cid, "bob")
    with pytest.raises(InvalidClaim):
        svc.approve(cid, "bob")
    with pytest.raises(UnknownClaim):
        svc.approve("C99", "bob")


def test_self_approval_denied(svc):
    cid = svc.submit_claim("A1", "ann", 10, "USD", "2024-03-05", "Pens")
    with pytest.raises(ApprovalDenied):
        svc.approve(cid, "ann")
    assert svc.claim_status(cid) == "pending"


def test_large_claim_needs_manager(svc):
    cid = svc.submit_claim("A1", "ann", 600, "USD", "2024-03-05", "Laptop")
    with pytest.raises(ApprovalDenied):
        svc.approve(cid, "boss")
    assert svc.approve(cid, "manager") == 672.0
    assert svc.balance("A1") == 328.0


def test_limit_applies_to_converted_amount(svc):
    cid = svc.submit_claim("A1", "ann", 450, "EUR", "2024-03-05", "Conference")  # 562.50 USD
    with pytest.raises(ApprovalDenied):
        svc.approve(cid, "bob")
    small = svc.submit_claim("A1", "ann", 400, "EUR", "2024-03-05", "Fair")  # 500.00 USD, not above limit
    assert svc.approve(small, "bob") == 560.0


def test_insufficient_funds(svc):
    cid = svc.submit_claim("A1", "ann", 460, "USD", "2024-03-05", "Chairs")  # total 515.2
    svc.approve(cid, "bob")
    c2 = svc.submit_claim("A1", "ann", 450, "USD", "2024-03-06", "Desk")  # total 504.0 > 484.8
    with pytest.raises(InsufficientFunds):
        svc.approve(c2, "bob")
    assert svc.claim_status(c2) == "pending"
    assert svc.balance("A1") == 484.8


def test_reject(svc):
    cid = svc.submit_claim("A1", "ann", 10, "USD", "2024-03-05", "Pens")
    svc.reject(cid, "bob")
    assert svc.claim_status(cid) == "rejected"
    assert svc.balance("A1") == 1000.0
    with pytest.raises(InvalidClaim):
        svc.reject(cid, "bob")
    with pytest.raises(InvalidClaim):
        svc.approve(cid, "bob")


def test_statement(svc):
    c1 = svc.submit_claim("A1", "ann", 80, "USD", "2024-03-05", "Taxi")
    c2 = svc.submit_claim("A1", "ann", 100, "EUR", "2024-03-20", "Hotel")
    c3 = svc.submit_claim("A1", "ann", 10, "USD", "2024-04-01", "Pens")
    svc.submit_claim("A1", "ann", 10, "USD", "2024-03-09", "Pending one")
    c5 = svc.submit_claim("A1", "ann", 10, "USD", "2024-03-10", "Rejected one")
    for c in (c1, c2, c3):
        svc.approve(c, "bob")
    svc.reject(c5, "bob")
    assert svc.statement("A1", "2024-03") == (
        "Statement A1 2024-03\nOwner: Acme\n"
        "C1 | 2024-03-05 | Taxi | 89.60 USD\n"
        "C2 | 2024-03-20 | Hotel | 140.00 USD\n"
        "Total: 229.60 USD")


def test_empty_statement(svc):
    assert svc.statement("A1", "2024-05") == "Statement A1 2024-05\nOwner: Acme\nTotal: 0.00 USD"
    with pytest.raises(UnknownAccount):
        svc.statement("nope", "2024-05")


def test_foreign_currency_account():
    s = ExpenseService({"USD": 1.0, "EUR": 1.25})
    s.open_account("E1", "Euro Co", "EUR", "FR7630006000011234567890189")
    s.deposit("E1", 500)
    cid = s.submit_claim("E1", "ann", 100, "USD", "2024-02-01", "Software")  # 80 EUR
    assert s.approve(cid, "bob") == 89.6
    assert s.statement("E1", "2024-02").endswith("Total: 89.60 EUR")
