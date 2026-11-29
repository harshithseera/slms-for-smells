# UML sequence

```mermaid
sequenceDiagram
    participant Client
    participant ES as ExpenseService
    participant LM as LedgerManager
    participant AW as ApprovalWorkflow
    participant CC as CurrencyConverter
    participant TC as TaxCalculator
    participant SB as StatementBuilder

    Client->>ES: submit_claim(account_id, employee, amount, currency, date, description)
    ES->>LM: submit(...)
    LM-->>Client: claim id "C1", "C2", ...

    Client->>ES: approve(claim_id, approver)
    ES->>LM: approve(claim_id, approver)
    LM->>AW: check(claim, approver)
    AW->>LM: converted_amount(claim)
    LM->>CC: convert(amount, claim currency, account currency)
    CC-->>LM: converted
    AW-->>LM: ok or ApprovalDenied
    LM->>TC: tax(converted), commission(converted)
    LM->>LM: balance check, debit, status = "approved"
    LM-->>Client: total charged

    Client->>ES: statement(account_id, month)
    ES->>LM: statement(account_id, month)
    LM->>SB: render(account, month, approved claims)
    SB-->>Client: statement text
```
