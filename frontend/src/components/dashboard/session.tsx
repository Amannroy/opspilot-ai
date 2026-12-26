"use client";

import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, SESSION_EXPIRED_EVENT, api, retryWhileWaking } from "@/lib/api";
import type { MeResponse } from "@/lib/types";

interface SessionValue {
  me: MeResponse;
  isGuest: boolean;
  signOut: () => Promise<void>;
}

const SessionContext = createContext<SessionValue | null>(null);

export function useSession(): SessionValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used inside <SessionProvider>");
  return value;
}

type State = { kind: "loading" } | { kind: "waking"; seconds: number } | { kind: "ready"; me: MeResponse } | { kind: "error"; message: string };

/**
 * Client-side guard for the dashboard. The real authorisation happens on the backend for every
 * request (cookie + ownership checks); this only decides what to render and where to redirect.
 */
export function SessionProvider({ children, fallback }: { children: ReactNode; fallback: ReactNode }) {
  const router = useRouter();
  const [state, setState] = useState<State>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);
  const signingOut = useRef(false); // a deliberate sign-out is not an "expired session"

  useEffect(() => {
    const controller = new AbortController();
    retryWhileWaking(
      () => api<MeResponse>("/auth/me", { signal: controller.signal, quiet401: true }),
      (elapsed) => !controller.signal.aborted && setState({ kind: "waking", seconds: Math.round(elapsed / 1000) }),
    )
      .then((me) => setState({ kind: "ready", me }))
      .catch((error) => {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) {
          router.replace(`/login?next=${encodeURIComponent(window.location.pathname)}`);
        } else {
          setState({ kind: "error", message: error instanceof ApiError ? error.message : "Could not load your session." });
        }
      });
    return () => controller.abort();
    // Only on mount and explicit retries; pathname changes do not need a new session probe.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attempt]);

  useEffect(() => {
    // Any API call that gets a 401 later (expired or revoked session) lands here.
    const onExpired = () => {
      if (!signingOut.current) router.replace(`/login?expired=1&next=${encodeURIComponent(window.location.pathname)}`);
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
  }, [router]);

  const signOut = useCallback(async () => {
    signingOut.current = true;
    try {
      await api("/auth/logout", { method: "POST" });
    } finally {
      router.replace("/");
    }
  }, [router]);

  if (state.kind === "loading") return <>{fallback}</>;
  if (state.kind === "waking")
    return (
      <div role="status" className="flex min-h-dvh flex-col items-center justify-center gap-3 px-5 text-center">
        <span className="size-5 animate-spin rounded-full border-2 border-line-strong border-t-accent" aria-hidden />
        <p className="text-sm font-medium">Starting the OpsPilot server…</p>
        <p className="max-w-md text-sm text-fg-muted">
          The free backend sleeps after 15 minutes without visitors and needs 1–3 minutes to wake. This page continues
          automatically.
        </p>
      </div>
    );
  if (state.kind === "error")
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center gap-4 px-5 text-center">
        <p role="alert" className="text-sm text-fg-muted">{state.message}</p>
        <button
          type="button"
          className="rounded-lg border border-line-strong px-4 py-2 text-sm hover:bg-surface-2"
          onClick={() => {
            setState({ kind: "loading" });
            setAttempt((n) => n + 1);
          }}
        >
          Retry
        </button>
      </div>
    );

  return (
    <SessionContext.Provider value={{ me: state.me, isGuest: state.me.kind === "guest", signOut }}>
      {children}
    </SessionContext.Provider>
  );
}
