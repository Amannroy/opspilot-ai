"use client";

import { History, LogOut, Menu, Plus, Radio, Ticket, UserPlus, UserRound, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { Logo } from "@/components/brand/logo";
import { useSession } from "@/components/dashboard/session";
import { Button, LinkButton } from "@/components/ui/button";
import { cn } from "@/lib/format";

const nav = [
  { href: "/dashboard", label: "New investigation", icon: Plus, exact: true },
  { href: "/dashboard/investigations", label: "History", icon: History },
  { href: "/dashboard/tickets", label: "Tickets", icon: Ticket },
  { href: "/dashboard/live-check", label: "Live service check", icon: Radio },
];

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <ul className="space-y-0.5">
      {nav.map(({ href, label, icon: Icon, exact }) => {
        const active = exact ? pathname === href : pathname.startsWith(href);
        return (
          <li key={href}>
            <Link
              href={href}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm transition-colors",
                active ? "bg-surface-3 text-fg" : "text-fg-muted hover:bg-surface-2 hover:text-fg",
              )}
            >
              <Icon className="size-4" aria-hidden />
              {label}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

function Identity() {
  const { me, isGuest, signOut } = useSession();
  const [signingOut, setSigningOut] = useState(false);
  return (
    <div className="space-y-3">
      <div className="rounded-lg border border-line bg-surface-2 p-3">
        <div className="flex items-center gap-2.5">
          <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-surface-3 text-fg-muted" aria-hidden>
            <UserRound className="size-4" />
          </span>
          <div className="min-w-0">
            <p className="truncate text-sm font-medium">{isGuest ? "Guest session" : me.user?.email}</p>
            <p className="truncate text-xs text-fg-subtle">{isGuest ? "Demo scenarios only" : "Registered account"}</p>
          </div>
        </div>
        {isGuest && (
          <LinkButton href="/register" variant="secondary" size="sm" className="mt-3 w-full" icon={<UserPlus className="size-3.5" aria-hidden />}>
            Create account
          </LinkButton>
        )}
      </div>
      <Button
        variant="ghost"
        size="sm"
        className="w-full justify-start"
        loading={signingOut}
        icon={<LogOut className="size-4" aria-hidden />}
        onClick={async () => {
          setSigningOut(true);
          await signOut();
        }}
      >
        Sign out
      </Button>
    </div>
  );
}

export function DashboardFrame({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[248px_1fr]">
      {/* Desktop sidebar */}
      <aside className="sticky top-0 hidden h-dvh flex-col border-r border-line bg-surface px-3 py-4 lg:flex">
        <div className="px-2 pb-6">
          <Logo href="/dashboard" />
        </div>
        <nav aria-label="Dashboard" className="flex-1">
          <NavLinks />
        </nav>
        <Identity />
      </aside>

      {/* Mobile top bar + drawer */}
      <div className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-line bg-canvas/90 px-4 backdrop-blur lg:hidden">
        <Logo href="/dashboard" />
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="rounded-lg p-2 text-fg-muted hover:bg-surface-2 hover:text-fg"
          aria-label="Open navigation"
          aria-expanded={open}
          aria-controls="mobile-nav"
        >
          <Menu className="size-5" />
        </button>
      </div>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <button type="button" className="absolute inset-0 bg-black/60" aria-label="Close navigation" onClick={() => setOpen(false)} />
          <div id="mobile-nav" className="absolute inset-y-0 left-0 flex w-72 animate-fade-in flex-col border-r border-line bg-surface px-3 py-4">
            <div className="flex items-center justify-between px-2 pb-6">
              <Logo href="/dashboard" />
              <button type="button" onClick={() => setOpen(false)} className="rounded-lg p-1.5 text-fg-muted hover:text-fg" aria-label="Close navigation" autoFocus>
                <X className="size-5" />
              </button>
            </div>
            <nav aria-label="Dashboard" className="flex-1">
              <NavLinks onNavigate={() => setOpen(false)} />
            </nav>
            <Identity />
          </div>
        </div>
      )}

      <main className="min-w-0 px-4 py-6 sm:px-8 sm:py-8">
        <div className="mx-auto max-w-5xl">{children}</div>
      </main>
    </div>
  );
}
