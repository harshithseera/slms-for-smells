# Product Requirements Document: Expense Ledger

## 1. Overview
A Python package (`expense_ledger`) for a small business. It keeps company accounts,
accepts expense claims from employees (possibly in foreign currencies), approves or
rejects them, charges tax and a bank commission, and prints monthly statements.
Everything is in memory; no UI, network or database.

## 2. Goals
- Never debit more than an account holds.
- Charge claims predictably: currency conversion, tax and commission in a fixed order.
- Large claims need a manager; nobody approves their own claim.
- Produce a readable monthly statement per account.

## 3. Constraints
- Python 3.12, standard library only. Money is `float`, rounded to 2 decimals with `round(x, 2)` at each step below.

## 4. Functional requirements

### 4.1 Errors (`expense_ledger/errors.py`)
`LedgerError` is the base class of `UnknownAccount`, `UnknownClaim`, `UnknownCurrency`,
`InvalidClaim`, `InsufficientFunds` and `ApprovalDenied`.

### 4.2 Service (`expense_ledger/service.py`)
`ExpenseService(rates, tax_rate=0.1, commission_rate=0.02, approval_limit=500.0)` is the
entry point. `rates` maps a currency code to its value in a common base currency, e.g.
`{"USD": 1.0, "EUR": 1.25}`; only listed currencies are supported.

- `open_account(account_id, owner, currency, iban)`: a duplicate id raises `LedgerError`;
  an unsupported currency raises `UnknownCurrency`. The balance starts at `0.0`.
- `deposit(account_id, amount)` -> new balance; `amount <= 0` raises `ValueError`;
  unknown account raises `UnknownAccount`.
- `balance(account_id)` -> balance (unknown account: `UnknownAccount`).
- `submit_claim(account_id, employee, amount, currency, date, description)` -> claim id.
  Ids are `"C1"`, `"C2"`, ... in submission order across all accounts. `date` is an ISO
  string `"YYYY-MM-DD"`. Errors, checked in this order: unknown account `UnknownAccount`;
  `amount <= 0` `InvalidClaim`; unsupported currency `UnknownCurrency`. A new claim has status `"pending"`.
- `claim_status(claim_id)` -> `"pending"`, `"approved"` or `"rejected"`; unknown id raises `UnknownClaim`.
- `convert(amount, source, target)` -> `round(amount * rates[source] / rates[target], 2)`;
  an unsupported currency raises `UnknownCurrency`.
- `claim_total(claim_id)` -> what the claim costs its account: the claim amount is converted
  to the account currency (`converted`); `tax = round(converted * tax_rate, 2)`;
  `commission = round(converted * commission_rate, 2)`;
  total = `round(converted + tax + commission, 2)`.
- `approve(claim_id, approver)` -> the total charged. Checks in this order:
  unknown claim `UnknownClaim`; claim not pending `InvalidClaim`;
  `approver` equal to the claim's employee `ApprovalDenied`; `converted` greater than
  `approval_limit` while `approver != "manager"` `ApprovalDenied`; balance lower than the
  total `InsufficientFunds` (claim stays pending). Otherwise the total is subtracted from the
  balance (rounded to 2 decimals) and the status becomes `"approved"`.
- `reject(claim_id, approver)`: only a pending claim can be rejected (otherwise `InvalidClaim`;
  unknown id `UnknownClaim`); status becomes `"rejected"`, balance unchanged.
- `statement(account_id, month)` -> `str` for `month` of the form `"YYYY-MM"`. It covers
  approved claims of that account whose date starts with `month`, in submission order (unknown
  account: `UnknownAccount`). Lines
  are joined with `"\n"`, no trailing newline:
```
Statement <account_id> <month>
Owner: <owner>
<claim_id> | <date> | <description> | <total, 2 decimals> <account currency>    (one per claim)
Total: <sum of totals, 2 decimals> <account currency>
```

## 5. Non-functional requirements
- No global mutable state; deterministic.

## Public API
Module `expense_ledger.service` with class `ExpenseService`; module `expense_ledger.errors` with the classes
`ExpenseService`, `LedgerError`, `UnknownAccount`, `UnknownClaim`, `UnknownCurrency`, `InvalidClaim`,
`InsufficientFunds`, `ApprovalDenied`. Full names:
`expense_ledger.service.ExpenseService`, `expense_ledger.errors.LedgerError`,
`expense_ledger.errors.UnknownAccount`, `expense_ledger.errors.UnknownClaim`,
`expense_ledger.errors.UnknownCurrency`, `expense_ledger.errors.InvalidClaim`,
`expense_ledger.errors.InsufficientFunds`, `expense_ledger.errors.ApprovalDenied`
