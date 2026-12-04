import { useState, type FormEvent } from "react";
import { AppShell } from "../components/layout/AppShell";
import { ModuleGate } from "../components/ModuleGate";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { SelectField, TextField } from "../components/ui/Field";
import { Tabs } from "../components/ui/Confidential";
import { useAuthStore } from "../lib/authStore";
import { decodeJwtClaims } from "../lib/jwt";
import { INVENTORY_DELETE_ROLES, canSee } from "../lib/roles";
import { useDeleteItem, useItems, useMovements, useRecordMovement, useSaveItem, type InventoryItem } from "../lib/queries/modules";
import { errorMessage } from "../lib/queries/util";

const todayIso = () => new Date().toLocaleDateString("en-CA");

export function InventoryPage() {
  return (
    <AppShell>
      <ModuleGate module="inventory" label="Inventory"><InventoryBody /></ModuleGate>
    </AppShell>
  );
}

function MovementForm({ item, onDone }: { item: InventoryItem; onDone: () => void }) {
  const record = useRecordMovement();
  const [kind, setKind] = useState<"in" | "out">("in");
  const [qty, setQty] = useState("1");
  const [date, setDate] = useState(todayIso());
  function submit(e: FormEvent) {
    e.preventDefault();
    record.mutate({ item: item.id, transaction_type: kind, quantity: Number(qty), date }, { onSuccess: onDone });
  }
  return (
    <form onSubmit={submit} className="mt-4 pt-4 border-t border-ink/10 space-y-3">
      <div className="grid grid-cols-3 gap-3">
        <SelectField label="Movement" id={`mv-kind-${item.id}`} value={kind} onChange={(v) => setKind(v as "in" | "out")} options={[{ value: "in", label: "Stock in" }, { value: "out", label: "Stock out" }]} />
        <TextField label={`Quantity${item.unit ? ` (${item.unit})` : ""}`} id={`mv-qty-${item.id}`} type="number" min={1} max={kind === "out" ? Math.max(item.quantity, 1) : undefined} value={qty} onChange={(e) => setQty(e.target.value)} required />
        <TextField label="Date" id={`mv-date-${item.id}`} type="date" max={todayIso()} value={date} onChange={(e) => setDate(e.target.value)} required />
      </div>
      {record.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(record.error)}</p>}
      <div className="flex gap-2">
        <Button type="submit" disabled={record.isPending || Number(qty) < 1}>Record</Button>
        <Button type="button" variant="secondary" onClick={onDone}>Cancel</Button>
      </div>
    </form>
  );
}

function StockTab() {
  const role = useAuthStore((s) => (s.tokens ? decodeJwtClaims(s.tokens.access)?.role : undefined));
  const [search, setSearch] = useState("");
  const items = useItems(search.trim());
  const save = useSaveItem();
  const del = useDeleteItem();
  const [name, setName] = useState("");
  const [unit, setUnit] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  function submit(e: FormEvent) {
    e.preventDefault();
    save.mutate({ name: name.trim(), unit: unit.trim() }, { onSuccess: () => { setName(""); setUnit(""); } });
  }
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,22rem)_1fr]">
      <Card>
        <h2 className="font-display text-xl font-medium text-ink mb-1">New item</h2>
        <p className="text-sm text-ink/60 mb-4">An item starts at zero. Record a “stock in” to add what you have.</p>
        <form onSubmit={submit} className="space-y-4">
          <TextField label="Item" id="item-name" value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} />
          <TextField label="Counted in" id="item-unit" placeholder="boxes, reams, units…" value={unit} onChange={(e) => setUnit(e.target.value)} maxLength={50} />
          {save.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(save.error)}</p>}
          <Button type="submit" disabled={save.isPending || !name.trim()}>Add item</Button>
        </form>
      </Card>
      <div>
        <div className="flex items-end justify-between gap-3 mb-4">
          <h2 className="font-display text-xl font-medium text-ink">Stock on hand</h2>
          <input aria-label="Search items" placeholder="Search…" value={search} onChange={(e) => setSearch(e.target.value)} className="border border-ink/20 bg-white rounded-sm px-3 py-1.5 text-sm w-44" />
        </div>
        {items.isLoading && <p className="text-sm text-ink/50">Loading…</p>}
        {items.data?.length === 0 && <p className="text-sm text-ink/40">{search ? "No match." : "No items yet."}</p>}
        <ul className="space-y-3">
          {items.data?.map((i) => (
            <li key={i.id}>
              <Card className="py-4">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <h3 className="font-semibold text-ink">{i.name}</h3>
                    <p className={`text-sm font-semibold ${i.quantity === 0 ? "text-stamp" : "text-ink/70"}`}>{i.quantity} {i.unit}{i.quantity === 0 && " — none left"}</p>
                  </div>
                  <div className="flex gap-3 text-sm">
                    <button className="underline underline-offset-2 text-chalkboard" aria-expanded={open === i.id} onClick={() => setOpen(open === i.id ? null : i.id)}>Stock in / out</button>
                    {canSee(role, INVENTORY_DELETE_ROLES) && (
                      <button className="text-xs text-stamp underline underline-offset-2" disabled={del.isPending}
                        onClick={() => { if (window.confirm(`Delete “${i.name}”?`)) del.mutate(i.id); }}>Delete</button>
                    )}
                  </div>
                </div>
                {open === i.id && <MovementForm item={i} onDone={() => setOpen(null)} />}
              </Card>
            </li>
          ))}
        </ul>
        {del.isError && <p role="alert" className="text-sm text-stamp mt-2">{errorMessage(del.error)}</p>}
      </div>
    </div>
  );
}

function HistoryTab() {
  const items = useItems("");
  const [item, setItem] = useState("");
  const moves = useMovements(item);
  return (
    <div>
      <div className="w-64 mb-4">
        <SelectField label="Item" id="hist-item" value={item} onChange={setItem}
          options={[{ value: "", label: "All items" }, ...(items.data ?? []).map((i) => ({ value: i.id, label: i.name }))]} />
      </div>
      <p className="text-xs text-ink/60 mb-3">Movements cannot be edited. To correct a mistake, record an opposite movement.</p>
      {moves.data?.length === 0 && <p className="text-sm text-ink/40">No movements yet.</p>}
      <ul className="space-y-2">
        {moves.data?.map((m) => (
          <li key={m.id} className="flex items-center justify-between rounded-sm border border-ink/10 bg-white/70 px-4 py-2 text-sm">
            <span>{m.item_name}</span>
            <span className={`font-semibold ${m.transaction_type === "in" ? "text-chalkboard" : "text-stamp"}`}>{m.transaction_type === "in" ? "+" : "−"}{m.quantity} {m.unit}</span>
            <span className="text-ink/50">{m.date}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function InventoryBody() {
  const [tab, setTab] = useState<"stock" | "history">("stock");
  return (
    <>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Inventory</h1>
      <p className="text-ink/60 text-sm mb-6">Supplies, and what has come in and gone out.</p>
      <Tabs tabs={[{ key: "stock", label: "Stock" }, { key: "history", label: "Movements" }]} value={tab} onChange={setTab} label="Inventory sections" />
      {tab === "stock" ? <StockTab /> : <HistoryTab />}
    </>
  );
}
