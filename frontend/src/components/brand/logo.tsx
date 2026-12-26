import Link from "next/link";
import { cn } from "@/lib/format";

export function LogoMark({ className }: { className?: string }) {
  // A compass-like mark: a pilot's heading inside a rounded square.
  return (
    <svg viewBox="0 0 32 32" className={cn("size-7", className)} aria-hidden>
      <rect x="1" y="1" width="30" height="30" rx="8" fill="#16161c" stroke="#34343c" />
      <circle cx="16" cy="16" r="8.5" fill="none" stroke="#7c86ff" strokeWidth="1.6" opacity="0.55" />
      <path d="M16 8.5 L19 16 L16 23.5 L13 16 Z" fill="#7c86ff" />
      <circle cx="16" cy="16" r="1.6" fill="#ededf0" />
    </svg>
  );
}

export function Logo({ href = "/", className }: { href?: string; className?: string }) {
  return (
    <Link href={href} className={cn("inline-flex items-center gap-2.5 font-semibold tracking-tight", className)} aria-label="OpsPilot AI home">
      <LogoMark />
      <span className="text-[0.95rem]">
        OpsPilot <span className="text-fg-muted">AI</span>
      </span>
    </Link>
  );
}
