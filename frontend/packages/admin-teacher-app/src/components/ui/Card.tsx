import type { ReactNode } from "react";

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <div className={`bg-white/70 backdrop-blur-sm border border-ink/10 rounded-sm shadow-sm p-6 ${className}`}>
      {children}
    </div>
  );
}
