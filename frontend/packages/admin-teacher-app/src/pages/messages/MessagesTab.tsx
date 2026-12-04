import { useState, type FormEvent } from "react";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { SelectField } from "../../components/ui/Field";
import { PupilPicker } from "../../components/PupilPicker";
import { useClassOptions } from "../../lib/classOptions";
import { useTerms } from "../../lib/queries/academics";
import {
  useMessageDetail, useMessages, useSendFeeReminder, useSendMessage, type Message, type SendMessageInput,
} from "../../lib/queries/communication";
import { errorMessage } from "../../lib/queries/util";

const AUDIENCES = [
  { value: "school_wide", label: "Every guardian in the school" },
  { value: "class", label: "Guardians of one class" },
  { value: "individual", label: "Guardians of one pupil" },
];
const SMS_SEGMENT = 160;

export function MessagesTab({ smsConfigured }: { smsConfigured: boolean }) {
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,26rem)_1fr]">
      <div className="space-y-6">
        <Compose smsConfigured={smsConfigured} />
        <FeeReminder smsConfigured={smsConfigured} />
      </div>
      <History />
    </div>
  );
}

function Compose({ smsConfigured }: { smsConfigured: boolean }) {
  const send = useSendMessage();
  const { options } = useClassOptions();
  const [audience, setAudience] = useState("school_wide");
  const [classKey, setClassKey] = useState("");
  const [pupil, setPupil] = useState("");
  const [body, setBody] = useState("");
  const [result, setResult] = useState<string | null>(null);

  function submit(e: FormEvent) {
    e.preventDefault();
    setResult(null);
    const input: SendMessageInput = { body: body.trim(), audience_type: audience as SendMessageInput["audience_type"] };
    if (audience === "class") {
      const opt = options.find((o) => o.value === classKey);
      if (opt?.stream) input.stream = opt.stream;
      else if (opt?.classLevel) input.class_level = opt.classLevel;
    }
    if (audience === "individual") input.pupil = pupil;
    send.mutate(input, {
      onSuccess: (m) => {
        const n = m.recipient_count;
        setBody("");
        setResult(
          n === 0
            ? "Nobody received this: no guardians are linked to the pupils in that audience."
            : smsConfigured ? `Sent to ${n} guardian${n === 1 ? "" : "s"}.` : `Saved for ${n} guardian${n === 1 ? "" : "s"} — queued, not sent (no SMS service connected).`,
        );
      },
    });
  }

  const segments = Math.max(1, Math.ceil(body.length / SMS_SEGMENT));
  const ready = body.trim() && (audience === "school_wide" || (audience === "class" && classKey) || (audience === "individual" && pupil));

  return (
    <Card>
      <h2 className="font-display text-xl font-medium text-ink mb-4">New message</h2>
      <form onSubmit={submit} className="space-y-4">
        <SelectField label="Send to" id="msg-audience" value={audience} onChange={setAudience} options={AUDIENCES} />
        {audience === "class" && (
          <SelectField label="Class" id="msg-class" value={classKey} onChange={setClassKey} placeholder="Choose a class…" required
            options={options.map((o) => ({ value: o.value, label: o.label }))} />
        )}
        {audience === "individual" && <PupilPicker id="msg-pupil" value={pupil} onChange={setPupil} />}
        <div>
          <label htmlFor="msg-body" className="block text-xs font-semibold uppercase tracking-wide text-ink/60 mb-1.5">Message</label>
          <textarea
            id="msg-body" rows={5} value={body} onChange={(e) => setBody(e.target.value)} required
            className="w-full border border-ink/20 bg-white rounded-sm px-3 py-2 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-marigold"
          />
          <p className="text-xs text-ink/50 mt-1">{body.length} characters · {segments} SMS part{segments === 1 ? "" : "s"} per guardian ({SMS_SEGMENT} characters each)</p>
        </div>
        {send.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(send.error)}</p>}
        {result && <p role="status" className="text-sm text-ink">{result}</p>}
        <Button type="submit" disabled={send.isPending || !ready}>{send.isPending ? "Sending…" : smsConfigured ? "Send message" : "Save message (queued)"}</Button>
      </form>
    </Card>
  );
}

function FeeReminder({ smsConfigured }: { smsConfigured: boolean }) {
  const terms = useTerms();
  const remind = useSendFeeReminder();
  const [term, setTerm] = useState("");
  const [confirming, setConfirming] = useState(false);
  const count = remind.data?.length;
  return (
    <Card>
      <h2 className="font-display text-xl font-medium text-ink mb-1">Fee reminders</h2>
      <p className="text-sm text-ink/60 mb-4">One reminder per pupil who still owes fees for the term. Use it once, not repeatedly.</p>
      <SelectField label="Term" id="rem-term" value={term} onChange={(v) => { setTerm(v); setConfirming(false); }} placeholder="Choose a term…"
        options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))} />
      <div className="mt-4 flex items-center gap-3">
        {!confirming ? (
          <Button variant="secondary" disabled={!term || remind.isPending} onClick={() => setConfirming(true)}>Send reminders…</Button>
        ) : (
          <>
            <Button disabled={remind.isPending} onClick={() => remind.mutate(term, { onSettled: () => setConfirming(false) })}>
              {remind.isPending ? "Working…" : "Yes, send to everyone who owes"}
            </Button>
            <Button variant="secondary" onClick={() => setConfirming(false)}>Cancel</Button>
          </>
        )}
      </div>
      {remind.isError && <p role="alert" className="text-sm text-stamp mt-3">{errorMessage(remind.error)}</p>}
      {count !== undefined && (
        <p role="status" className="text-sm mt-3">
          {count === 0 ? "Nobody owes fees for that term, so nothing was created." : `${count} reminder${count === 1 ? "" : "s"} ${smsConfigured ? "sent" : "saved as queued"}.`}
        </p>
      )}
    </Card>
  );
}

function History() {
  const messages = useMessages();
  const [open, setOpen] = useState<string | null>(null);
  const rows = messages.data?.pages.flatMap((p) => p.results) ?? [];
  return (
    <div>
      <h2 className="font-display text-xl font-medium text-ink mb-4">History</h2>
      {messages.isLoading && <p className="text-sm text-ink/50">Loading…</p>}
      {messages.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(messages.error)}</p>}
      {!messages.isLoading && rows.length === 0 && <p className="text-sm text-ink/40">No messages yet.</p>}
      <ul className="space-y-3">
        {rows.map((m) => (
          <li key={m.id}>
            <Card className="py-4">
              <button className="w-full text-left" aria-expanded={open === m.id} onClick={() => setOpen(open === m.id ? null : m.id)}>
                <div className="flex justify-between gap-3 text-xs text-ink/50">
                  <span>{audienceLabel(m)} · {m.trigger_type.replace(/_/g, " ")}</span>
                  <time dateTime={m.sent_at ?? undefined}>{m.sent_at ? new Date(m.sent_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }) : ""}</time>
                </div>
                <p className="text-sm text-ink mt-1 line-clamp-2">{m.body}</p>
                <DeliverySummary m={m} />
              </button>
              {open === m.id && <Recipients id={m.id} />}
            </Card>
          </li>
        ))}
      </ul>
      {messages.hasNextPage && (
        <div className="mt-4"><Button variant="secondary" onClick={() => void messages.fetchNextPage()} disabled={messages.isFetchingNextPage}>
          {messages.isFetchingNextPage ? "Loading…" : "Older messages"}
        </Button></div>
      )}
    </div>
  );
}

const audienceLabel = (m: Message) => (m.audience_type === "school_wide" ? "Whole school" : m.audience_type === "class" ? "A class" : "One pupil");

function DeliverySummary({ m }: { m: Message }) {
  const c = m.status_counts;
  if (m.recipient_count === 0) return <p className="text-xs text-stamp mt-2 font-semibold">No recipients — nobody was reached.</p>;
  const parts = [
    c.delivered && `${c.delivered} delivered`, c.sent && `${c.sent} sent`, c.queued && `${c.queued} queued (not sent)`, c.failed && `${c.failed} failed`,
  ].filter(Boolean);
  return (
    <p className="text-xs mt-2">
      <span className={c.failed ? "text-stamp font-semibold" : c.queued ? "text-marigold-dark font-semibold" : "text-chalkboard font-semibold"}>
        {m.recipient_count} guardian{m.recipient_count === 1 ? "" : "s"}: {parts.join(", ")}
      </span>
      {m.without_phone > 0 && <span className="text-stamp"> · {m.without_phone} with no phone number</span>}
    </p>
  );
}

function Recipients({ id }: { id: string }) {
  const detail = useMessageDetail(id);
  if (detail.isLoading) return <p className="text-xs text-ink/50 mt-3">Loading recipients…</p>;
  return (
    <ul className="mt-3 border-t border-ink/10 pt-3 text-xs space-y-1">
      {detail.data?.recipients.map((r) => (
        <li key={r.id} className="flex justify-between gap-3">
          <span>{r.guardian_name}{!r.has_phone && <span className="text-stamp"> · no phone number</span>}</span>
          <span className="uppercase tracking-wide font-semibold text-ink/60">{r.delivery_status}</span>
        </li>
      ))}
    </ul>
  );
}
