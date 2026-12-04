import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { login as loginRequest, type LoginError } from "@sms/shared";
import { useAuthStore } from "../lib/authStore";
import { decodeJwtClaims } from "../lib/jwt";
import { pendingQueuedCount } from "../lib/offline/pending";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export function LoginPage() {
  const navigate = useNavigate();
  const setTokens = useAuthStore((s) => s.setTokens);

  const [school, setSchool] = useState("");
  const [platform, setPlatform] = useState(false);
  const [usernameOrPhone, setUsernameOrPhone] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const waiting = pendingQueuedCount(window.localStorage);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (!platform && !school.trim()) {
      setError("Enter your school code.");
      return;
    }
    setIsSubmitting(true);
    try {
      const tokens = await loginRequest(API_BASE_URL, {
        username_or_phone: usernameOrPhone,
        password,
        school: platform ? undefined : school.trim(),
      });
      const role = decodeJwtClaims(tokens.access)?.role;
      if (role === "parent" || role === "pupil") {
        setError("This sign-in is for school staff. Parents and guardians please use the parent app.");
        return;
      }
      setTokens(tokens);
      navigate("/", { replace: true });
    } catch (err) {
      const loginError = err as LoginError;
      setError(
        loginError.status === 401
          ? "That username, password, or school code doesn't match our records."
          : loginError.detail,
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen flex flex-col md:flex-row">
      {/* Left panel — chalkboard */}
      <div className="md:w-2/5 bg-chalkboard text-manila flex flex-col justify-between px-10 py-12">
        <div>
          <div className="font-data text-xs tracking-[0.2em] uppercase text-marigold-light mb-8">
            School Management System
          </div>
          <h1 className="font-display text-4xl md:text-5xl leading-[1.1] font-medium">
            Every register,
            <br />
            every term,
            <br />
            in one place.
          </h1>
        </div>
        <p className="font-body text-sm text-manila/70 max-w-xs">
          Built for the day-to-day of running a school — admissions, attendance,
          results, and fees, kept exactly as organized as the registers they replace.
        </p>
      </div>

      {/* Right panel — the login card, on ruled paper */}
      <div className="flex-1 flex items-center justify-center px-6 py-16 bg-manila bg-ruled-lines">
        <div className="w-full max-w-sm">
          <div className="bg-white/70 backdrop-blur-sm border border-ink/10 rounded-sm shadow-sm p-8">
            <h2 className="font-display text-2xl font-medium text-ink mb-1">Sign in</h2>
            <p className="text-sm text-ink/60 mb-6">Enter your school code and staff details.</p>

            {waiting > 0 && (
              <p role="status" className="mb-4 rounded border border-marigold/40 bg-marigold/10 px-3 py-2 text-sm text-ink">
                {waiting} attendance {waiting === 1 ? "mark is" : "marks are"} saved safely on this device. Sign in once you have a
                connection and {waiting === 1 ? "it" : "they"} will be sent.
              </p>
            )}
            <form onSubmit={handleSubmit} className="space-y-4" noValidate>
              <Field
                label="School code"
                id="school"
                value={school}
                onChange={setSchool}
                placeholder="e.g. kjs"
                autoComplete="organization"
              />
              <Field
                label="Username or phone"
                id="usernameOrPhone"
                value={usernameOrPhone}
                onChange={setUsernameOrPhone}
                autoComplete="username"
              />
              <Field
                label="Password"
                id="password"
                type="password"
                value={password}
                onChange={setPassword}
                autoComplete="current-password"
              />

              {error && (
                <p role="alert" className="text-sm text-stamp border-l-2 border-stamp pl-3 py-1">
                  {error}
                </p>
              )}

              <button
                type="submit"
                disabled={isSubmitting}
                className="w-full bg-chalkboard hover:bg-chalkboard-light focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-marigold disabled:opacity-60 text-manila font-body font-semibold py-2.5 rounded-sm transition-colors"
              >
                {isSubmitting ? "Signing in…" : "Sign in"}
              </button>
            </form>
          </div>

          <p className="text-xs text-ink/50 mt-6 text-center">
            <label className="inline-flex items-center gap-2">
              <input type="checkbox" checked={platform} onChange={(e) => setPlatform(e.target.checked)} />
              I am the platform administrator (no school code)
            </label>
          </p>
        </div>
      </div>
    </div>
  );
}

function Field({
  label,
  id,
  value,
  onChange,
  type = "text",
  placeholder,
  autoComplete,
}: {
  label: string;
  id: string;
  value: string;
  onChange: (value: string) => void;
  type?: string;
  placeholder?: string;
  autoComplete?: string;
}) {
  return (
    <div>
      <label htmlFor={id} className="block text-xs font-semibold uppercase tracking-wide text-ink/60 mb-1.5">
        {label}
      </label>
      <input
        id={id}
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        autoComplete={autoComplete}
        required={label !== "School code"}
        className="w-full border border-ink/20 bg-white rounded-sm px-3 py-2 text-sm text-ink placeholder:text-ink/30 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-marigold"
      />
    </div>
  );
}
