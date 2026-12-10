"""Payment integrations are intentionally disabled in this recovery build.

Do not enable live collections or payouts until the legal model, provider
credentials, signed webhooks, idempotency, and ledger reconciliation are reviewed.
"""
class PaymentsDisabledError(RuntimeError):
    pass

def initiate_mpesa_stk(*args, **kwargs):
    raise PaymentsDisabledError(
        "M-Pesa payments are disabled in this recovery build."
    )
