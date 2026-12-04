import { Navigate, Outlet } from "react-router-dom";
import { useAuthStore } from "../lib/authStore";
import { decodeJwtClaims } from "../lib/jwt";
import { canSee } from "../lib/roles";

/** Sends people away from a screen their role has no business in (the server refuses them as well). */
export function RequireRoles({ roles }: { roles: string[] }) {
  const tokens = useAuthStore((s) => s.tokens);
  const role = tokens ? decodeJwtClaims(tokens.access)?.role : undefined;
  if (role === "platform_super_admin" || canSee(role, roles)) return <Outlet />;
  return <Navigate to="/" replace />;
}
