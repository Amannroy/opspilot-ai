import { CheckCircle2 } from "lucide-react";
import { Suspense, type ReactNode } from "react";
import { Logo } from "@/components/brand/logo";
import { TryDemoButton } from "@/components/try-demo-button";
import { Skeleton } from "@/components/ui/primitives";

const points = [
  "Upload your own TXT logs (secrets are redacted first)",
  "Keep a private history of investigations and tickets",
  "Approve or reject every report yourself",
];

export function AuthShell({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[1fr_1.1fr]">
      <main className="flex flex-col px-5 py-8 sm:px-10">
        <Logo />
        <div className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center py-10">
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          <p className="mt-1.5 text-sm text-fg-muted">{subtitle}</p>
          <div className="mt-8">
            {/* useSearchParams needs a Suspense boundary with Cache Components. */}
            <Suspense fallback={<Skeleton className="h-64 w-full" />}>{children}</Suspense>
          </div>
          <div className="mt-8 flex items-center gap-3 text-xs text-fg-subtle">
            <span className="h-px flex-1 bg-line" />
            or explore without an account
            <span className="h-px flex-1 bg-line" />
          </div>
          <div className="mt-4 flex justify-center">
            <TryDemoButton label="Try the demo" />
          </div>
        </div>
      </main>
      <aside className="hidden border-l border-line bg-surface lg:flex lg:flex-col lg:justify-center lg:px-16">
        <p className="text-sm font-medium text-accent">With an account</p>
        <h2 className="mt-2 max-w-md text-2xl font-semibold tracking-tight">Investigate your own incidents.</h2>
        <ul className="mt-6 space-y-3">
          {points.map((p) => (
            <li key={p} className="flex items-start gap-3 text-sm text-fg-muted">
              <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-300" aria-hidden />
              {p}
            </li>
          ))}
        </ul>
        <p className="mt-10 max-w-md text-xs leading-relaxed text-fg-subtle">
          Guests can run the four fictional ShopKart scenarios only. Uploaded logs are sent to a third-party LLM
          provider after redaction, so never upload confidential data.
        </p>
      </aside>
    </div>
  );
}
