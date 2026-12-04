import { useState, type FormEvent } from "react";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { SelectField, TextField } from "../../components/ui/Field";
import { PupilPicker } from "../../components/PupilPicker";
import { useAuthStore } from "../../lib/authStore";
import { decodeJwtClaims } from "../../lib/jwt";
import { useAcademicYears, useTerms } from "../../lib/queries/academics";
import { useBursaries, useDecideBursary, useEndBursary, useRequestBursary } from "../../lib/queries/bursaries";
import { errorMessage } from "../../lib/queries/util";
import { formatUGX, parseUGX } from "../../lib/money";

const KINDS = [
  { value: "scholarship", label: "Scholarship" }, { value: "bursary", label: "Bursary" }, { value: "sibling", label: "Sibling discount" },
  { value: "staff_child", label: "Staff child" }, { value: "other", label: "Other" },
];
const APPROVERS = ["school_admin", "head_teacher"];

export function BursariesTab() {
  const tokens = useAuthStore((s) => s.tokens);
  const role = tokens ? decodeJwtClaims(tokens.access)?.role : undefined;
  const canApprove = !!role && APPROVERS.includes(role);
  const [status, setStatus] = useState("");
  const list = useBursaries(status);
  const decide = useDecideBursary();
  const end = useEndBursary();
  const [acting, setActing] = useState<{ id: string; mode: "reject" | "end" } | null>(null);
  const [note, setNote] = useState("");

  return (
    <>
      <RequestForm />
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-4">
        <SelectField label="Status" id="bur-status" value={status} onChange={setStatus} placeholder="Any status"
          options={["requested", "approved", "rejected", "revoked"].map((s) => ({ value: s, label: s === "revoked" ? "ended" : s }))} />
      </div>
      {(decide.error || end.error) && <p role="alert" className="text-sm text-stamp mb-3">{errorMessage(decide.error ?? end.error)}</p>}
      <Card className="p-0 overflow-hidden">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wide text-ink/50 border-b border-ink/10">
              <th className="px-4 py-3">Pupil</th><th className="px-4 py-3">Kind</th><th className="px-4 py-3">Value</th><th className="px-4 py-3">Year / term</th>
              <th className="px-4 py-3">Status</th><th className="px-4 py-3">Given so far</th><th />
            </tr>
          </thead>
          <tbody className="divide-y divide-ink/5">
            {list.data?.map((b) => (
              <tr key={b.id}>
                <td className="px-4 py-3">{b.pupil_name}<div className="font-data text-xs text-ink/50">{b.admission_number}</div></td>
                <td className="px-4 py-3">{b.kind_label}{b.sponsor ? <div className="text-xs text-ink/50">by {b.sponsor}</div> : null}</td>
                <td className="px-4 py-3 font-data">{b.percent ? `${b.percent}%` : formatUGX(b.amount_minor_units ?? 0)}{b.fee_item_name ? ` of ${b.fee_item_name}` : ""}</td>
                <td className="px-4 py-3">{b.academic_year_name}{b.term_name ? ` · ${b.term_name}` : " · every term"}</td>
                <td className="px-4 py-3 capitalize">{b.status_label}</td>
                <td className="px-4 py-3 font-data">{b.value_granted_minor_units ? formatUGX(b.value_granted_minor_units) : "—"}</td>
                <td className="px-4 py-3 text-right">
                  {acting?.id === b.id ? (
                    <form className="flex items-center justify-end gap-2" onSubmit={(e) => {
                      e.preventDefault();
                      const done = { onSuccess: () => setActing(null) };
                      if (acting.mode === "end") end.mutate({ id: b.id, note }, done);
                      else decide.mutate({ id: b.id, approve: false, note }, done);
                    }}>
                      <input aria-label="Reason" required value={note} onChange={(e) => setNote(e.target.value)} className="border border-ink/20 rounded-sm px-2 py-1 text-xs" placeholder="Reason" />
                      <button className="text-xs text-stamp underline" type="submit">Confirm</button>
                      <button className="text-xs underline" type="button" onClick={() => setActing(null)}>Cancel</button>
                    </form>
                  ) : (
                    <>
                      {b.status === "requested" && canApprove && (
                        <>
                          <button className="text-xs text-chalkboard underline mr-3" onClick={() => decide.mutate({ id: b.id, approve: true, note: "" })}>Approve</button>
                          <button className="text-xs text-stamp underline" onClick={() => { setActing({ id: b.id, mode: "reject" }); setNote(""); }}>Reject</button>
                        </>
                      )}
                      {b.status === "approved" && canApprove && (
                        <button className="text-xs text-stamp underline" onClick={() => { setActing({ id: b.id, mode: "end" }); setNote(""); }}>End award</button>
                      )}
                      {b.status === "requested" && !canApprove && <span className="text-xs text-ink/50">Awaiting approval</span>}
                    </>
                  )}
                </td>
              </tr>
            ))}
            {list.data?.length === 0 && <tr><td colSpan={7} className="px-4 py-6 text-ink/50">No bursaries or discounts yet.</td></tr>}
          </tbody>
        </table>
      </Card>
    </>
  );
}

function RequestForm() {
  const years = useAcademicYears();
  const terms = useTerms();
  const request = useRequestBursary();
  const [pupil, setPupil] = useState("");
  const [kind, setKind] = useState("bursary");
  const [year, setYear] = useState("");
  const [term, setTerm] = useState("");
  const [mode, setMode] = useState<"percent" | "amount">("percent");
  const [value, setValue] = useState("");
  const [item, setItem] = useState("");
  const [sponsor, setSponsor] = useState("");
  const [reason, setReason] = useState("");

  function submit(e: FormEvent) {
    e.preventDefault();
    const body = {
      pupil, kind, academic_year: year, term: term || null, reason, sponsor, fee_item_name: item,
      percent: mode === "percent" ? Number(value) : null,
      amount_minor_units: mode === "amount" ? parseUGX(value) : null,
    } as never;
    request.mutate(body, { onSuccess: () => { setPupil(""); setValue(""); setReason(""); setSponsor(""); setItem(""); } });
  }

  return (
    <Card className="mb-6">
      <h2 className="font-display text-lg mb-1">Request a bursary or discount</h2>
      <p className="text-sm text-ink/60 mb-4">A head teacher or administrator approves it before it changes any bill.</p>
      <form onSubmit={submit} className="grid grid-cols-2 md:grid-cols-4 gap-4 items-end">
        <div className="col-span-2"><PupilPicker id="bur-pupil" value={pupil} onChange={setPupil} /></div>
        <SelectField label="Kind" id="bur-kind" value={kind} onChange={setKind} options={KINDS} />
        <SelectField label="Academic year" id="bur-year" value={year} onChange={(v) => { setYear(v); setTerm(""); }} placeholder="Choose…" required
          options={(years.data ?? []).map((y) => ({ value: y.id, label: y.name }))} />
        <SelectField label="Term" id="bur-term" value={term} onChange={setTerm} placeholder="Every term"
          options={(terms.data ?? []).filter((t) => t.academic_year === year).map((t) => ({ value: t.id, label: t.name }))} />
        <SelectField label="Given as" id="bur-mode" value={mode} onChange={(v) => setMode(v as "percent" | "amount")}
          options={[{ value: "percent", label: "Percent of fees" }, { value: "amount", label: "Fixed UGX per term" }]} />
        <TextField label={mode === "percent" ? "Percent" : "UGX per term"} id="bur-value" value={value} onChange={(e) => setValue(e.target.value)} required />
        <TextField label="Only this fee item (optional)" id="bur-item" value={item} onChange={(e) => setItem(e.target.value)} placeholder="Tuition" />
        <TextField label="Sponsor (optional)" id="bur-sponsor" value={sponsor} onChange={(e) => setSponsor(e.target.value)} />
        <div className="col-span-2"><TextField label="Reason" id="bur-reason" value={reason} onChange={(e) => setReason(e.target.value)} required /></div>
        <div className="col-span-2 md:col-span-4">
          <Button type="submit" disabled={request.isPending || !pupil}>{request.isPending ? "Sending…" : "Send for approval"}</Button>
        </div>
      </form>
      {request.error && <p role="alert" className="text-sm text-stamp mt-3">{errorMessage(request.error)}</p>}
    </Card>
  );
}
