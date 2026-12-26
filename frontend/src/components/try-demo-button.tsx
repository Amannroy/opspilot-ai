"use client";

import { Play } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { ApiError, api } from "@/lib/api";

/** One click: start an anonymous guest session (no registration) and open the dashboard. */
export function TryDemoButton({ size = "md", label = "Try the demo" }: { size?: "sm" | "md" | "lg"; label?: string }) {
  const router = useRouter();
  const toast = useToast();
  const [loading, setLoading] = useState(false);

  async function start() {
    setLoading(true);
    try {
      await api("/auth/guest", { method: "POST" });
      router.push("/dashboard");
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        router.push("/dashboard"); // already signed in with an account
        return;
      }
      const message = error instanceof ApiError ? error.message : "Please try again.";
      toast({ tone: "error", title: "Could not start the demo", description: message });
      setLoading(false);
    }
  }

  return (
    <Button size={size} onClick={start} loading={loading} icon={<Play className="size-4" aria-hidden />}>
      {label}
    </Button>
  );
}
