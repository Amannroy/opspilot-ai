"use client";

import { FileText, FlaskConical, Lock, Send, Upload, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useSession } from "@/components/dashboard/session";
import { Button } from "@/components/ui/button";
import { Badge, Callout, Card, Field, Skeleton, inputClasses } from "@/components/ui/primitives";
import { useToast } from "@/components/ui/toast";
import { ApiError, api } from "@/lib/api";
import { cn } from "@/lib/format";
import type { Investigation, Scenario } from "@/lib/types";

// Same limits as the backend (backend/app/safety/validation.py). The backend re-checks everything.
const MIN_DESCRIPTION = 10;
const MAX_DESCRIPTION = 2000;
const MAX_LOG_BYTES = 256 * 1024;
const MAX_LOG_LINES = 2000;

type Mode = "scenario" | "custom";

async function checkLogFile(file: File): Promise<string | null> {
  if (!file.name.toLowerCase().endsWith(".txt")) return "Only .txt files are accepted.";
  if (file.size === 0) return "The file is empty.";
  if (file.size > MAX_LOG_BYTES) return `The file is ${(file.size / 1024).toFixed(0)} KB; the limit is 256 KB.`;
  let text: string;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
  } catch {
    return "The file is not valid UTF-8 text.";
  }
  if (text.includes("\0")) return "The file looks binary (it contains NUL bytes).";
  const lines = text.split(/\r?\n/).length;
  if (lines > MAX_LOG_LINES) return `The file has ${lines.toLocaleString()} lines; the limit is ${MAX_LOG_LINES.toLocaleString()}.`;
  return null;
}

function useCountdown() {
  const [until, setUntil] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (until === null) return;
    const timer = window.setInterval(() => {
      setNow(Date.now());
      if (Date.now() >= until) setUntil(null);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [until]);
  const remaining = until === null ? 0 : Math.max(0, Math.ceil((until - now) / 1000));
  return { remaining, start: (seconds: number) => { setNow(Date.now()); setUntil(Date.now() + seconds * 1000); } };
}

export function InvestigationForm() {
  const router = useRouter();
  const toast = useToast();
  const { isGuest } = useSession();
  const [scenarios, setScenarios] = useState<Scenario[] | null>(null);
  const [scenarioError, setScenarioError] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>("scenario");
  const [scenarioId, setScenarioId] = useState<string>("");
  const [description, setDescription] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [descriptionError, setDescriptionError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<ApiError | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const inFlight = useRef(false); // blocks double submits even before React re-renders
  const fileInput = useRef<HTMLInputElement>(null);
  const countdown = useCountdown();

  useEffect(() => {
    const controller = new AbortController();
    api<Scenario[]>("/demo/scenarios", { signal: controller.signal })
      .then((list) => {
        setScenarios(list);
        setScenarioId((current) => current || list[0]?.id || "");
      })
      .catch((e) => !controller.signal.aborted && setScenarioError(e instanceof ApiError ? e.message : "Could not load scenarios."));
    return () => controller.abort();
  }, []);

  const effectiveMode: Mode = isGuest ? "scenario" : mode;

  async function onFileChosen(chosen: File | null) {
    setFile(null);
    setFileError(null);
    if (!chosen) return;
    const problem = await checkLogFile(chosen);
    if (problem) {
      setFileError(problem);
      if (fileInput.current) fileInput.current.value = "";
      return;
    }
    setFile(chosen);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (inFlight.current || countdown.remaining > 0) return;
    setSubmitError(null);
    const form = new FormData();
    if (effectiveMode === "scenario") {
      if (!scenarioId) return;
      form.set("scenario_id", scenarioId);
    } else {
      const text = description.trim();
      if (text.length < MIN_DESCRIPTION || text.length > MAX_DESCRIPTION) {
        setDescriptionError(`Describe the incident in ${MIN_DESCRIPTION}–${MAX_DESCRIPTION.toLocaleString()} characters.`);
        return;
      }
      setDescriptionError(null);
      form.set("description", text);
      if (file) form.set("log_file", file);
    }

    inFlight.current = true;
    setSubmitting(true);
    try {
      const created = await api<Investigation>("/investigations", { form });
      toast({ tone: "success", title: "Investigation started", description: "The agents are working. This page will update on its own." });
      router.push(`/dashboard/investigations/${created.id}`);
    } catch (error) {
      const apiError = error instanceof ApiError ? error : new ApiError(0, "Something went wrong. Please try again.");
      setSubmitError(apiError);
      if (apiError.isRateLimited && apiError.retryAfter) countdown.start(apiError.retryAfter);
      inFlight.current = false;
      setSubmitting(false);
    }
  }

  const waiting = countdown.remaining > 0;

  return (
    <form onSubmit={submit} className="space-y-6" noValidate>
      {!isGuest && (
        <fieldset>
          <legend className="sr-only">What do you want to investigate?</legend>
          <div className="inline-flex rounded-lg border border-line bg-surface p-1">
            {([
              ["scenario", "Demo scenario", <FlaskConical key="i" className="size-4" aria-hidden />],
              ["custom", "Your incident", <Upload key="i" className="size-4" aria-hidden />],
            ] as const).map(([value, label, icon]) => (
              <label
                key={value}
                className={cn(
                  "flex cursor-pointer items-center gap-2 rounded-md px-3 py-1.5 text-sm transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent",
                  mode === value ? "bg-surface-3 text-fg" : "text-fg-muted hover:text-fg",
                )}
              >
                <input type="radio" name="mode" value={value} checked={mode === value} onChange={() => setMode(value)} className="sr-only" />
                {icon}
                {label}
              </label>
            ))}
          </div>
        </fieldset>
      )}

      {effectiveMode === "scenario" ? (
        <fieldset className="space-y-3">
          <legend className="mb-3 flex flex-wrap items-center gap-2 text-sm font-medium">
            Choose a ShopKart incident
            <Badge tone="sky"><FlaskConical className="size-3" aria-hidden /> Fictional, simulated data</Badge>
          </legend>
          {scenarioError && <Callout tone="danger" role="alert" title="Scenarios unavailable">{scenarioError}</Callout>}
          {!scenarios && !scenarioError && (
            <div className="grid gap-3 sm:grid-cols-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28 w-full" />)}</div>
          )}
          {scenarios && (
            <div className="grid gap-3 sm:grid-cols-2">
              {scenarios.map((s) => (
                <label
                  key={s.id}
                  className={cn(
                    "group cursor-pointer rounded-xl border p-4 transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-accent",
                    scenarioId === s.id ? "border-accent/60 bg-accent-soft" : "border-line bg-surface hover:border-line-strong",
                  )}
                >
                  <input type="radio" name="scenario" value={s.id} checked={scenarioId === s.id} onChange={() => setScenarioId(s.id)} className="sr-only" />
                  <div className="flex items-start justify-between gap-3">
                    <span className="text-sm font-medium">{s.title}</span>
                    <span
                      className={cn(
                        "mt-0.5 flex size-4 shrink-0 items-center justify-center rounded-full border",
                        scenarioId === s.id ? "border-accent bg-accent" : "border-line-strong",
                      )}
                      aria-hidden
                    >
                      {scenarioId === s.id && <span className="size-1.5 rounded-full bg-white" />}
                    </span>
                  </div>
                  <p className="mt-1 font-mono text-xs text-fg-subtle">{s.service}</p>
                  <p className="mt-2 line-clamp-3 text-sm leading-relaxed text-fg-muted">{s.description}</p>
                </label>
              ))}
            </div>
          )}
          {isGuest && (
            <p className="text-sm text-fg-subtle">
              Guest sessions can run the demo scenarios only.{" "}
              <Link href="/register" className="text-accent underline underline-offset-4 hover:text-fg">Create an account</Link> to investigate your own logs.
            </p>
          )}
        </fieldset>
      ) : (
        <Card className="space-y-5 p-5">
          <Callout tone="warning" title="Do not upload confidential data">
            Logs are sent to a third-party AI provider (Groq) after OpsPilot redacts common secret patterns such as API
            keys, passwords, tokens and connection strings. Redaction cannot catch everything, so remove sensitive
            information yourself first.
          </Callout>
          <Field
            id="description"
            label="Incident description"
            error={descriptionError}
            hint="What happened, when it started, and which service is affected."
            trailing={<span className="text-xs text-fg-subtle" aria-live="polite">{description.trim().length}/{MAX_DESCRIPTION}</span>}
          >
            <textarea
              id="description"
              rows={5}
              maxLength={MAX_DESCRIPTION}
              className={cn(inputClasses, "resize-y")}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              aria-invalid={!!descriptionError}
              aria-describedby={descriptionError ? "description-error" : "description-hint"}
              placeholder="e.g. Since 14:00 UTC checkout requests fail with 504 errors for about 30% of users…"
            />
          </Field>
          <Field id="log-file" label="Log file (optional)" error={fileError} hint=".txt only, up to 256 KB and 2,000 lines, UTF-8 text.">
            {file ? (
              <div className="flex items-center justify-between gap-3 rounded-lg border border-line-strong bg-surface-2 px-3 py-2.5">
                <div className="flex min-w-0 items-center gap-2 text-sm">
                  <FileText className="size-4 shrink-0 text-fg-subtle" aria-hidden />
                  <span className="truncate">{file.name}</span>
                  <span className="shrink-0 text-xs text-fg-subtle">{(file.size / 1024).toFixed(1)} KB</span>
                </div>
                <button
                  type="button"
                  className="rounded p-1 text-fg-subtle hover:text-fg"
                  aria-label={`Remove ${file.name}`}
                  onClick={() => {
                    setFile(null);
                    if (fileInput.current) fileInput.current.value = "";
                  }}
                >
                  <X className="size-4" />
                </button>
              </div>
            ) : (
              <input
                ref={fileInput}
                id="log-file"
                type="file"
                accept=".txt,text/plain"
                onChange={(e) => onFileChosen(e.target.files?.[0] ?? null)}
                aria-invalid={!!fileError}
                aria-describedby={fileError ? "log-file-error" : "log-file-hint"}
                className={cn(
                  inputClasses,
                  "cursor-pointer py-1.5 file:mr-3 file:cursor-pointer file:rounded-md file:border-0 file:bg-surface-3 file:px-3 file:py-1.5 file:text-sm file:text-fg",
                )}
              />
            )}
          </Field>
          <p className="flex items-start gap-2 text-xs text-fg-subtle">
            <Lock className="mt-0.5 size-3.5 shrink-0" aria-hidden />
            Your logs are treated as untrusted data. Only the cited log lines are stored with the report; the simulated
            diagnostic tools are never used for your incidents.
          </p>
        </Card>
      )}

      {submitError && (
        <Callout
          tone={submitError.isRateLimited ? "warning" : "danger"}
          role="alert"
          title={submitError.isRateLimited ? "Please wait a moment" : "Could not start the investigation"}
        >
          {submitError.message}
          {waiting && <> You can try again in {countdown.remaining}s.</>}
          {submitError.isRateLimited && (
            <span className="mt-1 block opacity-80">
              OpsPilot runs on a free AI plan with per-minute and daily limits, and one investigation runs at a time.
            </span>
          )}
        </Callout>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <Button
          type="submit"
          size="lg"
          loading={submitting}
          disabled={waiting || (effectiveMode === "scenario" && !scenarioId)}
          icon={<Send className="size-4" aria-hidden />}
        >
          {waiting ? `Try again in ${countdown.remaining}s` : "Start investigation"}
        </Button>
        <p className="text-sm text-fg-subtle">Usually 1–3 minutes on the free AI plan.</p>
      </div>
    </form>
  );
}
