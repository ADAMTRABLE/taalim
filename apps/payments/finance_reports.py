"""Finance reports for the bursar: collection rate by class, and who owes what. Also the Excel and PDF builders."""
from __future__ import annotations

import io

from django.db.models import Q, Sum

from apps.academics_structure.models import Term
from apps.fees.models import Invoice, InvoiceLine
from apps.payments.models import Payment, PaymentAllocation
from apps.pupils.models import Enrollment

L = InvoiceLine.LineType
CHARGE = [L.STRUCTURE, L.AD_HOC]
REDUCE = [L.DISCOUNT, L.WAIVER]


def _class_by_pupil(year_id=None) -> dict:
    qs = Enrollment.objects.select_related("class_level", "stream", "stream__class_level").order_by("created_at")
    if year_id:
        qs = qs.filter(academic_year_id=year_id)
    out = {}
    for e in qs:  # later enrolments overwrite earlier ones
        cl = e.class_level or (e.stream.class_level if e.stream_id else None)
        out[e.pupil_id] = (cl.sequence if cl else 999, cl.name if cl else "Unassigned")
    return out


def collections_by_class(term: Term) -> dict:
    invs = list(Invoice.objects.filter(term=term).exclude(status=Invoice.Status.VOID).values("id", "pupil_id", "total_amount_minor_units"))
    ids = [i["id"] for i in invs]
    lines = InvoiceLine.objects.filter(invoice_id__in=ids)

    def per_invoice(**flt):
        return {r["invoice_id"]: r["t"] for r in lines.filter(**flt).values("invoice_id").annotate(t=Sum("amount_minor_units"))}

    own_charge = per_invoice(line_type__in=CHARGE, is_carry_forward=False)
    own_reduce = per_invoice(line_type__in=REDUCE, is_carry_forward=False)
    bf = per_invoice(line_type__in=CHARGE, is_carry_forward=True)
    out_ = per_invoice(line_type__in=REDUCE, is_carry_forward=True)
    paid = {r["invoice_line__invoice_id"]: r["t"] for r in PaymentAllocation.objects.filter(
        invoice_line__invoice_id__in=ids, payment__status=Payment.Status.CONFIRMED).values("invoice_line__invoice_id").annotate(t=Sum("amount_minor_units"))}
    cls = _class_by_pupil(term.academic_year_id)
    groups: dict = {}
    for i in invs:
        seq, name = cls.get(i["pupil_id"], (999, "Unassigned"))
        g = groups.setdefault(name, {"seq": seq, "class": name, "pupils": 0, "fees_billed": 0, "discounts": 0, "brought_forward": 0, "carried_out": 0, "collected": 0})
        g["pupils"] += 1
        g["fees_billed"] += own_charge.get(i["id"], 0)
        g["discounts"] += own_reduce.get(i["id"], 0)
        g["brought_forward"] += bf.get(i["id"], 0)
        g["carried_out"] += out_.get(i["id"], 0)
        g["collected"] += paid.get(i["id"], 0)
    rows = []
    for g in sorted(groups.values(), key=lambda x: x["seq"]):
        g["total_due"] = g["fees_billed"] - g["discounts"] + g["brought_forward"] - g["carried_out"]
        g["balance"] = g["total_due"] - g["collected"]
        g["rate"] = round(g["collected"] / g["total_due"] * 100, 1) if g["total_due"] else None
        g.pop("seq")
        rows.append(g)
    tot = {k: sum(r[k] for r in rows) for k in ("pupils", "fees_billed", "discounts", "brought_forward", "carried_out", "total_due", "collected", "balance")}
    tot["class"], tot["rate"] = "Whole school", (round(tot["collected"] / tot["total_due"] * 100, 1) if tot["total_due"] else None)
    return {"term": f"{term.academic_year.name} {term.name}", "rows": rows, "total": tot}


def arrears(term: Term | None = None) -> dict:
    """Every pupil who owes money, biggest first, with class and the parent's phone. `term` limits it to that term's invoices."""
    invs = Invoice.objects.exclude(status=Invoice.Status.VOID).select_related("pupil", "term")
    if term:
        invs = invs.filter(term=term)
    invs = list(invs)
    paid = {r["invoice_line__invoice_id"]: r["t"] for r in PaymentAllocation.objects.filter(
        invoice_line__invoice__in=[i.id for i in invs], payment__status=Payment.Status.CONFIRMED).values("invoice_line__invoice_id").annotate(t=Sum("amount_minor_units"))}
    per: dict = {}
    for i in invs:
        bal = i.total_amount_minor_units - paid.get(i.id, 0)
        if bal <= 0:
            continue
        p = per.setdefault(i.pupil_id, {"pupil": i.pupil.full_name, "admission_number": i.pupil.admission_number, "balance": 0, "terms": [], "oldest": i.term.start_date})
        p["balance"] += bal
        p["terms"].append((i.term.start_date, i.term.name, bal))
        p["oldest"] = min(p["oldest"], i.term.start_date)
    cls = _class_by_pupil()
    from apps.guardians.models import PupilGuardian
    phones = {}
    for pg in PupilGuardian.objects.filter(pupil_id__in=list(per)).select_related("guardian").order_by("-is_primary_contact", "priority_order"):
        phones.setdefault(pg.pupil_id, pg.guardian.phone)
    rows = []
    for pid, p in per.items():
        seq, name = cls.get(pid, (999, "Unassigned"))
        rows.append({"class": name, "_seq": seq, "pupil": p["pupil"], "admission_number": p["admission_number"], "balance": p["balance"],
                     "oldest_term": min(p["terms"])[1], "terms_owing": len(p["terms"]), "parent_phone": phones.get(pid, "")})
    rows.sort(key=lambda r: (-r["balance"]))
    for r in rows:
        r.pop("_seq")
    return {"rows": rows, "total": sum(r["balance"] for r in rows), "pupils": len(rows)}


# ---------------------------------------------------------------- exports
def xlsx_bytes(title: str, headers: list[str], rows: list[list], money_cols: tuple[int, ...] = (), total_row: list | None = None, sub: list[str] | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.append([title]); ws["A1"].font = Font(bold=True, size=14)
    for line in sub or []:
        ws.append([line])
    ws.append([])
    ws.append(headers)
    hr = ws.max_row
    for c in ws[hr]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F3D2F"); c.alignment = Alignment(wrap_text=True, vertical="center")
    for r in rows:
        ws.append(r)
    if total_row:
        ws.append(total_row)
        for c in ws[ws.max_row]:
            c.font = Font(bold=True)
    for col in money_cols:
        for row in ws.iter_rows(min_row=hr + 1, min_col=col + 1, max_col=col + 1):
            row[0].number_format = '#,##0;[Red]-#,##0'
    for idx, h in enumerate(headers, start=1):
        width = max([len(str(h))] + [len(str(r[idx - 1])) for r in rows if idx - 1 < len(r)]) + 2
        ws.column_dimensions[ws.cell(row=hr, column=idx).column_letter].width = min(max(width, 10), 45)
    ws.freeze_panes = ws.cell(row=hr + 1, column=1)
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()


def table_pdf(school, title: str, subtitle: str, headers: list[str], rows: list[list], widths_mm: list[float], right_cols: tuple[int, ...] = (), total_row: list | None = None) -> bytes:
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer
    from apps.branding.services import resolve
    from apps.core import pdf
    branding = resolve(school.id)
    theme = pdf.Theme(branding.accent_color)
    story = pdf.letterhead(school, branding, theme)
    story += [Paragraph(pdf.esc(title), theme.h1), Paragraph(pdf.esc(subtitle), pdf.SMALL), Spacer(1, 8)]
    body = rows + ([total_row] if total_row else [])
    story.append(pdf.data_table(headers, body, [w * mm for w in widths_mm], right_cols=right_cols, theme=theme))
    return pdf.build_pdf(story, title=title, footer=f"{school.name} · {title}")
