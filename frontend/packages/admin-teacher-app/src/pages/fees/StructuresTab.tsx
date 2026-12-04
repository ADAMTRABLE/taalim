import { useState, type FormEvent } from "react";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { SelectField, TextField } from "../../components/ui/Field";
import { StatusBadge } from "../../components/ui/Badge";
import { useAcademicYears, useClassLevels, useTerms } from "../../lib/queries/academics";
import {
  useAddFeeItem, useCreateFeeStructure, useFeeStructures, useGenerateInvoices, usePublishFeeStructure, useRemoveFeeItem,
} from "../../lib/queries/fees";
import { errorMessage } from "../../lib/queries/util";
import { formatUGX, parseUGX } from "../../lib/money";

export function StructuresTab() {
  const structures = useFeeStructures();
  const terms = useTerms();
  const levels = useClassLevels();
  const [showForm, setShowForm] = useState(false);
  const [openId, setOpenId] = useState<string | null>(null);
  const termName = new Map((terms.data ?? []).map((t) => [t.id, t.name]));
  const levelName = new Map((levels.data ?? []).map((l) => [l.id, l.name]));

  return (
    <>
      <div className="flex items-center justify-between mb-4">
        <p className="text-sm text-ink/60">Build a structure per term (and class), add its fee items, publish it, then generate invoices.</p>
        <Button variant="secondary" onClick={() => setShowForm((s) => !s)}>{showForm ? "Cancel" : "New fee structure"}</Button>
      </div>
      {showForm && <NewStructureForm onDone={(id) => { setShowForm(false); setOpenId(id); }} />}

      {structures.error && <p role="alert" className="text-sm text-stamp mb-4">{errorMessage(structures.error)}</p>}
      <div className="space-y-3">
        {structures.data?.map((fs) => {
          const total = fs.items.reduce((sum, i) => sum + i.amount_minor_units, 0);
          const isOpen = openId === fs.id;
          return (
            <Card key={fs.id} className="p-0 overflow-hidden">
              <button
                onClick={() => setOpenId(isOpen ? null : fs.id)} aria-expanded={isOpen}
                className="w-full flex flex-wrap items-center justify-between gap-3 px-6 py-4 text-left hover:bg-ink/[0.02]"
              >
                <div>
                  <span className="font-display text-lg text-ink">{fs.name}</span>
                  <span className="ml-3 text-sm text-ink/50">
                    {termName.get(fs.term) ?? "Term"} · {fs.class_level ? levelName.get(fs.class_level) : "All classes"}
                    {fs.category ? ` · ${fs.category}` : ""}
                  </span>
                </div>
                <div className="flex items-center gap-4">
                  <span className="font-data text-sm text-ink">{formatUGX(total)}</span>
                  <StatusBadge status={fs.status} />
                </div>
              </button>
              {isOpen && <StructureDetail id={fs.id} status={fs.status} items={fs.items} />}
            </Card>
          );
        })}
        {structures.data?.length === 0 && <p className="text-sm text-ink/40">No fee structures yet.</p>}
      </div>
    </>
  );
}

function NewStructureForm({ onDone }: { onDone: (id: string) => void }) {
  const create = useCreateFeeStructure();
  const years = useAcademicYears();
  const terms = useTerms();
  const levels = useClassLevels();
  const [name, setName] = useState("");
  const [year, setYear] = useState("");
  const [term, setTerm] = useState("");
  const [level, setLevel] = useState("");
  const [category, setCategory] = useState("");

  function submit(e: FormEvent) {
    e.preventDefault();
    create.mutate(
      { name, academic_year: year, term, class_level: level || null, category: category || undefined },
      { onSuccess: (fs) => onDone((fs as { id: string }).id) },
    );
  }
  return (
    <Card className="mb-6">
      <form onSubmit={submit} className="grid grid-cols-2 md:grid-cols-3 gap-4">
        <TextField label="Name" id="fs-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="P5 Day — Term 1" required />
        <SelectField label="Academic year" id="fs-year" value={year} onChange={setYear} placeholder="Choose…" required
          options={(years.data ?? []).map((y) => ({ value: y.id, label: y.name }))} />
        <SelectField label="Term" id="fs-term" value={term} onChange={setTerm} placeholder="Choose…" required
          options={(terms.data ?? []).map((t) => ({ value: t.id, label: t.name }))} />
        <SelectField label="Class (optional)" id="fs-level" value={level} onChange={setLevel} placeholder="All classes"
          options={(levels.data ?? []).map((l) => ({ value: l.id, label: l.name }))} />
        <TextField label="Category (optional)" id="fs-category" value={category} onChange={(e) => setCategory(e.target.value)} placeholder="day / boarding" />
        <div className="col-span-2 md:col-span-3 flex items-center gap-3">
          <Button type="submit" disabled={create.isPending}>{create.isPending ? "Creating…" : "Create structure"}</Button>
          {create.error && <span role="alert" className="text-sm text-stamp">{errorMessage(create.error)}</span>}
        </div>
      </form>
    </Card>
  );
}

function StructureDetail({ id, status, items }: {
  id: string; status: string; items: { id: string; name: string; amount_minor_units: number; is_mandatory?: boolean }[];
}) {
  const add = useAddFeeItem(id);
  const remove = useRemoveFeeItem(id);
  const publish = usePublishFeeStructure(id);
  const generate = useGenerateInvoices(id);
  const [name, setName] = useState("");
  const [amount, setAmount] = useState("");
  const [mandatory, setMandatory] = useState(true);
  const [amountError, setAmountError] = useState("");
  const isDraft = status === "draft";

  function submit(e: FormEvent) {
    e.preventDefault();
    const parsed = parseUGX(amount);
    if (parsed === null) return setAmountError("Enter a whole number of shillings, e.g. 150,000.");
    setAmountError("");
    add.mutate({ name, amount_minor_units: parsed, is_mandatory: mandatory }, { onSuccess: () => { setName(""); setAmount(""); } });
  }

  return (
    <div className="border-t border-ink/10 px-6 py-5 bg-white/40">
      <table className="w-full text-sm mb-4">
        <thead>
          <tr className="text-left text-xs uppercase tracking-wide text-ink/50">
            <th className="py-2 font-semibold">Item</th><th className="py-2 font-semibold">Amount</th>
            <th className="py-2 font-semibold">Required</th><th />
          </tr>
        </thead>
        <tbody className="divide-y divide-ink/5">
          {items.map((i) => (
            <tr key={i.id}>
              <td className="py-2">{i.name}</td>
              <td className="py-2 font-data">{formatUGX(i.amount_minor_units)}</td>
              <td className="py-2 text-ink/60">{i.is_mandatory === false ? "Optional" : "Yes"}</td>
              <td className="py-2 text-right">
                {isDraft && <button onClick={() => remove.mutate(i.id)} aria-label={`Remove ${i.name}`} className="text-xs text-stamp underline">Remove</button>}
              </td>
            </tr>
          ))}
          {items.length === 0 && <tr><td colSpan={4} className="py-3 text-ink/40">No items yet.</td></tr>}
        </tbody>
      </table>

      {isDraft ? (
        <form onSubmit={submit} className="flex flex-wrap items-end gap-3 mb-4">
          <div className="w-48"><TextField label="Item" id={`item-name-${id}`} value={name} onChange={(e) => setName(e.target.value)} placeholder="Tuition" required /></div>
          <div className="w-44"><TextField label="Amount (UGX)" id={`item-amount-${id}`} inputMode="numeric" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="150,000" required /></div>
          <label className="flex items-center gap-2 text-sm pb-2"><input type="checkbox" checked={mandatory} onChange={(e) => setMandatory(e.target.checked)} /> Required</label>
          <Button type="submit" variant="secondary" disabled={add.isPending}>Add item</Button>
          {(amountError || add.error) && <span role="alert" className="text-sm text-stamp pb-2">{amountError || errorMessage(add.error)}</span>}
        </form>
      ) : (
        <p className="text-xs text-ink/50 mb-4">Published — items are locked because invoices may be based on them.</p>
      )}

      <div className="flex flex-wrap items-center gap-3">
        {isDraft && <Button onClick={() => publish.mutate()} disabled={publish.isPending || items.length === 0}>Publish structure</Button>}
        {!isDraft && (
          <Button onClick={() => generate.mutate()} disabled={generate.isPending}>
            {generate.isPending ? "Generating…" : "Generate invoices"}
          </Button>
        )}
        {publish.error && <span role="alert" className="text-sm text-stamp">{errorMessage(publish.error)}</span>}
        {generate.error && <span role="alert" className="text-sm text-stamp">{errorMessage(generate.error)}</span>}
        {generate.data && <span role="status" className="text-sm text-chalkboard-light">Generated {generate.data.length} invoice{generate.data.length === 1 ? "" : "s"}.</span>}
      </div>
    </div>
  );
}
