# Demo video script (about 4 minutes)

A screen recording of the live app, with your voice over it. The **Show** column says what to
have on screen; the **Say** column is what to say. Speak slowly. Each scene can be recorded
separately and joined afterwards.

## Before recording (avoid wasting the free AI quota)

1. **Run only one real investigation.** It uses about 6 Groq calls and 15K tokens. Don't run local
   evaluations or tests with a real key on the same day: local development and production share
   the same Groq account, and its free daily limit is about 100 requests.
2. **Wake the backend about 3 minutes before recording:** open https://opspilot-ai-pi.vercel.app
   once and wait until the landing page loads. After 15 idle minutes the free server sleeps.
3. Use a **private/incognito window**, so you start as a new guest. Use a 1920×1080 window at
   100–110% zoom, and close other tabs and notifications.
4. Have these ready in other tabs: the GitHub repository, and `docs/architecture.md` on GitHub,
   which renders the Mermaid diagrams.
5. **If the investigation ends with a "fallback" report or a quota message:** that's honest
   behaviour, not a bug. Either mention it in one sentence or record the report scenes later, when
   the quota has reset. Never edit the report to look better.

## Script

| # | Time | Show | Say |
|---|---|---|---|
| 1 | 0:00–0:25 | Landing page, top section | "When an API fails in production, the on-call engineer has to dig through logs, find the right runbook and check databases, often under pressure. I built OpsPilot AI, an agentic AI assistant that investigates incidents, cites its evidence and leaves every decision to a human." |
| 2 | 0:25–0:45 | Scroll slowly: "Incident response is slow…", "Four agents, one deterministic workflow", then the sample report (point at its "Sample · simulated ShopKart data" label) | "Four agents work together: one reads the logs, one searches runbooks with RAG, one calls diagnostic tools through MCP, and one writes the final report. The sample here is clearly labelled; everything after this is live." |
| 3 | 0:45–1:00 | Click **Try the demo, no sign-up** → dashboard | "Visitors can try it without registering. Guests are limited to four predefined scenarios from ShopKart, a fictional e-commerce company, so all of this data is synthetic and labelled as simulated." |
| 4 | 1:00–1:15 | Choose **Checkout payments failing with 503 errors**, click start | "Let's investigate a payment failure. The API accepts the request immediately and runs the workflow in the background, because a full investigation takes about a minute on free AI limits." |
| 5 | 1:15–1:45 | Progress panel while it runs (show the real status; don't cut it unless it's long) | "This status comes from the backend; it isn't a fake progress bar. Behind the scenes, a LangGraph workflow with a rule-based supervisor runs the Log, Knowledge, Diagnostic and Resolution agents in order. The input was already validated, secrets were redacted, and each log line got an ID so it can be cited." (If it takes longer, cut the waiting.) |
| 6 | 1:45–2:15 | Report top: summary, simulated-data notice, suggested priority, hypotheses with confidence | "Here's the report. Notice the root cause is presented as a hypothesis with a confidence level, not as a fact. OpsPilot never upgrades a guess into a fact, and it lists missing information and conflicts between agents openly." |
| 7 | 2:15–2:45 | Scroll to the evidence: point at a log line `L…`, a runbook excerpt `RB-001#…`, and the tool result `T1` | "Every claim cites its evidence: log lines, runbook excerpts found by vector search, and a tool result. For that tool result, the model itself decided to call the database status tool. OpsPilot validated the call against an allowlist and ran it in a separate MCP server. After the model answers, OpsPilot checks every citation against what it actually supplied." |
| 8 | 2:45–3:00 | Recommendations: point at "requires human approval" | "Risky actions like restarting or rolling back are marked as needing human approval, and OpsPilot never executes anything itself." |
| 9 | 3:00–3:25 | Decision panel: show the pre-filled AI priority, approve, confirm → ticket shown; open **Tickets** | "Now the human decides. The AI's priority is pre-filled, but I choose. Approving creates exactly one demo ticket; the database guarantees that, even if the button is clicked twice at the same moment. Approving creates a ticket; it doesn't run any fix." |
| 10 | 3:25–3:50 | GitHub: README architecture diagram, then `docs/architecture.md` | "The stack is a Next.js frontend on Vercel and a FastAPI backend on Render, with PostgreSQL on Neon. LangGraph does the orchestration; Groq hosts the model, with structured output and tool calling. RAG uses FastEmbed and Qdrant, and the tools run over the Model Context Protocol. Everything runs on free plans." |
| 11 | 3:50–4:15 | GitHub Actions page (green checks), then `docs/evaluation` | "Every change goes through a pull request with four required checks: backend tests, frontend and browser tests, security scans, and a Docker build. Real AI evaluation results are published, including the failures, and a live production audit found and fixed three bugs." |
| 12 | 4:15–4:30 | Back to the landing page | "OpsPilot AI shows how to build an agent that's useful and also honest about its evidence and limits. The code and documentation are on GitHub. Thanks for watching." |

## What not to claim in the video

- Don't say the AI "fixes" incidents, or that it's always right. Say it "investigates" and
  "suggests".
- Don't say it uses real company data or a real monitoring stack. It's synthetic ShopKart data.
- Don't say prompt injection is prevented. Say it's reduced, and that the AI has no power to act.
- Don't quote an accuracy percentage. The evaluations are small samples.
