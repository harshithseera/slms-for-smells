class LedgerError(Exception):
    pass


class UnknownAccount(LedgerError):
    pass


class UnknownClaim(LedgerError):
    pass


class UnknownCurrency(LedgerError):
    pass


class InvalidClaim(LedgerError):
    pass


class InsufficientFunds(LedgerError):
    pass


class ApprovalDenied(LedgerError):
    pass
