"use client";

import { Play } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, retryWhileWaking, wakeBackend } from "@/lib/api";

let wakeSent = false; // once per page load, however many buttons are on the page

/** One click: start an anonymous guest session (no registration) and open the dashboard. */
export function TryDemoButton({ size = "md", label = "Try the demo" }: { size?: "sm" | "md" | "lg"; label?: string }) {
  const router = useRouter();
  const toast = useToast();
  const [loading, setLoading] = useState(false);
  const [waking, setWaking] = useState(false);

  // Pages with this button (landing, login, register) nudge a sleeping free backend awake early,
  // so it is usually up by the time the visitor clicks.
  useEffect(() => {
    if (!wakeSent) {
      wakeSent = true;
      wakeBackend();
    }
  }, []);

  async function start() {
    setLoading(true);
    try {
      // A sleeping free backend answers 502/504 until it is up: keep trying, and say why.
      await retryWhileWaking(() => api("/auth/guest", { method: "POST" }), () => setWaking(true));
      router.push("/dashboard");
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        router.push("/dashboard"); // already signed in with an account
        return;
      }
      const message = error instanceof ApiError ? error.message : "Please try again.";
      toast({ tone: "error", title: "Could not start the demo", description: message });
      setLoading(false);
      setWaking(false);
    }
  }

  return (
    <>
      <Button size={size} onClick={start} loading={loading} icon={<Play className="size-4" aria-hidden />}>
        {waking ? "Waking the server…" : label}
      </Button>
      {waking && (
        <span role="status" className="sr-only">
          The free backend is waking up. This can take 1 to 3 minutes; the demo opens automatically.
        </span>
      )}
    </>
  );
}
