import type { ButtonHTMLAttributes } from "react";

type Variant = "primary" | "secondary" | "danger";

const variantClasses: Record<Variant, string> = {
  primary:
    "bg-chalkboard hover:bg-chalkboard-light text-manila focus-visible:outline-marigold",
  secondary:
    "bg-transparent border border-ink/20 hover:border-ink/40 text-ink focus-visible:outline-marigold",
  danger:
    "bg-transparent border border-stamp/40 hover:border-stamp text-stamp focus-visible:outline-stamp",
};

export function Button({
  variant = "primary",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      {...props}
      className={`px-4 py-2 rounded-sm text-sm font-semibold transition-colors disabled:opacity-50 disabled:cursor-not-allowed focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 ${variantClasses[variant]} ${className}`}
    />
  );
}
