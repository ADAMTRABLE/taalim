from __future__ import annotations

import re
from dataclasses import dataclass

from django.core.exceptions import ValidationError

from apps.branding.images import process_upload
from apps.branding.models import DEFAULT_ACCENT, SchoolBranding
from apps.core.audit import log_change

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
TEXT_FIELDS = ["receipt_footer_note", "report_footer_note", "receipt_signature_label", "report_left_label", "report_right_label"]


@dataclass
class Resolved:
    """What the PDF code reads. A school that never set anything gets the plain default look."""
    accent_color: str = DEFAULT_ACCENT
    logo_data: bytes | None = None
    letterhead_data: bytes | None = None
    receipt_footer_note: str = ""
    report_footer_note: str = ""
    receipt_signature_label: str = "Received by"
    report_left_label: str = "Class teacher"
    report_right_label: str = "Head teacher"


def resolve(school_id) -> Resolved:
    row = SchoolBranding.objects.filter(school_id=school_id).first()
    if row is None:
        return Resolved()
    return Resolved(
        accent_color=row.accent_color or DEFAULT_ACCENT,
        logo_data=bytes(row.logo_data) if row.logo_data else None,
        letterhead_data=bytes(row.letterhead_data) if row.letterhead_data else None,
        receipt_footer_note=row.receipt_footer_note, report_footer_note=row.report_footer_note,
        receipt_signature_label=row.receipt_signature_label or "Received by",
        report_left_label=row.report_left_label or "Class teacher", report_right_label=row.report_right_label or "Head teacher",
    )


def _luminance(hex_color: str) -> float:
    def channel(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def validate_accent(value: str) -> str:
    if not HEX.match(value or ""):
        raise ValidationError("Enter a colour like #1f3d2f.")
    # Table headings print white text on this colour; keep it readable (WCAG AA, 4.5:1).
    if 1.05 / (_luminance(value) + 0.05) < 4.5:
        raise ValidationError("That colour is too light for white text. Please choose a darker one.")
    return value.lower()


def _row(school_id, actor) -> SchoolBranding:
    row = SchoolBranding.objects.filter(school_id=school_id).first()
    if row is None:
        row = SchoolBranding.objects.create(school_id=school_id, created_by=actor)
    return row


def update_settings(*, school_id, actor, data: dict) -> SchoolBranding:
    row = _row(school_id, actor)
    before = {k: getattr(row, k) for k in ["accent_color", *TEXT_FIELDS]}
    if "accent_color" in data:
        row.accent_color = validate_accent(data["accent_color"])
    for key in TEXT_FIELDS:
        if key in data:
            row_value = (data[key] or "").strip()
            if key.endswith("_label") and not row_value:
                raise ValidationError("A signature label cannot be empty.")
            setattr(row, key, row_value)
    row.save()
    after = {k: getattr(row, k) for k in before}
    if after != before:
        log_change(actor=actor, action="update", table_name="school_branding", record_id=str(row.id), previous_value=before, new_value=after, school_id=str(school_id))
    return row


def set_image(*, school_id, actor, kind: str, raw: bytes) -> SchoolBranding:
    data, content_type = process_upload(raw, kind)
    row = _row(school_id, actor)
    setattr(row, f"{kind}_data", data); setattr(row, f"{kind}_type", content_type)
    row.save()
    log_change(actor=actor, action="update", table_name="school_branding", record_id=str(row.id), new_value={f"{kind}": f"uploaded ({len(data)} bytes)"}, school_id=str(school_id))
    return row


def clear_image(*, school_id, actor, kind: str) -> SchoolBranding:
    row = _row(school_id, actor)
    setattr(row, f"{kind}_data", None); setattr(row, f"{kind}_type", "")
    row.save()
    log_change(actor=actor, action="update", table_name="school_branding", record_id=str(row.id), new_value={f"{kind}": "removed"}, school_id=str(school_id))
    return row
