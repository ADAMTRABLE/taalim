"""
One approval engine for everything that can need sign-off.

* The platform administrator decides, per school, whether an action needs approval at all
  (SchoolApprovalSwitch); only they can change it, at the school's request.
* The school decides WHO approves and in what order (ApprovalPolicy.chain).
* A request moves through the chain one step at a time and runs the action when the last step approves.
"""
from django.db import models

from apps.core.models import TenantScopedModel, TimeStampedModel


class SchoolApprovalSwitch(TimeStampedModel):
    """Platform-level (no row-level security): the on/off for one approvable action at one school."""

    school = models.ForeignKey("tenancy.School", on_delete=models.CASCADE, related_name="+")
    action_key = models.CharField(max_length=80)
    enabled = models.BooleanField()
    reason = models.CharField(max_length=300, help_text="Why it was changed: the school's request or ticket")
    changed_by = models.ForeignKey("accounts.UserAccount", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "action_key"], name="uniq_approval_switch_per_school_action")]


class ApprovalPolicy(TenantScopedModel):
    """The school's approver chain for one action: an ordered list of steps, each {"roles": [role tokens]}."""

    action_key = models.CharField(max_length=80)
    chain = models.JSONField(default=list)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["school", "action_key"], name="uniq_approval_policy_per_action")]


class ApprovalRequest(TenantScopedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for approval"
        EXECUTED = "executed", "Approved and done"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"
        FAILED = "failed", "Approved, but could not be done"

    action_key = models.CharField(max_length=80)
    summary = models.CharField(max_length=300)
    payload = models.JSONField(default=dict)
    chain = models.JSONField(default=list, help_text="The chain as it was when the request was made")
    current_step = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    requested_by = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT, related_name="+")
    error = models.TextField(blank=True)
    result = models.JSONField(default=dict, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["school", "status"])]


class ApprovalDecision(TenantScopedModel):
    request = models.ForeignKey(ApprovalRequest, on_delete=models.CASCADE, related_name="decisions")
    step = models.PositiveSmallIntegerField()
    decision = models.CharField(max_length=8, choices=[("approve", "Approve"), ("reject", "Reject")])
    decided_by = models.ForeignKey("accounts.UserAccount", on_delete=models.PROTECT, related_name="+")
    note = models.TextField(blank=True)
    self_approved = models.BooleanField(default=False, help_text="Nobody else could approve this step, so the requester did")

    class Meta:
        ordering = ["created_at"]
