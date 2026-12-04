"""
Part 11: "The `payments` app defines a PaymentProviderInterface ...
`record_payment()` and all allocation logic never import Pesapal
directly; they depend only on the interface." Adding a second provider
later — or replacing Pesapal — means writing a new adapter here, not
touching the allocation/reconciliation core in services.py.

The Pesapal adapter below is a structural stub: real HTTP calls to
Pesapal's API require live merchant credentials this environment
doesn't have, so `initiate_payment`/`verify_payment` raise
NotImplementedError rather than pretending to succeed. The webhook
signature-verification shape is implemented for real, since that's
pure logic (HMAC comparison) with no external dependency — it's the
piece worth getting right now rather than deferring.
"""

from __future__ import annotations

import hashlib
import hmac
from abc import ABC, abstractmethod


class PaymentProviderInterface(ABC):
    @abstractmethod
    def initiate_payment(self, *, amount_minor_units: int, pupil_id: str, callback_url: str) -> dict:
        """Starts a provider-hosted payment flow. Returns provider-specific redirect/reference info."""

    @abstractmethod
    def verify_payment(self, *, provider_reference: str) -> dict:
        """Polls the provider directly — the fallback path when a webhook is missed (Part 11's reconciliation note)."""

    @abstractmethod
    def verify_webhook_signature(self, *, payload: bytes, signature: str) -> bool:
        """Confirms a webhook actually came from the provider, not a spoofed request (Part 10)."""


class PesapalAdapter(PaymentProviderInterface):
    """Confirmed aggregator (Part 19). See module docstring for what's real vs. stubbed here."""

    def __init__(self, consumer_key: str = "", consumer_secret: str = ""):
        self.consumer_key = consumer_key
        self.consumer_secret = consumer_secret

    def initiate_payment(self, *, amount_minor_units: int, pupil_id: str, callback_url: str) -> dict:
        raise NotImplementedError(
            "Pesapal API integration requires live merchant credentials not available in this environment."
        )

    def verify_payment(self, *, provider_reference: str) -> dict:
        raise NotImplementedError(
            "Pesapal API integration requires live merchant credentials not available in this environment."
        )

    def verify_webhook_signature(self, *, payload: bytes, signature: str) -> bool:
        if not self.consumer_secret:
            return False
        expected = hmac.new(self.consumer_secret.encode(), payload, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)
