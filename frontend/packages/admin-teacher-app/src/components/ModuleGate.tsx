import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { useAuthStore } from "../lib/authStore";
import { decodeJwtClaims } from "../lib/jwt";
import { MODULE_SWITCH_ROLES, canSee } from "../lib/roles";
import { useFeatures, type ModuleKey } from "../lib/queries/modules";
import { Card } from "./ui/Card";

/** Wraps an optional module's screen: says plainly when the school has not switched it on. */
export function ModuleGate({ module, label, children }: { module: ModuleKey; label: string; children: ReactNode }) {
  const features = useFeatures();
  const tokens = useAuthStore((s) => s.tokens);
  const role = tokens ? decodeJwtClaims(tokens.access)?.role : undefined;

  if (features.isLoading) return <p className="text-sm text-ink/50" role="status">Loading…</p>;
  if (features.isError) return <p role="alert" className="text-sm text-stamp">Could not check whether {label} is switched on. Please refresh.</p>;
  if (features.data?.[module]) return <>{children}</>;
  return (
    <Card>
      <h1 className="font-display text-2xl font-medium text-ink mb-2">{label} is switched off</h1>
      <p className="text-sm text-ink/70">
        This school has not turned on {label.toLowerCase()}. Most schools do not need it.{" "}
        {canSee(role, MODULE_SWITCH_ROLES)
          ? <>You can turn it on from <Link className="underline underline-offset-2 text-chalkboard" to="/modules">Modules</Link>.</>
          : "Ask your School Administrator to turn it on."}
      </p>
    </Card>
  );
}
