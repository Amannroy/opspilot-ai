"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError, api } from "@/lib/api";
import type { Investigation } from "@/lib/types";

export const POLL_INTERVAL_MS = 3000;
const MAX_BACKOFF_MS = 30000;
const MAX_CONSECUTIVE_FAILURES = 20;

export interface PollState {
  investigation: Investigation | null;
  /** The last polling error (cleared on the next success). */
  error: ApiError | null;
  notFound: boolean;
  /** Epoch ms of the next scheduled poll after an error, for an honest "retrying in" message. */
  retryAt: number | null;
  gaveUp: boolean;
}

/**
 * Loads one investigation and polls GET /investigations/{id} while its REAL backend status is
 * "running". Polling stops on completed/failed, on 404 (not found or not yours) and on 401 (the
 * session handler redirects to login). Errors back off exponentially, and a server Retry-After
 * hint always wins. Unmounting (leaving the page) aborts the request and clears the timer.
 */
export function useInvestigation(id: string) {
  const [state, setState] = useState<PollState>({ investigation: null, error: null, notFound: false, retryAt: null, gaveUp: false });
  const [generation, setGeneration] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;
    let failures = 0;

    const schedule = (ms: number) => {
      timer = window.setTimeout(tick, ms);
    };

    async function tick() {
      try {
        const investigation = await api<Investigation>(`/investigations/${id}`, { signal: controller.signal });
        if (controller.signal.aborted) return;
        failures = 0;
        setState({ investigation, error: null, notFound: false, retryAt: null, gaveUp: false });
        if (investigation.status === "running") schedule(POLL_INTERVAL_MS);
      } catch (error) {
        if (controller.signal.aborted) return;
        const apiError = error instanceof ApiError ? error : new ApiError(0, "Unexpected error while checking the status.");
        if (apiError.status === 404 || apiError.status === 422) {
          setState((s) => ({ ...s, notFound: true, error: null, retryAt: null }));
          return;
        }
        if (apiError.status === 401) return; // SessionProvider redirects to the login page
        failures += 1;
        if (failures > MAX_CONSECUTIVE_FAILURES) {
          setState((s) => ({ ...s, error: apiError, retryAt: null, gaveUp: true }));
          return;
        }
        const delay = apiError.retryAfter ? apiError.retryAfter * 1000 : Math.min(MAX_BACKOFF_MS, POLL_INTERVAL_MS * 2 ** failures);
        setState((s) => ({ ...s, error: apiError, retryAt: Date.now() + delay }));
        schedule(delay);
      }
    }

    tick();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [id, generation]);

  /** Replace the local copy after an approve/reject response (no extra request needed). */
  const update = useCallback((investigation: Investigation) => setState((s) => ({ ...s, investigation })), []);
  const retry = useCallback(() => {
    setState((s) => ({ ...s, error: null, gaveUp: false, retryAt: null }));
    setGeneration((n) => n + 1);
  }, []);

  return { ...state, update, retry };
}
