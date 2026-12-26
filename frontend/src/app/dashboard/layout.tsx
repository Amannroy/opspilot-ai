import type { Metadata } from "next";
import { Suspense, type ReactNode } from "react";
import { SessionProvider } from "@/components/dashboard/session";
import { DashboardFrame } from "@/components/dashboard/sidebar";
import { Skeleton } from "@/components/ui/primitives";

export const metadata: Metadata = { title: "Dashboard" };

function DashboardSkeleton() {
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[248px_1fr]" aria-busy="true" aria-label="Loading your workspace">
      <div className="hidden border-r border-line bg-surface p-4 lg:block">
        <Skeleton className="h-7 w-32" />
        <div className="mt-8 space-y-2">
          {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-8 w-full" />)}
        </div>
      </div>
      <div className="mx-auto w-full max-w-5xl space-y-4 px-4 py-8 sm:px-8">
        <Skeleton className="h-7 w-56" />
        <Skeleton className="h-4 w-80" />
        <Skeleton className="mt-6 h-64 w-full" />
      </div>
    </div>
  );
}

export default function DashboardLayout({ children }: { children: ReactNode }) {
  return (
    // The dashboard depends on the session and the URL, which exist only at request time:
    // the static shell shows the skeleton and the real content streams in.
    <Suspense fallback={<DashboardSkeleton />}>
      <SessionProvider fallback={<DashboardSkeleton />}>
        <DashboardFrame>{children}</DashboardFrame>
      </SessionProvider>
    </Suspense>
  );
}
