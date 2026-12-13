"""
PDF and Excel for a results report. They only PRINT the table from `reports.build`; no arithmetic happens here, which is how
the two files, the preview and the stored term result are guaranteed to show the same numbers.
"""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Spacer

from apps.branding.services import resolve
from apps.core import pdf


def g(x, places: int = 2) -> str:
    """A number as it prints: 8 not 8.0, 73.33 not 73.3300."""
    if x is None:
        return "—"
    x = round(float(x), places)
    return f"{x:g}"


def cell_text(c: dict | None, fields: dict) -> str:
    """One exam set's figures for one subject, as a short piece of text, according to the layout. Shared by the preview and the PDF."""
    if c is None:
        return "—"
    shown = c["percentage"] is not None
    parts = []
    if shown and fields.get("raw") and c.get("raw") is not None:
        parts.append(f"{g(c['raw'])}/{c['max']}" if fields.get("max") and c.get("max") is not None else g(c["raw"]))
    if shown and fields.get("contribution") and c.get("contribution") is not None:
        main = g(c["contribution"]) + (f"/{g(c['weight'])}" if fields.get("weight") and c.get("weight") is not None else "")
        parts.append(f"{main} ({g(c['percentage'])}%)" if fields.get("percentage") else main)
    elif shown and fields.get("percentage"):
        parts.append(f"{g(c['percentage'])}%")
    elif shown and not parts:
        parts.append(g(c["percentage"]))
    if c["state"] != "complete":
        parts.append(f"[{c['state_label']}]" if shown else c["state_label"])
    return " ".join(parts) or "—"


def component_header(comp: dict, table: dict) -> str:
    weighted = table.get("scheme") and table["scheme"]["method"] == "weighted" and comp.get("weight") is not None
    return f"{comp['name']} ({g(comp['weight'])})" if weighted else comp["name"]


def method_note(table: dict) -> str:
    s = table.get("scheme")
    if not s or table["view"] == "set":
        return ""
    rule = "A set that was not sat is counted as zero." if s["missing_rule"] == "zero" else "A set that was not sat is left out and the rest rescaled."
    if s["method"] == "weighted":
        return f"Result scheme: {s['name']}. Each set's contribution is its percentage multiplied by its weight; the final result is their total. {rule}"
    if s["method"] == "average":
        return f"Result scheme: {s['name']}. Final result = the average of the sets' percentages. It is not a total of weighted contributions. {rule}"
    return f"Result scheme: {s['name']}. Final result = the average of the best {s['best_n']} sets' percentages. It is not a total of weighted contributions. {rule}"


def grade_note(table: dict) -> str:
    """On an interim report the grade is worked out from the result so far, so say that it can still change."""
    if table["view"] == "term" and table["status"] == "INTERIM" and table["fields"].get("grade"):
        return "Grades on this interim report are worked out from the result so far, with the same grading scale as the final grades. They may change when the remaining sets are completed."
    return ""


def pending_note(table: dict) -> str:
    if not table.get("pending"):
        return ""
    return "Not complete: " + "; ".join(f"{p['name']}: {p['label'].lower()}" + (f" ({', '.join(p['subjects'][:4])}{'…' if len(p['subjects']) > 4 else ''})" if p["subjects"] else "") for p in table["pending"])


# ======================================================================== PDF

def _pupil_rows(table: dict):
    f, order = table["fields"], table["order"]
    comps = table["components"]
    weighted_scheme = bool(table.get("scheme")) and table["scheme"]["method"] == "weighted"
    header, widths, right = [], [], []
    interim = table["status"] == "INTERIM"
    single = table["view"] == "set"
    fixed = {"subject": 32, "weighted_total": 18, "normalised": 18, "grade": 12, "subject_position": 12}
    shown = {"subject": True, "weighted_total": not single and f.get("weighted_total"), "normalised": not single and f.get("normalised") and weighted_scheme and interim,
             "grade": f.get("grade"), "subject_position": not single and f.get("subject_position")}
    used = sum(w for b, w in fixed.items() if b in order and shown[b])
    comp_width = max(18, int((178 - used) / max(len(comps), 1)))
    for block in order:
        if block == "subject":
            header.append("Subject"); widths.append(fixed["subject"] * mm if not single else 46 * mm)
        elif block == "components" and single:
            for key, label in (("raw", "Raw"), ("max", "Max"), ("percentage", "%"), ("weight", "Weight"), ("contribution", "Contribution")):
                if f.get(key):
                    header.append(label); widths.append(22 * mm); right.append(len(header) - 1)
        elif block == "components":
            for c in comps:
                header.append(component_header(c, table)); widths.append(comp_width * mm); right.append(len(header) - 1)
        elif block == "weighted_total" and not single and f.get("weighted_total"):
            total = next((r["total_weight"] for r in table["rows"] if r.get("total_weight")), None) if weighted_scheme else None
            header.append("So far" if interim else (f"Final ({g(total)})" if total else "Final")); widths.append(fixed["weighted_total"] * mm); right.append(len(header) - 1)
        elif block == "normalised" and not single and f.get("normalised") and weighted_scheme and interim:
            header.append("Normalised"); widths.append(fixed["normalised"] * mm); right.append(len(header) - 1)
        elif block == "grade" and f.get("grade"):
            header.append("Grade"); widths.append(fixed["grade"] * mm)
        elif block == "subject_position" and not single and f.get("subject_position"):
            header.append("Pos."); widths.append(fixed["subject_position"] * mm); right.append(len(header) - 1)
    rows = []
    for r in table["rows"]:
        out = []
        for block in order:
            if block == "subject":
                out.append(r["subject"])
            elif block == "components" and single:
                for key in ("raw", "max", "percentage", "weight", "contribution"):
                    if f.get(key):
                        out.append(g(r.get(key)) if r.get(key) is not None else r["state_label"] if key == "percentage" and r["percentage"] is None else "—")
            elif block == "components":
                by = {c["set_type"]: c for c in r["set_cells"]}
                out.extend(cell_text(by.get(c["set_type"]), f) for c in comps)
            elif block == "weighted_total" and not single and f.get("weighted_total"):
                if interim and r.get("weighted") and r.get("earned") is not None:
                    out.append(f"{g(r['earned'])}/{g(r['weight_assessed'])}")      # marks earned of the weight assessed so far
                else:
                    out.append(g(r["value"]))                                      # the final result, which is the sum when weighted and complete
            elif block == "normalised" and not single and f.get("normalised") and weighted_scheme and interim:
                out.append(f"{g(r['normalised'])}%")
            elif block == "grade" and f.get("grade"):
                out.append(r.get("grade") or "—")
            elif block == "subject_position" and not single and f.get("subject_position"):
                out.append(str(r["subject_position"]) if r.get("subject_position") else "—")
        rows.append(out)
    return header, rows, widths, tuple(right)


def _sheet_rows(table: dict):
    f = table["fields"]
    names = table["subjects"]
    consolidated = table["scope"] == "consolidated"
    show_stream = table["scope"] in ("class", "consolidated")
    header = ["Pos.", "Adm. no.", "Pupil"] + (["Stream"] if show_stream else []) + [n[:11] for n in names] + ["Avg"]
    sub_w = max(10, (180 - 10 - 20 - 38 - (16 if show_stream else 0) - 14) / max(len(names), 1))
    widths = [10 * mm, 20 * mm, 38 * mm] + ([16 * mm] if show_stream else []) + [sub_w * mm] * len(names) + [14 * mm]

    def cell(r, n):
        c = r["cells"].get(n)
        if c is None:
            return "—"
        if table["view"] == "set":
            return cell_text(c, {**f, "weight": False})
        return g(c["value"]) if c["value"] is not None else "—"

    rows = []
    sections = {s["stream"]: s for s in table.get("sections", [])}
    last = None
    for r in table["rows"]:
        if consolidated and last is not None and (r["stream"] or "No stream") != last:
            rows.append(_section_row(sections[last], names, show_stream))
        last = (r["stream"] or "No stream") if consolidated else None
        rows.append([str(r["position"] or "—"), r["admission_number"], r["name"]] + ([r["stream"] or "—"] if show_stream else []) + [cell(r, n) for n in names] + [g(r["average"])])
    if consolidated and last is not None:
        rows.append(_section_row(sections[last], names, show_stream))
    return header, rows, widths, tuple(range(3 + (1 if show_stream else 0), len(header)))


def _section_row(section: dict, names: list, show_stream: bool) -> list:
    return ["", "", f"{section['stream']} average ({section['pupils']})"] + ([""] if show_stream else []) + [g(section["means"].get(n)) for n in names] + [g(section["average"])]


def display_grid(table: dict) -> tuple[list, list]:
    """The report's table as text, exactly as the PDF prints it (also what the on-screen preview shows)."""
    header, rows, _, _ = _pupil_rows(table) if table["scope"] == "pupil" else _sheet_rows(table)
    return header, rows


def build_pdf(*, school, table: dict, sample: bool = False) -> bytes:
    branding = resolve(school.id)
    theme = pdf.Theme(branding.accent_color)
    ctx = table["context"]
    story = pdf.letterhead(school, branding, theme)
    story += [Paragraph(pdf.esc(table["title"].upper()), theme.h1)]
    if table["status"] in ("INTERIM", "EXAM SET RESULT"):
        label = "INTERIM (PROVISIONAL) RESULT" if table["status"] == "INTERIM" else "EXAMINATION SET RESULT"
        story.append(Paragraph(f"<b>{label}</b>: {pdf.esc(table.get('status_note', ''))}", pdf.BODY))
    story.append(Spacer(1, 4))
    if table["scope"] == "pupil":
        pairs = [("Pupil", ctx["pupil"]), ("Admission no.", ctx["admission_number"]), ("Class", f"{ctx['class_name']} {ctx['stream']}".strip()), ("Term", f"{ctx['academic_year']} — {ctx['term']}")]
        if ctx["set"]:
            pairs.append(("Examination set", ctx["set"]))
        story += [pdf.key_value_grid(pairs), Spacer(1, 4)]
        header, rows, widths, right = _pupil_rows(table)
    else:
        story += [pdf.key_value_grid([("Class", f"{ctx['class_name']} {ctx['stream']}".strip()), ("Term", f"{ctx['academic_year']} — {ctx['term']}")] + ([("Examination set", ctx["set"])] if ctx["set"] else [])), Spacer(1, 4)]
        header, rows, widths, right = _sheet_rows(table)
    if rows:
        story.append(pdf.data_table(header, rows, widths, right_cols=right, theme=theme))
    else:
        story.append(Paragraph("No results are recorded for this selection.", pdf.BODY))
    story.append(Spacer(1, 6))
    summary = table.get("summary", {})
    if table["scope"] == "pupil" and summary:
        bits = [("Average", g(summary.get("average")))]
        if summary.get("class_position"):
            bits.append(("Class position", str(summary["class_position"])))
        story.append(pdf.key_value_grid(bits + [(k.replace("_", " ").title(), str(v)) for k, v in (table.get("extras") or {}).items() if k in ("attendance", "conduct") and v not in (None, "")], cols=3))
    for note in (grade_note(table), method_note(table), pending_note(table)):
        if note:
            story += [Spacer(1, 4), Paragraph(pdf.esc(note), pdf.SMALL)]
    extras = table.get("extras") or {}
    for key, title in (("class_comment", "Class teacher’s comment"), ("head_comment", "Head teacher’s comment"), ("promotion", "Year-end decision")):
        if extras.get(key):
            story += [Spacer(1, 4), Paragraph(title, theme.h2), Paragraph(pdf.esc(str(extras[key])), pdf.BODY)]
    return pdf.build_pdf(story, title=table["title"], footer=f"{school.name} · {table['title']} · {ctx['academic_year']} {ctx['term']}",
                         watermark="INTERIM" if table["status"] == "INTERIM" else ("SAMPLE" if sample else ""))


# ======================================================================== Excel

NUMERIC = (("raw", "Raw"), ("max", "Max"), ("percentage", "%"), ("contribution", "Contribution"))


def excel_grid(table: dict) -> tuple[list, list]:
    """The same table as numbers: (header, rows). Excel keeps every figure numeric so it can be summed or sorted."""
    f = table["fields"]
    comps = table["components"]
    header, rows = [], []
    if table["scope"] == "pupil":
        header = ["Subject"]
        for c in comps:
            for key, label in NUMERIC:
                if f.get(key) and (table["view"] == "set" or key != "max" or f.get("raw")):
                    header.append(f"{c['name']} {label}")
            header.append(f"{c['name']} weight") if f.get("weight") and c.get("weight") is not None else None
            header.append(f"{c['name']} status")
        if table["view"] == "term":
            header += ["Weighted total", "Weight assessed", "Normalised %", "Final / value"]
        header += ["Grade", "Subject position"] if table["view"] == "term" else ["Grade"]
        header = [h for h in header if h]
        for r in table["rows"]:
            row = [r["subject"]]
            cells = [r] if table["view"] == "set" else [{c["set_type"]: c for c in r["set_cells"]}.get(x["set_type"]) for x in comps]
            for c, cell in zip(comps, cells):
                for key, _ in NUMERIC:
                    if f.get(key) and (table["view"] == "set" or key != "max" or f.get("raw")):
                        row.append(cell.get(key) if cell else None)
                if f.get("weight") and c.get("weight") is not None:
                    row.append(c["weight"])
                row.append(cell["state_label"] if cell else "Not held")
            if table["view"] == "term":
                row += [r.get("earned"), r.get("weight_assessed"), r.get("normalised"), r.get("value")]
            row += [r.get("grade") or ""] + ([r.get("subject_position")] if table["view"] == "term" else [])
            rows.append(row)
        return header, rows
    show_stream = table["scope"] in ("class", "consolidated")
    header = ["Position", "Admission number", "Pupil"] + (["Stream"] if show_stream else [])
    for n in table["subjects"]:
        if table["view"] == "set":
            header += [f"{n} {label}" for key, label in NUMERIC if f.get(key)] or [f"{n} %"]
        else:
            header.append(n)
    header += ["Average"]
    for r in table["rows"]:
        row = [r["position"], r["admission_number"], r["name"]] + ([r["stream"]] if show_stream else [])
        for n in table["subjects"]:
            c = r["cells"].get(n)
            if table["view"] == "set":
                keys = [key for key, _ in NUMERIC if f.get(key)] or ["percentage"]
                row += [c.get(k) if c else None for k in keys]
            else:
                row.append(c["value"] if c else None)
        row.append(r["average"])
        rows.append(row)
    return header, rows


def build_xlsx(*, school, table: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Results"
    ctx = table["context"]
    ws.append([table["title"]])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([f"{school.name}  ·  {ctx['academic_year']} {ctx['term']}  ·  {table['status']}"])
    if table.get("status_note"):
        ws.append([table["status_note"]])
        ws.cell(ws.max_row, 1).font = Font(bold=True, color="B00020")
    ws.append([])
    header, rows = excel_grid(table)
    ws.append(header)
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="E8EEF0")
    for r in rows:
        ws.append(r)
    for note in (grade_note(table), method_note(table), pending_note(table)):
        if note:
            ws.append([])
            ws.append([note])
    for col in ("A", "B", "C"):
        ws.column_dimensions[col].width = 22
    if table.get("sections"):
        sec = wb.create_sheet("Stream averages")
        sec.append(["Stream", "Pupils", "Average"] + table["subjects"])
        for c in sec[1]:
            c.font = Font(bold=True)
        for s in table["sections"]:
            sec.append([s["stream"], s["pupils"], s["average"]] + [s["means"].get(n) for n in table["subjects"]])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
