import { useState, type FormEvent } from "react";
import { useParams, Link } from "react-router-dom";
import { AppShell } from "../components/layout/AppShell";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { TextField, SelectField } from "../components/ui/Field";
import {
  usePupil,
  useEnrollmentsForPupil,
  useTransfersForPupil,
  usePromotePupil,
  useTransferPupilOut,
} from "../lib/queries/pupils";
import { useAcademicYears, useClassLevels, useStreams } from "../lib/queries/academics";
import {
  usePupilGuardianLinks,
  useGuardians,
  useCreateGuardian,
  useLinkGuardianToPupil,
  useUnlinkGuardian,
  useCreatePortalAccount,
} from "../lib/queries/guardians";
import { errorMessage } from "../lib/queries/util";
import { downloadStatement } from "../lib/queries/bursaries";
import { useAuthStore } from "../lib/authStore";
import { decodeJwtClaims } from "../lib/jwt";
import { ADMISSION_ROLES, FINANCE_REPORT_ROLES, canSee } from "../lib/roles";
import { useResetPortalPassword } from "../lib/queries/parentRequests";
import { ProfileSection } from "./pupil/ProfileSection";

export function PupilDetailPage() {
  const { id } = useParams<{ id: string }>();
  const tokens = useAuthStore((s) => s.tokens);
  const role = tokens ? decodeJwtClaims(tokens.access)?.role : undefined;
  const { data: pupil, isLoading } = usePupil(id);
  const { data: enrollments } = useEnrollmentsForPupil(id);
  const { data: transfers } = useTransfersForPupil(id);

  const activeEnrollment = enrollments?.find((e) => e.status === "active");

  if (isLoading) {
    return (
      <AppShell>
        <p className="text-sm text-ink/50">Loading…</p>
      </AppShell>
    );
  }

  if (!pupil) {
    return (
      <AppShell>
        <p className="text-stamp">Pupil not found.</p>
      </AppShell>
    );
  }

  return (
    <AppShell>
      <Link to="/pupils" className="text-sm text-ink/50 hover:text-ink mb-4 inline-block">
        ← Back to pupils
      </Link>

      <div className="flex items-start justify-between mb-8">
        <div>
          <h1 className="font-display text-3xl font-medium text-ink mb-1">
            {pupil.first_name} {pupil.last_name}
          </h1>
          <p className="font-data text-sm text-ink/50">{pupil.admission_number}</p>
        </div>
        <div className="flex items-center gap-4 mt-2">
          <StatementButton pupilId={pupil.id} name={`${pupil.first_name}-${pupil.last_name}`} />
          <span className="text-xs uppercase tracking-wide text-chalkboard-light font-semibold">{pupil.status}</span>
        </div>
      </div>

      <div className="grid md:grid-cols-2 gap-8">
        <div className="space-y-8">
          <ProfileSection pupilId={pupil.id} canEdit={canSee(role, ADMISSION_ROLES)} />
          <EnrollmentSection pupilId={pupil.id} activeEnrollment={activeEnrollment} enrollments={enrollments ?? []} />
          <TransfersSection transfers={transfers ?? []} pupilId={pupil.id} pupilStatus={pupil.status} />
        </div>
        <GuardiansSection pupilId={pupil.id} />
      </div>
    </AppShell>
  );
}

// --- Enrollment history + Promote action --------------------------------

function EnrollmentSection({
  pupilId,
  activeEnrollment,
  enrollments,
}: {
  pupilId: string;
  activeEnrollment: { academic_year: string; class_level?: string | null; stream?: string | null } | undefined;
  enrollments: { id: string; academic_year: string; class_level?: string | null; stream?: string | null; enrollment_type: string; status: string }[];
}) {
  const { data: years } = useAcademicYears();
  const { data: classLevels } = useClassLevels();
  const { data: streams } = useStreams();
  const [showPromote, setShowPromote] = useState(false);
  const promotePupil = usePromotePupil(pupilId);

  const [academicYear, setAcademicYear] = useState("");
  const [classLevel, setClassLevel] = useState("");
  const [stream, setStream] = useState("");

  const yearName = (id: string) => years?.find((y) => y.id === id)?.name ?? id;
  const classLevelName = (id: string | null | undefined) => (id ? classLevels?.find((c) => c.id === id)?.name ?? id : null);
  const streamName = (id: string | null | undefined) => (id ? streams?.find((s) => s.id === id)?.name ?? id : null);

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    promotePupil.mutate(
      { academic_year: academicYear, class_level: classLevel || undefined, stream: stream || undefined },
      { onSuccess: () => setShowPromote(false) },
    );
  }

  return (
    <section>
      <div className="flex items-center justify-between mb-3">
        <h2 className="font-display text-xl font-medium text-ink">Enrollment</h2>
        <Button variant="secondary" onClick={() => setShowPromote((s) => !s)}>
          {showPromote ? "Cancel" : "Promote / move class"}
        </Button>
      </div>

      {activeEnrollment && (
        <Card className="mb-4">
          <p className="text-xs uppercase tracking-wide text-marigold font-semibold mb-1">Current</p>
          <p className="text-sm">
            {yearName(activeEnrollment.academic_year)} — {classLevelName(activeEnrollment.class_level)}
            {streamName(activeEnrollment.stream) ? ` ${streamName(activeEnrollment.stream)}` : ""}
          </p>
        </Card>
      )}

      {showPromote && (
        <Card className="mb-4">
          <form onSubmit={handleSubmit} className="grid gap-3">
            <SelectField label="Academic year" id="promote-year" value={academicYear} onChange={setAcademicYear} placeholder="Choose…" required options={(years ?? []).map((y) => ({ value: y.id, label: y.name }))} />
            <SelectField label="Class level" id="promote-class" value={classLevel} onChange={(v) => { setClassLevel(v); setStream(""); }} placeholder="Choose…" options={(classLevels ?? []).map((c) => ({ value: c.id, label: c.name }))} />
            <SelectField label="Stream (optional)" id="promote-stream" value={stream} onChange={setStream} placeholder="No stream" options={(streams ?? []).filter((s) => s.class_level === classLevel).map((s) => ({ value: s.id, label: s.name }))} />
            <div>
              <Button type="submit" disabled={promotePupil.isPending}>
                {promotePupil.isPending ? "Saving…" : "Confirm move"}
              </Button>
            </div>
            {promotePupil.error && (
              <p role="alert" className="text-sm text-stamp">
                {typeof promotePupil.error === "object" && promotePupil.error && "detail" in promotePupil.error
                  ? String((promotePupil.error as { detail: unknown }).detail)
                  : "Could not move this pupil."}
              </p>
            )}
          </form>
        </Card>
      )}

      <details className="text-sm text-ink/60">
        <summary className="cursor-pointer">History ({enrollments.length})</summary>
        <ul className="mt-2 space-y-1 divide-y divide-ink/5">
          {enrollments.map((e) => (
            <li key={e.id} className="py-1.5">
              {yearName(e.academic_year)} — {classLevelName(e.class_level)}
              {streamName(e.stream) ? ` ${streamName(e.stream)}` : ""} · {e.enrollment_type} · {e.status}
            </li>
          ))}
        </ul>
      </details>
    </section>
  );
}

// --- Transfer out --------------------------------------------------------

function TransfersSection({
  transfers,
  pupilId,
  pupilStatus,
}: {
  transfers: { id: string; transfer_type: string; transfer_date: string; destination_school_name?: string | null }[];
  pupilId: string;
  pupilStatus: string;
}) {
  const [showForm, setShowForm] = useState(false);
  const transferOut = useTransferPupilOut(pupilId);
  const [destination, setDestination] = useState("");
  const [reason, setReason] = useState("");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    transferOut.mutate({ destination_school_name: destination, reason }, { onSuccess: () => setShowForm(false) });
  }

  return (
    <section>
      <div className="flex items-center justify-between mb-3">
        <h2 className="font-display text-xl font-medium text-ink">Transfers</h2>
        {pupilStatus === "active" && (
          <Button variant="danger" onClick={() => setShowForm((s) => !s)}>
            {showForm ? "Cancel" : "Transfer out"}
          </Button>
        )}
      </div>

      {showForm && (
        <Card className="mb-4">
          <form onSubmit={handleSubmit} className="grid gap-3">
            <TextField label="Destination school (optional)" id="transfer-dest" value={destination} onChange={(e) => setDestination(e.target.value)} />
            <TextField label="Reason (optional)" id="transfer-reason" value={reason} onChange={(e) => setReason(e.target.value)} />
            <div>
              <Button type="submit" variant="danger" disabled={transferOut.isPending}>
                {transferOut.isPending ? "Processing…" : "Confirm transfer out"}
              </Button>
            </div>
          </form>
        </Card>
      )}

      {transfers.length === 0 ? (
        <p className="text-sm text-ink/40">No transfers on record.</p>
      ) : (
        <ul className="text-sm space-y-1 divide-y divide-ink/5">
          {transfers.map((t) => (
            <li key={t.id} className="py-1.5">
              {t.transfer_type} · {t.transfer_date} {t.destination_school_name ? `→ ${t.destination_school_name}` : ""}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

// --- Guardians -------------------------------------------------------

function GuardiansSection({ pupilId }: { pupilId: string }) {
  const { data: links, isLoading } = usePupilGuardianLinks(pupilId);
  const { data: guardians } = useGuardians();
  const unlinkGuardian = useUnlinkGuardian();
  const [showLinkExisting, setShowLinkExisting] = useState(false);
  const [showNewGuardian, setShowNewGuardian] = useState(false);

  const linkedGuardianIds = new Set((links ?? []).map((l) => l.guardian));
  const unlinkedGuardians = (guardians ?? []).filter((g) => !linkedGuardianIds.has(g.id));

  return (
    <section>
      <div className="flex items-center justify-between mb-3">
        <h2 className="font-display text-xl font-medium text-ink">Guardians</h2>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => { setShowLinkExisting((s) => !s); setShowNewGuardian(false); }}>
            Link existing
          </Button>
          <Button variant="secondary" onClick={() => { setShowNewGuardian((s) => !s); setShowLinkExisting(false); }}>
            New guardian
          </Button>
        </div>
      </div>

      {showLinkExisting && <LinkExistingGuardianForm pupilId={pupilId} guardians={unlinkedGuardians} onDone={() => setShowLinkExisting(false)} />}
      {showNewGuardian && <NewGuardianForm pupilId={pupilId} onDone={() => setShowNewGuardian(false)} />}

      {isLoading ? (
        <p className="text-sm text-ink/50">Loading…</p>
      ) : (links ?? []).length === 0 ? (
        <p className="text-sm text-ink/40">No guardians linked yet.</p>
      ) : (
        <ul className="space-y-2">
          {(links ?? []).map((link) => {
            const guardian = guardians?.find((g) => g.id === link.guardian);
            return (
              <Card key={link.id} className="flex items-center justify-between py-3">
                <div className="text-sm">
                  <span className="font-medium">{guardian ? `${guardian.first_name} ${guardian.last_name}` : link.guardian}</span>
                  <span className="text-ink/50"> · {link.relationship_type}</span>
                  {link.is_primary_contact && <span className="text-marigold text-xs uppercase tracking-wide font-semibold ml-2">Primary</span>}
                  {guardian?.phone && <span className="block text-ink/50 font-data text-xs mt-0.5">{guardian.phone}</span>}
                  {guardian && <PortalLogin guardianId={guardian.id} hasAccount={guardian.has_portal_account} hasPhone={!!guardian.phone} />}
                </div>
                <button
                  onClick={() => unlinkGuardian.mutate({ linkId: link.id, pupilId })}
                  className="text-xs text-stamp hover:underline underline-offset-2"
                >
                  Unlink
                </button>
              </Card>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function LinkExistingGuardianForm({
  pupilId,
  guardians,
  onDone,
}: {
  pupilId: string;
  guardians: { id: string; first_name: string; last_name: string }[];
  onDone: () => void;
}) {
  const [guardianId, setGuardianId] = useState("");
  const [relationship, setRelationship] = useState("");
  const linkGuardian = useLinkGuardianToPupil();

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    linkGuardian.mutate(
      { guardianId, pupil: pupilId, relationship_type: relationship as "mother" | "father" | "guardian" | "other" },
      { onSuccess: onDone },
    );
  }

  return (
    <Card className="mb-4">
      <form onSubmit={handleSubmit} className="grid gap-3">
        <SelectField label="Guardian" id="link-guardian" value={guardianId} onChange={setGuardianId} placeholder="Choose…" required options={guardians.map((g) => ({ value: g.id, label: `${g.first_name} ${g.last_name}` }))} />
        <SelectField
          label="Relationship"
          id="link-relationship"
          value={relationship}
          onChange={setRelationship}
          placeholder="Choose…"
          required
          options={[
            { value: "mother", label: "Mother" },
            { value: "father", label: "Father" },
            { value: "guardian", label: "Guardian" },
            { value: "other", label: "Other" },
          ]}
        />
        <div>
          <Button type="submit" disabled={linkGuardian.isPending || !guardianId}>
            {linkGuardian.isPending ? "Linking…" : "Link guardian"}
          </Button>
        </div>
      </form>
    </Card>
  );
}

function NewGuardianForm({ pupilId, onDone }: { pupilId: string; onDone: () => void }) {
  const createGuardian = useCreateGuardian();
  const linkGuardian = useLinkGuardianToPupil();
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [phone, setPhone] = useState("");
  const [relationship, setRelationship] = useState("");

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    createGuardian.mutate(
      { first_name: firstName, last_name: lastName, phone: phone || undefined },
      {
        // `guardian.id` comes straight from the mutation's own result,
        // never a stale render — this is exactly the case
        // useLinkGuardianToPupil's mutation-variable design fixes.
        onSuccess: (guardian) => {
          linkGuardian.mutate(
            { guardianId: guardian.id, pupil: pupilId, relationship_type: relationship as "mother" | "father" | "guardian" | "other" },
            { onSuccess: onDone },
          );
        },
      },
    );
  }

  return (
    <Card className="mb-4">
      <form onSubmit={handleSubmit} className="grid gap-3">
        <TextField label="First name" id="new-guardian-first" value={firstName} onChange={(e) => setFirstName(e.target.value)} required />
        <TextField label="Last name" id="new-guardian-last" value={lastName} onChange={(e) => setLastName(e.target.value)} required />
        <TextField label="Phone (optional)" id="new-guardian-phone" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+256700000001" />
        <SelectField
          label="Relationship"
          id="new-guardian-relationship"
          value={relationship}
          onChange={setRelationship}
          placeholder="Choose…"
          required
          options={[
            { value: "mother", label: "Mother" },
            { value: "father", label: "Father" },
            { value: "guardian", label: "Guardian" },
            { value: "other", label: "Other" },
          ]}
        />
        <div>
          <Button type="submit" disabled={createGuardian.isPending}>
            {createGuardian.isPending ? "Adding…" : "Add and link guardian"}
          </Button>
        </div>
      </form>
    </Card>
  );
}

/**
 * Parent-portal login for one guardian. The generated password is shown
 * once, right here — it is not stored readably, so closing this box
 * without noting it means resetting it through the school admin.
 */
function PortalLogin({ guardianId, hasAccount, hasPhone }: { guardianId: string; hasAccount: boolean; hasPhone: boolean }) {
  const create = useCreatePortalAccount();
  const reset = useResetPortalPassword();
  const [issued, setIssued] = useState<{ username: string; password: string } | null>(null);

  if (issued) {
    return (
      <div role="status" className="mt-2 rounded border border-marigold/40 bg-marigold/10 px-3 py-2 text-xs">
        <p className="font-semibold text-ink">Give the parent these details now — the password is not shown again. They will be asked to choose their own at first sign-in.</p>
        <p className="mt-1 font-data">Login: {issued.username}</p>
        <p className="font-data">Password: {issued.password}</p>
        <button className="mt-1 underline underline-offset-2" onClick={() => setIssued(null)}>I have noted it</button>
      </div>
    );
  }
  if (hasAccount) {
    return (
      <span className="block text-xs text-chalkboard-light mt-0.5">
        Parent portal login active ·{" "}
        <button className="underline underline-offset-2" disabled={reset.isPending} onClick={() => reset.mutate(guardianId, { onSuccess: (r) => setIssued({ username: r.username, password: r.password ?? "" }) })}>
          {reset.isPending ? "Resetting…" : "Reset password"}
        </button>
        {reset.isError && <span role="alert" className="block text-stamp">{errorMessage(reset.error)}</span>}
      </span>
    );
  }
  if (!hasPhone) return <span className="block text-xs text-ink/40 mt-0.5">Add a phone number to enable a portal login</span>;
  return (
    <>
      <button
        className="mt-1 text-xs underline underline-offset-2 text-chalkboard"
        disabled={create.isPending}
        onClick={() => create.mutate(guardianId, { onSuccess: (r) => setIssued({ username: r.username, password: r.password }) })}
      >
        {create.isPending ? "Creating…" : "Create parent portal login"}
      </button>
      {create.isError && <span role="alert" className="block text-xs text-stamp">{errorMessage(create.error)}</span>}
    </>
  );
}

function StatementButton({ pupilId, name }: { pupilId: string; name: string }) {
  const tokens = useAuthStore((s) => s.tokens);
  const role = tokens ? decodeJwtClaims(tokens.access)?.role : undefined;
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  if (!canSee(role, FINANCE_REPORT_ROLES)) return null;
  return (
    <span>
      <button className="text-sm text-chalkboard underline" disabled={busy} onClick={async () => {
        setBusy(true); setErr("");
        try { await downloadStatement(pupilId, `fee-statement-${name}.pdf`); } catch (e) { setErr(errorMessage(e)); } finally { setBusy(false); }
      }}>{busy ? "Preparing…" : "Fee statement (PDF)"}</button>
      {err && <span role="alert" className="text-xs text-stamp ml-2">{err}</span>}
    </span>
  );
}
