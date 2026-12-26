"use client";

import { Activity, Radio, ServerCrash } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Badge, Callout, Card, CardHeader } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api";
import type { LiveCheckResult } from "@/lib/types";

const statusTone = { healthy: "green", degraded: "amber", unreachable: "red" } as const;

export function LiveCheck() {
  const [result, setResult] = useState<LiveCheckResult | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(false);

  async function run() {
    setLoading(true);
    setError(null);
    try {
      setResult(await api<LiveCheckResult>("/demo/live-check"));
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, "The live check failed."));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-5">
      <Callout tone="info" title="Separate from the AI investigation">
        This runs the one <strong>live</strong> diagnostic tool on the real MCP server: it sends real HTTP requests to a
        tiny test API inside OpsPilot that fails on purpose. No AI model is involved. The ShopKart investigation tools,
        by contrast, return <strong>simulated</strong> data.
      </Callout>

      <Card>
        <CardHeader
          icon={<Radio className="size-4 text-violet-300" />}
          title="Controlled test service"
          description="Checks /controlled-service/health and /controlled-service/orders."
          action={
            <Button size="sm" onClick={run} loading={loading} icon={<Activity className="size-4" aria-hidden />}>
              {result ? "Run again" : "Run live check"}
            </Button>
          }
        />
        <div className="p-5" aria-live="polite">
          {error && (
            <Callout tone={error.isRateLimited ? "warning" : "danger"} role="alert" title="Live check unavailable">
              {error.message}
              {error.retryAfter ? ` Try again in about ${error.retryAfter}s.` : ""}
            </Callout>
          )}
          {!result && !error && (
            <p className="text-sm text-fg-muted">Run the check to see the real status of the test service.</p>
          )}
          {result && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="violet"><Radio className="size-3" aria-hidden /> Live data</Badge>
                <Badge tone={statusTone[result.status]} className="capitalize">{result.status}</Badge>
                <span className="font-mono text-xs text-fg-subtle">{result.service} · {result.elapsed_ms} ms via MCP</span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[420px] text-left text-sm">
                  <caption className="sr-only">Live check results</caption>
                  <thead className="border-b border-line text-xs text-fg-subtle">
                    <tr>
                      <th scope="col" className="py-2 pr-3 font-medium">Check</th>
                      <th scope="col" className="py-2 pr-3 font-medium">Endpoint</th>
                      <th scope="col" className="py-2 pr-3 font-medium">HTTP status</th>
                      <th scope="col" className="py-2 font-medium">Latency</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {Object.entries(result.checks).map(([name, check]) => (
                      <tr key={name}>
                        <td className="py-2.5 pr-3 capitalize">{name}</td>
                        <td className="py-2.5 pr-3 font-mono text-xs text-fg-muted">{check.path}</td>
                        <td className="py-2.5 pr-3">
                          {check.http_status === null ? (
                            <Badge tone="red"><ServerCrash className="size-3" aria-hidden /> No response</Badge>
                          ) : (
                            <Badge tone={check.http_status === 200 ? "green" : "red"}>{check.http_status}</Badge>
                          )}
                        </td>
                        <td className="py-2.5 font-mono text-xs text-fg-muted">{check.latency_ms} ms</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="text-xs text-fg-subtle">{result.note}</p>
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}
