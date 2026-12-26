import { Compass } from "lucide-react";
import { Logo } from "@/components/brand/logo";
import { LinkButton } from "@/components/ui/button";

export default function NotFound() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center px-5 text-center">
      <Logo className="mb-12" />
      <div className="flex size-12 items-center justify-center rounded-full border border-line bg-surface text-fg-muted" aria-hidden>
        <Compass className="size-5" />
      </div>
      <p className="mt-5 font-mono text-sm text-fg-subtle">404</p>
      <h1 className="mt-1 text-2xl font-semibold tracking-tight">Page not found</h1>
      <p className="mt-2 max-w-sm text-sm text-fg-muted">
        The page you are looking for does not exist, or you do not have access to it.
      </p>
      <div className="mt-6 flex gap-3">
        <LinkButton href="/" variant="secondary">Home</LinkButton>
        <LinkButton href="/dashboard">Dashboard</LinkButton>
      </div>
    </main>
  );
}
