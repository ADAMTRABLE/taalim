import { useState, type FormEvent } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { SelectField, TextField } from "../components/ui/Field";
import { Notice } from "../components/ui/Confidential";
import { PupilPicker } from "../components/PupilPicker";
import { useAuthStore } from "../lib/authStore";
import { decodeJwtClaims } from "../lib/jwt";
import { DOCUMENT_MANAGE_ROLES, canSee } from "../lib/roles";
import { useStaffList } from "../lib/queries/staff";
import { useAddDocument, useDeleteDocument, useDocuments } from "../lib/queries/welfare";
import { errorMessage } from "../lib/queries/util";

const TYPES = [
  { value: "birth_cert", label: "Birth certificate" },
  { value: "transfer_letter", label: "Transfer letter" },
  { value: "id", label: "ID document" },
  { value: "certificate", label: "Certificate" },
  { value: "other", label: "Other" },
];
const typeLabel = Object.fromEntries(TYPES.map((t) => [t.value, t.label]));

export function DocumentsPage() {
  const role = useAuthStore((s) => (s.tokens ? decodeJwtClaims(s.tokens.access)?.role : undefined));
  const canManage = canSee(role, DOCUMENT_MANAGE_ROLES);
  const [filter, setFilter] = useState("");
  const list = useDocuments(filter);
  const add = useAddDocument();
  const del = useDeleteDocument();
  const staff = useStaffList();
  const [ownerType, setOwnerType] = useState<"pupil" | "staff" | "school">("pupil");
  const [pupil, setPupil] = useState("");
  const [staffId, setStaffId] = useState("");
  const [docType, setDocType] = useState("birth_cert");
  const [url, setUrl] = useState("");
  const [saved, setSaved] = useState(false);
  const schoolId = decodeJwtClaims(useAuthStore.getState().tokens?.access ?? "")?.school_id ?? "";

  const ownerId = ownerType === "pupil" ? pupil : ownerType === "staff" ? staffId : String(schoolId);

  function submit(e: FormEvent) {
    e.preventDefault();
    setSaved(false);
    add.mutate({ owner_type: ownerType, owner_id: ownerId, document_type: docType as never, file_url: url.trim() },
      { onSuccess: () => { setUrl(""); setSaved(true); } });
  }

  return (
    <AppShell>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Documents</h1>
      <p className="text-ink/60 text-sm mb-4">Birth certificates, transfer letters and other papers kept for pupils, staff and the school.</p>
      <Notice>
        This system keeps a <b>link</b> to each document, not the file itself. Store the scan somewhere your school controls (a shared drive, for example), then paste its web address here.
        Anyone with the link can open the file, so use a link that needs a sign-in.
      </Notice>
      <div className={`grid gap-6 ${canManage ? "lg:grid-cols-[minmax(0,26rem)_1fr]" : ""}`}>
        {canManage && (
          <Card>
            <h2 className="font-display text-xl font-medium text-ink mb-4">Add a document</h2>
            <form onSubmit={submit} className="space-y-4">
              <SelectField label="Belongs to" id="doc-owner-type" value={ownerType} onChange={(v) => setOwnerType(v as typeof ownerType)}
                options={[{ value: "pupil", label: "A pupil" }, { value: "staff", label: "A staff member" }, { value: "school", label: "The school" }]} />
              {ownerType === "pupil" && <PupilPicker id="doc-pupil" value={pupil} onChange={setPupil} />}
              {ownerType === "staff" && (
                <SelectField label="Staff member" id="doc-staff" value={staffId} onChange={setStaffId} required placeholder="Choose…"
                  options={(staff.data ?? []).map((s) => ({ value: s.id, label: `${s.first_name} ${s.last_name}` }))} />
              )}
              <SelectField label="Kind of document" id="doc-type" value={docType} onChange={setDocType} options={TYPES} />
              <TextField label="Link to the file" id="doc-url" type="url" inputMode="url" placeholder="https://…" value={url} onChange={(e) => setUrl(e.target.value)} required />
              {add.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(add.error)}</p>}
              {saved && <p role="status" className="text-sm text-chalkboard">Document added.</p>}
              <Button type="submit" disabled={add.isPending || !ownerId || !url.trim()}>{add.isPending ? "Saving…" : "Add document"}</Button>
            </form>
          </Card>
        )}
        <div>
          <div className="flex items-end justify-between gap-3 mb-4">
            <h2 className="font-display text-xl font-medium text-ink">All documents</h2>
            <div className="w-44">
              <SelectField label="Show" id="doc-filter" value={filter} onChange={setFilter}
                options={[{ value: "", label: "Everything" }, { value: "pupil", label: "Pupils" }, { value: "staff", label: "Staff" }, { value: "school", label: "School" }]} />
            </div>
          </div>
          {list.isLoading && <p className="text-sm text-ink/50">Loading…</p>}
          {list.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(list.error)}</p>}
          {list.data?.length === 0 && <p className="text-sm text-ink/40">No documents yet.</p>}
          <ul className="space-y-3">
            {list.data?.map((d) => (
              <li key={d.id}>
                <Card className="py-4 flex items-center justify-between gap-4">
                  <div className="min-w-0">
                    <p className="font-semibold text-ink">{typeLabel[d.document_type ?? "other"] ?? d.document_type}</p>
                    <p className="text-sm text-ink/70 truncate">{d.owner_name}</p>
                    <a href={d.file_url} target="_blank" rel="noopener noreferrer" className="text-sm text-chalkboard underline underline-offset-2">Open file</a>
                  </div>
                  {canManage && (
                    <button className="text-xs text-stamp underline underline-offset-2" disabled={del.isPending}
                      onClick={() => { if (window.confirm(`Remove this ${typeLabel[d.document_type ?? "other"] ?? "document"} for ${d.owner_name}? The file itself is not deleted.`)) del.mutate(d.id); }}>
                      Remove
                    </button>
                  )}
                </Card>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </AppShell>
  );
}
