"""The catalogue of actions that can need approval. Each is registered once, in code, with how to run it."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ActionSpec:
    key: str
    label: str
    description: str
    execute: Callable[[dict, Any], Any]          # (payload, requester) -> result; does the real work
    default_enabled: bool = False                # approval off unless the platform admin switches it on
    default_chain: list[list[str]] = field(default_factory=lambda: [["head_teacher"]])
    precheck: Callable[[dict, Any], None] | None = None   # (payload, requester): refuse early, before anyone is asked
    summarise: Callable[[Any], dict] = lambda result: {}  # JSON kept on the request after it runs
    # "Record" approvals (bursary, refund, re-mark): the thing being approved already exists as a record waiting in
    # REQUESTED. Final approval then finalises that record AS THE APPROVER; any rejection rejects it.
    kind: str = "action"                                  # "action" or "record"
    on_reject: Callable[[dict, Any, str], Any] | None = None   # (payload, approver, note)
    # Who may approve their own request. self_approve_roles always may; self_approve_if_sole lets a requester clear a
    # step nobody else could (a one-person role). A refund allows neither: someone else must always approve it.
    self_approve_roles: tuple = ()
    self_approve_if_sole: bool = True
    # Which complaint wins when someone who may not approve is also the requester: "you cannot approve your own request"
    # (True, as bursaries and refunds always said) or "this step is for someone else" (False, as re-marks always said).
    own_request_check_first: bool = False


REGISTRY: dict[str, ActionSpec] = {}


def register(spec: ActionSpec) -> ActionSpec:
    REGISTRY[spec.key] = spec
    return spec


def get(key: str) -> ActionSpec:
    if key not in REGISTRY:
        raise KeyError(f"Unknown approval action '{key}'.")
    return REGISTRY[key]
