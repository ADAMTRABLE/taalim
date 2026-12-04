import { useState, type FormEvent } from "react";
import { AppShell } from "../components/layout/AppShell";
import { ModuleGate } from "../components/ModuleGate";
import { Card } from "../components/ui/Card";
import { Button } from "../components/ui/Button";
import { TextField } from "../components/ui/Field";
import { PupilPicker } from "../components/PupilPicker";
import { useAssignPupil, useDeleteRoute, useRouteAssignments, useRoutes, useSaveRoute, useUnassignPupil } from "../lib/queries/modules";
import { errorMessage } from "../lib/queries/util";

function RoutePanel({ routeId }: { routeId: string }) {
  const assignments = useRouteAssignments(routeId);
  const assign = useAssignPupil();
  const unassign = useUnassignPupil();
  const [pupil, setPupil] = useState("");
  return (
    <div className="mt-4 pt-4 border-t border-ink/10">
      {assignments.data?.length === 0 && <p className="text-sm text-ink/40 mb-3">No pupils on this route yet.</p>}
      <ul className="mb-4 space-y-1">
        {assignments.data?.map((a) => (
          <li key={a.id} className="flex items-center justify-between text-sm">
            <span>{a.pupil_name} <span className="text-ink/50">{a.pupil_admission_number}</span></span>
            <button className="text-xs text-stamp underline underline-offset-2" disabled={unassign.isPending} onClick={() => unassign.mutate(a.id)}>Remove</button>
          </li>
        ))}
      </ul>
      <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); assign.mutate({ pupil, route: routeId }, { onSuccess: () => setPupil("") }); }}>
        <div className="flex-1"><PupilPicker id={`route-pupil-${routeId}`} value={pupil} onChange={setPupil} /></div>
        <Button type="submit" disabled={!pupil || assign.isPending}>Add to route</Button>
      </form>
      {assign.isError && <p role="alert" className="text-sm text-stamp mt-2">{errorMessage(assign.error)}</p>}
    </div>
  );
}

export function TransportPage() {
  return (
    <AppShell>
      <ModuleGate module="transport" label="Transport">
        <TransportBody />
      </ModuleGate>
    </AppShell>
  );
}

function TransportBody() {
  const routes = useRoutes();
  const save = useSaveRoute();
  const del = useDeleteRoute();
  const [name, setName] = useState("");
  const [vehicle, setVehicle] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  function submit(e: FormEvent) {
    e.preventDefault();
    save.mutate({ name: name.trim(), vehicle_info: vehicle.trim() }, { onSuccess: () => { setName(""); setVehicle(""); } });
  }
  return (
    <>
      <h1 className="font-display text-3xl font-medium text-ink mb-1">Transport</h1>
      <p className="text-ink/60 text-sm mb-6">Bus routes and the pupils who ride them.</p>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,22rem)_1fr]">
        <Card>
          <h2 className="font-display text-xl font-medium text-ink mb-4">New route</h2>
          <form onSubmit={submit} className="space-y-4">
            <TextField label="Route name" id="route-name" value={name} onChange={(e) => setName(e.target.value)} required maxLength={150} />
            <TextField label="Vehicle (optional)" id="route-vehicle" placeholder="e.g. UBD 123X, 30-seater" value={vehicle} onChange={(e) => setVehicle(e.target.value)} maxLength={200} />
            {save.isError && <p role="alert" className="text-sm text-stamp">{errorMessage(save.error)}</p>}
            <Button type="submit" disabled={save.isPending || !name.trim()}>Add route</Button>
          </form>
        </Card>
        <div>
          <h2 className="font-display text-xl font-medium text-ink mb-4">Routes</h2>
          {routes.isLoading && <p className="text-sm text-ink/50">Loading…</p>}
          {routes.data?.length === 0 && <p className="text-sm text-ink/40">No routes yet.</p>}
          <ul className="space-y-3">
            {routes.data?.map((r) => (
              <li key={r.id}>
                <Card className="py-4">
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <h3 className="font-semibold text-ink">{r.name}</h3>
                      <p className="text-xs text-ink/60">{r.vehicle_info || "No vehicle noted"} · {r.pupil_count} pupil{r.pupil_count === 1 ? "" : "s"}</p>
                    </div>
                    <div className="flex gap-3 text-sm">
                      <button aria-expanded={open === r.id} className="underline underline-offset-2 text-chalkboard" onClick={() => setOpen(open === r.id ? null : r.id)}>{open === r.id ? "Hide pupils" : "Pupils"}</button>
                      <button className="text-xs text-stamp underline underline-offset-2" disabled={del.isPending}
                        onClick={() => { if (window.confirm(`Delete the route “${r.name}”? ${r.pupil_count ? `${r.pupil_count} pupil assignment${r.pupil_count === 1 ? "" : "s"} will be removed too.` : ""}`)) del.mutate(r.id); }}>Delete</button>
                    </div>
                  </div>
                  {open === r.id && <RoutePanel routeId={r.id} />}
                </Card>
              </li>
            ))}
          </ul>
          {del.isError && <p role="alert" className="text-sm text-stamp mt-2">{errorMessage(del.error)}</p>}
        </div>
      </div>
    </>
  );
}
