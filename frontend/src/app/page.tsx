import {
  BookOpenText,
  Bot,
  CheckCheck,
  Database,
  FileWarning,
  GitBranch,
  Layers,
  Lock,
  Network,
  ScanSearch,
  ShieldCheck,
  Stethoscope,
  Timer,
  UserCheck,
  Workflow,
} from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { Logo } from "@/components/brand/logo";
import { SampleReport } from "@/components/landing/sample-report";
import { TryDemoButton } from "@/components/try-demo-button";
import { LinkButton } from "@/components/ui/button";

const problems = [
  {
    icon: <Timer className="size-5" />,
    title: "Slow, manual triage",
    text: "Engineers jump between logs, runbooks and dashboards while customers wait.",
  },
  {
    icon: <FileWarning className="size-5" />,
    title: "Confident guesses",
    text: "Plain chatbots produce fluent root causes with no evidence behind them.",
  },
  {
    icon: <Lock className="size-5" />,
    title: "Risky automation",
    text: "Letting AI act on production systems without review is not acceptable.",
  },
];

const capabilities = [
  { icon: <ScanSearch className="size-5" />, title: "Log analysis", text: "Selects the relevant lines within a token budget and separates observations from hypotheses." },
  { icon: <BookOpenText className="size-5" />, title: "Runbook retrieval (RAG)", text: "Semantic search over troubleshooting runbooks with FastEmbed and an embedded Qdrant index." },
  { icon: <Stethoscope className="size-5" />, title: "Diagnostics via MCP", text: "The model chooses read-only diagnostic tools through genuine tool calling, under a strict allowlist." },
  { icon: <CheckCheck className="size-5" />, title: "Validated citations", text: "Every claim must cite a log line, runbook excerpt or tool result that really exists." },
  { icon: <ShieldCheck className="size-5" />, title: "Untrusted-input handling", text: "Secret redaction, prompt-injection tripwires and schema-validated output on every step." },
  { icon: <UserCheck className="size-5" />, title: "Human approval", text: "A person reviews the report and chooses the priority. Approving creates a ticket, nothing more." },
];

const agents = [
  { step: "1", icon: <ScanSearch className="size-4" />, name: "Log Analysis Agent", text: "Reads the incident logs as untrusted data and reports cited observations, hypotheses and gaps." },
  { step: "2", icon: <BookOpenText className="size-4" />, name: "Knowledge Agent", text: "Retrieves matching runbook sections and turns them into cited checks." },
  { step: "3", icon: <Stethoscope className="size-4" />, name: "Diagnostic Agent", text: "Calls read-only MCP tools chosen by the LLM. Runs only for demo scenarios, never on your real incidents." },
  { step: "4", icon: <Bot className="size-4" />, name: "Resolution Agent", text: "Combines the findings into one report; our code then re-validates every citation and confidence level." },
];

const stack = [
  { icon: <Layers className="size-4" />, name: "Next.js + TypeScript", role: "Frontend, same-origin API proxy" },
  { icon: <Network className="size-4" />, name: "FastAPI", role: "Backend API, sessions, CSRF" },
  { icon: <Workflow className="size-4" />, name: "LangGraph", role: "Agent workflow orchestration" },
  { icon: <Bot className="size-4" />, name: "Groq (gpt-oss-120b)", role: "LLM, structured output, tool calling" },
  { icon: <BookOpenText className="size-4" />, name: "FastEmbed + Qdrant", role: "Embeddings and vector search" },
  { icon: <Stethoscope className="size-4" />, name: "Model Context Protocol", role: "Diagnostic tool server" },
  { icon: <Database className="size-4" />, name: "PostgreSQL", role: "Users, investigations, tickets" },
  { icon: <GitBranch className="size-4" />, name: "Playwright + pytest", role: "Browser and backend tests" },
];

function Section({ id, eyebrow, title, description, children }: {
  id: string;
  eyebrow: string;
  title: string;
  description?: string;
  children: ReactNode;
}) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="scroll-mt-20 border-t border-line py-20 sm:py-24">
      <div className="mx-auto max-w-6xl px-5 sm:px-8">
        <p className="text-sm font-medium text-accent">{eyebrow}</p>
        <h2 id={`${id}-title`} className="mt-2 max-w-2xl text-2xl font-semibold tracking-tight sm:text-3xl">{title}</h2>
        {description && <p className="mt-3 max-w-2xl text-fg-muted">{description}</p>}
        <div className="mt-10">{children}</div>
      </div>
    </section>
  );
}

export default function LandingPage() {
  return (
    <>
      <header className="sticky top-0 z-40 border-b border-line bg-canvas/80 backdrop-blur">
        <nav aria-label="Main" className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-3 px-4 sm:px-8">
          <Logo />
          <div className="hidden items-center gap-6 text-sm text-fg-muted md:flex">
            <a href="#how-it-works" className="hover:text-fg">How it works</a>
            <a href="#capabilities" className="hover:text-fg">Capabilities</a>
            <a href="#sample" className="hover:text-fg">Sample report</a>
            <a href="#stack" className="hover:text-fg">Technology</a>
          </div>
          <div className="flex items-center gap-2">
            <LinkButton href="/login" variant="ghost" size="sm" className="max-sm:hidden">Log in</LinkButton>
            <LinkButton href="/register" variant="secondary" size="sm" className="max-sm:hidden">Register</LinkButton>
            <TryDemoButton size="sm" label="Try demo" />
          </div>
        </nav>
      </header>

      <main>
        <section className="relative overflow-hidden">
          <div
            className="pointer-events-none absolute inset-0 [background-image:linear-gradient(to_right,rgb(255_255_255/0.035)_1px,transparent_1px),linear-gradient(to_bottom,rgb(255_255_255/0.035)_1px,transparent_1px)] [background-size:44px_44px] [mask-image:radial-gradient(ellipse_at_top,black_30%,transparent_75%)]"
            aria-hidden
          />
          <div className="relative mx-auto grid max-w-6xl items-center gap-14 px-5 pt-16 pb-20 sm:px-8 lg:grid-cols-[1.05fr_1fr] lg:pt-24">
            <div className="animate-fade-in">
              <p className="inline-flex items-center gap-2 rounded-full border border-line-strong bg-surface px-3 py-1 text-xs text-fg-muted">
                <span className="size-1.5 rounded-full bg-emerald-400" aria-hidden />
                Agentic AI incident investigation
              </p>
              <h1 className="mt-6 text-4xl font-semibold tracking-tight text-balance sm:text-5xl">
                Investigate incidents with evidence, not guesses.
              </h1>
              <p className="mt-5 max-w-xl text-lg leading-relaxed text-fg-muted">
                OpsPilot AI analyses logs, runbooks and diagnostics with four cooperating AI agents, drafts an incident
                report where every claim cites its evidence, and waits for a human to approve the ticket.
              </p>
              <div className="mt-8 flex flex-wrap items-center gap-3">
                <TryDemoButton size="lg" label="Try the demo, no sign-up" />
                <LinkButton href="/register" variant="secondary" size="lg">Create an account</LinkButton>
              </div>
              <p className="mt-4 text-sm text-fg-subtle">
                The demo uses ShopKart, a fictional e-commerce company with simulated incidents.{" "}
                <span className="sm:hidden">
                  Have an account? <Link href="/login" className="text-accent underline underline-offset-4 hover:text-fg">Log in</Link>
                </span>
              </p>
            </div>
            <div className="animate-slide-up lg:pl-4">
              <SampleReport />
            </div>
          </div>
        </section>

        <Section id="problem" eyebrow="The problem" title="Incident response is slow, and AI shortcuts are risky.">
          <div className="grid gap-4 md:grid-cols-3">
            {problems.map((p) => (
              <div key={p.title} className="rounded-xl border border-line bg-surface p-5">
                <span className="text-amber-300" aria-hidden>{p.icon}</span>
                <h3 className="mt-3 font-medium">{p.title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-fg-muted">{p.text}</p>
              </div>
            ))}
          </div>
        </Section>

        <Section
          id="how-it-works"
          eyebrow="How it works"
          title="Four agents, one deterministic workflow."
          description="A rule-based supervisor runs each agent at most once in a LangGraph workflow, and skips agents whose inputs or data sources are not available. No open-ended agent loops."
        >
          <ol className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
            {agents.map((a) => (
              <li key={a.name} className="relative rounded-xl border border-line bg-surface p-5">
                <div className="flex items-center gap-2">
                  <span className="flex size-6 items-center justify-center rounded-md border border-accent/30 bg-accent-soft font-mono text-xs text-indigo-200">
                    {a.step}
                  </span>
                  <span className="text-fg-subtle" aria-hidden>{a.icon}</span>
                </div>
                <h3 className="mt-3 font-medium">{a.name}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-fg-muted">{a.text}</p>
              </li>
            ))}
          </ol>
          <div className="mt-4 flex flex-col gap-3 rounded-xl border border-line bg-surface p-5 text-sm text-fg-muted sm:flex-row sm:items-center">
            <UserCheck className="size-5 shrink-0 text-emerald-300" aria-hidden />
            <p>
              <span className="font-medium text-fg">Then a human decides.</span> You review the evidence, choose the
              priority and approve or reject. Approval creates an incident ticket record; OpsPilot never executes
              remediation.
            </p>
          </div>
        </Section>

        <Section id="capabilities" eyebrow="Capabilities" title="Built for trustworthy answers.">
          <div className="grid gap-px overflow-hidden rounded-xl border border-line bg-line sm:grid-cols-2 lg:grid-cols-3">
            {capabilities.map((c) => (
              <div key={c.title} className="bg-surface p-6">
                <span className="text-accent" aria-hidden>{c.icon}</span>
                <h3 className="mt-3 font-medium">{c.title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-fg-muted">{c.text}</p>
              </div>
            ))}
          </div>
        </Section>

        <Section
          id="sample"
          eyebrow="Sample report"
          title="Facts, hypotheses and next steps, kept apart."
          description="Confirmed facts must cite a log line or tool result. Possible causes carry a confidence level. Risky actions are marked as needing approval. Simulated data is always labelled."
        >
          <div className="max-w-2xl">
            <SampleReport />
          </div>
        </Section>

        <Section id="stack" eyebrow="Technology" title="A production-style stack on free tiers.">
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {stack.map((s) => (
              <li key={s.name} className="flex items-start gap-3 rounded-xl border border-line bg-surface p-4">
                <span className="mt-0.5 text-fg-subtle" aria-hidden>{s.icon}</span>
                <div>
                  <p className="text-sm font-medium">{s.name}</p>
                  <p className="text-xs text-fg-muted">{s.role}</p>
                </div>
              </li>
            ))}
          </ul>
        </Section>

        <section className="border-t border-line py-20">
          <div className="mx-auto flex max-w-6xl flex-col items-start justify-between gap-6 px-5 sm:px-8 md:flex-row md:items-center">
            <div>
              <h2 className="text-2xl font-semibold tracking-tight">See an investigation run end to end.</h2>
              <p className="mt-2 text-fg-muted">Pick a ShopKart incident and watch the real agents work. No account needed.</p>
            </div>
            <div className="flex flex-wrap gap-3">
              <TryDemoButton size="lg" />
              <LinkButton href="/login" variant="secondary" size="lg">Log in</LinkButton>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-line">
        <div className="mx-auto flex max-w-6xl flex-col gap-6 px-5 py-10 text-sm text-fg-muted sm:px-8 md:flex-row md:items-start md:justify-between">
          <div className="max-w-sm space-y-2">
            <Logo />
            <p className="text-fg-subtle">
              A portfolio project demonstrating agentic AI engineering. ShopKart and its incidents are fictional.
            </p>
          </div>
          <nav aria-label="Footer" className="grid grid-cols-2 gap-x-10 gap-y-2">
            <a href="#how-it-works" className="hover:text-fg">How it works</a>
            <Link href="/login" className="hover:text-fg">Log in</Link>
            <a href="#capabilities" className="hover:text-fg">Capabilities</a>
            <Link href="/register" className="hover:text-fg">Register</Link>
            <a href="#stack" className="hover:text-fg">Technology</a>
            <Link href="/dashboard" className="hover:text-fg">Dashboard</Link>
          </nav>
        </div>
        <div className="border-t border-line">
          <p className="mx-auto max-w-6xl px-5 py-4 text-xs text-fg-subtle sm:px-8">
            AI output can be wrong. Reports are advisory; every action stays with a human.
          </p>
        </div>
      </footer>
    </>
  );
}
