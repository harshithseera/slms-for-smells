# Architecture Design

File tree:
```bash
├── expense_ledger
│   ├── __init__.py
│   ├── errors.py
│   ├── models.py
│   ├── rates.py
│   ├── statements.py
│   ├── ledger.py
│   └── service.py
```

Layering: `errors`, `models` -> `rates`, `statements` -> `ledger` -> `service`.

`errors.py`: `LedgerError` and its subclasses.

`models.py`: `Account` and `Claim` dataclasses.

`rates.py`: `CurrencyConverter(rates)` with `has`, `convert`; `TaxCalculator(tax_rate, commission_rate)` with `tax`, `commission`.

`statements.py`: `StatementBuilder` with `render(account, month, claims)`.

`ledger.py`: `ApprovalWorkflow(ledger, approval_limit)` with `check`; `LedgerManager(converter, taxes, approval_limit)` holding accounts and claims, creating its own `StatementBuilder` and `ApprovalWorkflow`.

`service.py`: `ExpenseService(rates, tax_rate=0.1, commission_rate=0.02, approval_limit=500.0)`, the entry point; it delegates to `LedgerManager`.

Usage:
```python
from expense_ledger.service import ExpenseService

svc = ExpenseService({"USD": 1.0, "EUR": 1.25})
svc.open_account("A1", "Acme", "USD", "DE89370400440532013000")
svc.deposit("A1", 1000)
cid = svc.submit_claim("A1", "ann", 100, "EUR", "2024-03-05", "Hotel")
svc.approve(cid, "bob")
print(svc.statement("A1", "2024-03"))
```
