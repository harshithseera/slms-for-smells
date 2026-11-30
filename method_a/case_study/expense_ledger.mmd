# UML class

```mermaid
classDiagram
    class LedgerError {
    }
    class UnknownAccount {
    }
    class UnknownClaim {
    }
    class UnknownCurrency {
    }
    class InvalidClaim {
    }
    class InsufficientFunds {
    }
    class ApprovalDenied {
    }
    LedgerError <|-- UnknownAccount
    LedgerError <|-- UnknownClaim
    LedgerError <|-- UnknownCurrency
    LedgerError <|-- InvalidClaim
    LedgerError <|-- InsufficientFunds
    LedgerError <|-- ApprovalDenied

    class Account {
        +account_id : str
        +owner : str
        +currency : str
        +iban : str
        +balance : float
    }
    class Claim {
        +claim_id str
        +account_id str
        +employee str
        +amount float
        +currency str
        +date str
        +description str
        +status str
        +total float
    }
    class CurrencyConverter {
        +rates dict
        +has(currency str) bool
        +convert(amount float, source str, target str) float
    }
    class TaxCalculator {
        +tax_rate : float
        +commission_rate : float
        +tax(amount float) float
        +commission(amount float) float
    }
    class StatementBuilder {
        +render(account Account, month str, claims list) str
    }
    class ApprovalWorkflow {
        +approval_limit float
        +check(claim Claim, approver str)
    }
    class LedgerManager {
        +open_account(account_id str, owner str, currency str, iban str)
        +get_account(account_id str) Account
        +deposit(account_id str, amount float) float
        +balance(account_id str) float
        +submit(account_id str, employee str, amount float, currency str, date str, description str) str
        +get_claim(claim_id str) Claim
        +converted_amount(claim Claim) float
        +claim_total(claim Claim) float
        +approve(claim_id str, approver str) float
        +reject(claim_id str, approver str)
        +claims_for(account_id str) list
        +statement(account_id str, month str) str
        +status(claim_id str) str
        +convert(amount float, source str, target str) float
    }
    class ExpenseService {
        +open_account(account_id str, owner str, currency str, iban str)
        +deposit(account_id str, amount float) float
        +balance(account_id str) float
        +submit_claim(account_id str, employee str, amount float, currency str, date str, description str) str
        +claim_total(claim_id str) float
        +approve(claim_id str, approver str) float
        +reject(claim_id str, approver str)
        +claim_status(claim_id str) str
        +statement(account_id str, month str) str
        +convert(amount float, source str, target str) float
    }

    LedgerManager --> Account
    LedgerManager --> Claim
    LedgerManager --> CurrencyConverter
    LedgerManager --> TaxCalculator
    LedgerManager --> StatementBuilder
    LedgerManager --> ApprovalWorkflow
    ApprovalWorkflow --> LedgerManager
    StatementBuilder ..> Account
    StatementBuilder ..> Claim
    ExpenseService --> LedgerManager
    ExpenseService ..> CurrencyConverter
    ExpenseService ..> TaxCalculator
```
