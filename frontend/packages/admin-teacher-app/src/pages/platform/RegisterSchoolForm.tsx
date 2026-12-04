import { useState, type FormEvent } from "react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { TextField } from "../../components/ui/Field";
import { useRegisterSchool } from "../../lib/queries/platform";
import { errorMessage } from "../../lib/queries/util";

const blank = { name: "", short_code: "", subscription_tier: "standard", email: "", phone: "", admin_username: "", admin_password: "", admin_email: "" };

export function RegisterSchoolForm({ onDone }: { onDone: () => void }) {
  const register = useRegisterSchool();
  const [form, setForm] = useState(blank);
  const [created, setCreated] = useState<{ name: string; code: string; hasAdmin: boolean } | null>(null);
  const set = (key: keyof typeof blank) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [key]: e.target.value }));

  function submit(e: FormEvent) {
    e.preventDefault();
    const body = Object.fromEntries(Object.entries(form).filter(([, v]) => v.trim() !== "")) as typeof blank;
    register.mutate(body, {
      onSuccess: () => {
        setCreated({ name: form.name, code: form.short_code, hasAdmin: !!form.admin_username });
        setForm(blank);
      },
    });
  }

  return (
    <Card className="mb-10">
      <h2 className="font-display text-xl font-medium text-ink mb-1">Register a school</h2>
      <p className="text-sm text-ink/60 mb-5 max-w-xl">
        Creates the school and, if you give a username and password, its first School Administrator, so the school can sign in straight away.
      </p>

      {created && (
        <div role="status" className="mb-5 border border-chalkboard/30 bg-chalkboard/5 rounded-sm px-4 py-3 text-sm text-ink">
          <strong>{created.name}</strong> is registered. Staff sign in with the school code <span className="font-data">{created.code}</span>
          {created.hasAdmin ? " and the administrator details you just set." : ". It has no administrator yet — open the school to add staff."}
        </div>
      )}

      <form onSubmit={submit} className="grid gap-5 md:grid-cols-2">
        <TextField id="new-name" label="School name" required value={form.name} onChange={set("name")} />
        <div>
          <TextField
            id="new-code"
            label="School code"
            required
            pattern="[a-z0-9\-]+"
            maxLength={32}
            value={form.short_code}
            onChange={(e) => setForm((f) => ({ ...f, short_code: e.target.value.toLowerCase().trim() }))}
          />
          <p className="text-xs text-ink/50 mt-1">Letters, numbers and dashes. This is what staff type to sign in, and it cannot be changed later.</p>
        </div>
        <TextField id="new-tier" label="Subscription" value={form.subscription_tier} onChange={set("subscription_tier")} />
        <TextField id="new-email" label="School email" type="email" value={form.email} onChange={set("email")} />
        <TextField id="new-phone" label="School phone" value={form.phone} onChange={set("phone")} />
        <div className="hidden md:block" />

        <fieldset className="md:col-span-2 border-t border-ink/10 pt-5 grid gap-5 md:grid-cols-3">
          <legend className="font-semibold text-sm text-ink pr-3">First School Administrator</legend>
          <TextField id="new-admin-user" label="Username" autoComplete="off" value={form.admin_username} onChange={set("admin_username")} />
          <TextField id="new-admin-pass" label="Password" type="password" autoComplete="new-password" value={form.admin_password} onChange={set("admin_password")} />
          <TextField id="new-admin-email" label="Email" type="email" value={form.admin_email} onChange={set("admin_email")} />
        </fieldset>

        {register.isError && <p role="alert" className="md:col-span-2 text-stamp text-sm">{errorMessage(register.error)}</p>}

        <div className="md:col-span-2 flex gap-3">
          <Button type="submit" disabled={register.isPending}>{register.isPending ? "Registering…" : "Register school"}</Button>
          <Button type="button" variant="secondary" onClick={onDone}>Done</Button>
        </div>
      </form>
    </Card>
  );
}
