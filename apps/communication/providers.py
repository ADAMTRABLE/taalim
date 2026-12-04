"""
Part 19's confirmed decision: the SMS vendor (Africa's Talking vs.
EgoSMS vs. other) is deliberately deferred, not chosen. This module
defines the interface every future adapter implements — swapping in a
real vendor later means writing one adapter class here, never
touching `services.py`'s message/recipient logic.

`get_sms_provider()` returns None in this build — there is no default
adapter. Every call site checks for that explicitly and leaves
delivery_status='queued' rather than pretending a message was sent.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class SMSProviderInterface(ABC):
    @abstractmethod
    def send_sms(self, *, phone: str, body: str) -> dict:
        """Returns {"provider_message_id": str, "status": "sent"|"failed"}."""


def get_sms_provider() -> SMSProviderInterface | None:
    """
    No vendor wired in yet (confirmed decision, Part 19). When one is
    chosen, this becomes e.g. `return AfricasTalkingAdapter(...)` —
    services.py's dispatch logic doesn't change at all.
    """
    return None
