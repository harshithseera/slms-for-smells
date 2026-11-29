class StatementBuilder:
    def render(self, account, month, claims):
        lines = [f"Statement {account.account_id} {month}", f"Owner: {account.owner}"]
        total = 0.0
        for c in claims:
            lines.append(f"{c.claim_id} | {c.date} | {c.description} | {c.total:.2f} {account.currency}")
            total += c.total
        lines.append(f"Total: {round(total, 2):.2f} {account.currency}")
        return "\n".join(lines)
