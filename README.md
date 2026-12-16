# Incident Memory Agent

An on-call assistant that remembers past incidents with Hindsight, **including fixes that failed**, and gets better with every post-mortem.

## Problem

On-call engineers repeat the same debugging steps because incident knowledge lives in old chat threads and post-mortem docs. A generic LLM has no idea which fixes already failed for your services. This app stores post-mortems in Hindsight and recalls the most relevant ones before diagnosing a new alert. Fixes that worked are ranked first and fixes that failed are called out, so the assistant learns live from each post-mortem you save.

## Files

- `memory.py` - Hindsight client, `format_postmortem()`, `remember()`, `recall()`, `reflect()`
- `agent.py` - Groq client and `advise(alert, use_memory=True)`
- `app.py` - Streamlit UI with side-by-side memory-off/memory-on diagnoses, post-mortem form, and a "What we've learned" panel
- `seed.py` - loads `data/incidents.json` into the `incidents` memory bank
- `data/incidents.json` - 20 realistic synthetic incidents, including repeat failed fixes with different root causes
- `requirements.txt` - Python dependencies

## Setup

1. Create and activate a virtual environment:

   ```bash
   python -m venv .venv
   # Windows
   .venv\Scripts\activate
   # macOS / Linux
   source .venv/bin/activate
   ```

2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

3. Create a `.env` file in the project root and fill in your keys:

   ```env
   HINDSIGHT_URL=https://api.hindsight.vectorize.io
   HINDSIGHT_API_KEY=your-hindsight-key
   GROQ_API_KEY=your-groq-key
   ```

   `.env` is gitignored. Secrets are never committed.

4. Seed the 20 synthetic incidents (safe to rerun; each incident uses a stable `document_id` and its date as `timestamp`):

   ```bash
   python seed.py
   ```

5. Run the app:

   ```bash
   streamlit run app.py
   ```

## How Hindsight is used

- **Memory bank:** `incidents` (all incidents live in one bank).
- **Retain:** `memory.remember()` calls `client.retain(bank_id="incidents", content=..., context="incident post-mortem", document_id=..., timestamp=...)`. `format_postmortem()` writes full sentences naming the service, date, root cause, the fix that worked, and every fix that did **not** work. Rerunning `seed.py` overwrites the same documents instead of duplicating them.
- **Recall:** `memory.recall(alert)` calls `client.recall(bank_id="incidents", query=alert)` and returns the matching memories. `agent.advise()` labels them `[M1]`, `[M2]`, ... in the prompt and asks the LLM to cite them, rank proven fixes first, and warn against fixes that failed.
- **Reflect:** the optional "What we've learned" panel calls `client.reflect(bank_id="incidents", query=..., budget="low")` to summarize recurring root causes and failed fixes across incidents.

## Error handling

- Hindsight failures raise `MemoryServiceError` with a clear message; the app shows it with `st.error` instead of crashing.
- Groq failures raise `AgentError`; LLM calls use a 30s timeout and are retried once. Empty replies are treated as failures.
- The Streamlit app keeps the last diagnosis in `st.session_state`, uses spinners for slow calls, and requires an alert and root cause before saving a post-mortem.

## 60-second demo script

1. Start the app with `streamlit run app.py`.
2. Paste this alert into **Alert or error log**:

   ```text
   payments-api: p99 latency > 2s and 502 rate 8% on /charge
   ```

3. Click **Diagnose**. Two answers appear side by side:
   - **Memory off (left):** generic advice with no history.
   - **Memory on (right):** cites past incidents like `[M1]` and `[M2]`, puts the fixes that worked first (for example rolling back deploy 2.4.1 or isolating timed-out calls), and warns against `Restarted the pods` and blindly increasing the connection pool size. Open **Memories used** to show the recalled incidents.
4. **Live learning loop:** in the **Post-mortem** section enter:
   - Service: `payments-api`
   - Root cause: `A new retry loop queued requests without a timeout`
   - Fix that worked: `Added a 2s timeout to the retry loop`
   - Fixes that failed: `Restarted the pods` (one per line if more than one)

   Click **Save to memory**, then click **Diagnose** again on the same alert. The memory-on answer now also cites the newly saved incident and warns against restarting the pods for this case.
5. Optional: open **What we've learned (Hindsight reflect)** and click **Generate summary** for a cross-incident summary of recurring root causes and fixes that did not work.
