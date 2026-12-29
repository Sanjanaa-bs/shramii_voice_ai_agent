# Shramii Voice AI Agent

A terminal-based multi-agent system for a home appliance repair service. For tomorrow's 10 booked visits (3 technicians × 4 slots = 12 places, 4 customers on the waiting list), it simulates calling each customer, collects appliance details in Hindi, English, or Hinglish, answers FAQ questions without guessing prices, builds tomorrow's schedule without double booking, promotes waiting-list customers into freed slots, and pauses unclear or urgent cases for a human reviewer.

## Submission Details
- **Full Name:** Sanjana BS
- **Demo Video (3 min):** PASTE_VIDEO_LINK
- **LangSmith Successful Trace (`full confirmed call`):** https://aws.smith.langchain.com/public/3d40876c-0262-478d-8c90-0501ad7776e7/r *(run ID: `01a2c0ae-e309-7471-b5be-3cd85721c167`)*
- **LangSmith Failed Trace (`invalid model error`):** https://aws.smith.langchain.com/public/dcb163b4-ac8a-4a2a-b3e2-bdcf38325289/r *(run ID: `01a2c09f-b6d8-7a48-84c7-dde4c8958019`)*

## The Three Agents (+ Human Handoff)
1. **Calling Agent (`src/calling_agent.py`, no LLM):** Skips customers with `do_not_call = true`. Says `"Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule."` Runs English/Hinglish/Hindi danger and do-not-call keyword checks before treating text as a wrong key. Allows up to 2 attempts and saves every attempt (`confirm`, `cancel`, `reschedule`, `wrong_key`, `no_answer`, `skipped_dnc`, `text_reply`) in PostgreSQL.
2. **Detail Agent (`src/detail_agent.py`, Groq + LangChain + RAG):** Runs safety and do-not-call keyword checks **before any LLM call**. Extracts structured JSON via Pydantic (`VisitDetails`), uses `null` for unknown values, retries once on LLM failure, lets the latest clear statement override an earlier `1` press (offering reschedule/another day/cancel), asks at most 1 follow-up for vague or missing details, and answers FAQ questions strictly from `data/faq.md` using FAISS (`src/rag.py`).
3. **Decision Agent (`src/decision_agent.py`, plain Python rules, no LLM):** Keeps confirmed visits, moves reschedules to free slots (or offers nearest free slots when full and lets the customer pick safely), frees cancelled or another-day slots and promotes the first matching waiting-list customer, and holds unclear/urgent/no-answer/do-not-call visits for a human. Logs a one-line reason for every decision in MongoDB.
4. **Human Handoff (`human_handoff_node`):** Uses LangGraph `interrupt()` with `InMemorySaver` checkpointing. No database writes happen before `interrupt()`, because LangGraph restarts the node from its first line when resumed via `Command(resume=...)` with `keep`, `cancel`, or `move`.

## Technologies
- Python 3.12 (requires 3.11+)
- LangGraph (`StateGraph`, conditional routing, `InMemorySaver`, `interrupt()`, `Command(resume=...)`)
- LangChain + `langchain-groq` (model from `LLM_MODEL` in `.env`, starting with `openai/gpt-oss-120b`) + Pydantic structured output
- FAISS + `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (loaded lazily on first FAQ query)
- LangSmith tracing (AWS US endpoint in `.env.example`)
- PostgreSQL 16 (`psycopg`) and MongoDB 7 (`pymongo`) via Docker Compose

## Folder Structure
```text
docker-compose.yml        # PostgreSQL 16 (5432) and MongoDB 7 (host 27018 -> 27017)
requirements.txt          # Python dependencies
.env.example              # Config template (empty API key placeholders)
main.py                   # Run all 10 visits scripted, or 1 visit interactively
db/
  schema.sql              # Tables + UNIQUE double-booking constraints
  seed.sql                # 10 visits (14:00-16:00 full) + 4 waiting customers
  queries.sql             # Tomorrow's schedule ordered by technician and slot
  mongo_query.py          # Prints one saved document + all human-handoff logs
src/
  state.py                # Shared AgentState TypedDict
  db.py                   # Postgres/Mongo helpers, Asia/Kolkata dates, conflict handling
  calling_agent.py        # Menu prompt, keyword checks, 2-attempt loop
  detail_agent.py         # Structured extraction, override, follow-up, RAG call
  rag.py                  # Lazy FAISS index over data/faq.md
  decision_agent.py       # Deterministic rules + interrupt() human handoff
  graph.py                # Compiles the full LangGraph workflow
data/
  faq.md                  # 15 short FAQ/policy entries (₹299 visit fee; no repair total)
  training_samples.jsonl  # 10 Hindi/Hinglish/English extraction examples
tests/
  cases.json              # Definitions for the 8 PDF test cases
  run_cases.py            # Runs all 8 cases live & writes docs/test_results.md
  run_handoff.py          # Fast offline test of handoff/waitlist scenarios (fake LLM)
  failed_trace.py         # Triggers a failed LangSmith trace via invalid model name
docs/
  flow_diagram.md         # Mermaid diagram of src/graph.py
  integration_design.md   # One-page integration design (no code)
  test_results.md         # Generated output from the real 8-case run
```

## Windows Setup (PowerShell)
1. **Prerequisites:** Install **Python 3.12**, **Docker Desktop** (make sure it is running), and create **Groq** and **LangSmith** API keys.
2. **Create `.env`:**
   ```powershell
   Copy-Item .env.example .env
   ```
   Fill in `GROQ_API_KEY` and `LANGSMITH_API_KEY` in `.env` (never commit `.env`).
3. **Start PostgreSQL and MongoDB:**
   ```powershell
   docker compose up -d
   ```
   *(MongoDB is mapped to host port `27018` to avoid conflicting with a local MongoDB on `27017`.)*
4. **Create the virtual environment and install dependencies:**
   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
5. **Verify the database connection and double-booking constraint:**
   ```powershell
   python src/db.py
   ```

## Commands to Run
- **One interactive call (keyboard input, e.g., Visit 1):**
  ```powershell
  python main.py 1
  ```
- **All 10 visits (scripted batch run + prints human cases & final schedule):**
  ```powershell
  python main.py
  ```
- **All 8 PDF test cases (real Groq + regenerates `docs/test_results.md`):**
  ```powershell
  python -u tests/run_cases.py
  ```
- **Offline handoff and waiting-list tests (fake LLM, no Groq calls):**
  ```powershell
  python -u tests/run_handoff.py
  ```
- **Rebuild/test the local FAISS FAQ index:**
  ```powershell
  python src/rag.py
  ```
- **Failed LangSmith trace demo (intentionally errors with an invalid model name):**
  ```powershell
  python tests/failed_trace.py
  ```
- **Tomorrow's schedule SQL query:**
  ```powershell
  Get-Content db/queries.sql | docker exec -i shramii_postgres psql -U shramii -d shramii_voice
  ```
- **Inspect one MongoDB document and all human-handoff cases:**
  ```powershell
  python db/mongo_query.py
  ```

## Why PostgreSQL vs MongoDB
- **PostgreSQL** holds operational data that needs strict relationships, transactions, and hard integrity rules: `customers`, `technicians`, `visits`, `waiting_list`, `call_responses`, and `schedule`. Foreign keys keep references valid, and `UNIQUE` constraints make double booking impossible.
- **MongoDB** holds flexible, append-heavy logs that vary in shape per call: `transcripts` (variable-length conversation lists), `extractions` (raw text, structured JSON, or retry errors), and `decision_logs` (decision, one-line reason, `sent_to_human`, UTC timestamp).

## How Double Booking Is Prevented
1. In [db/schema.sql](db/schema.sql), `schedule` defines **two** unique constraints:
   - `UNIQUE (technician_id, visit_date, slot)` — one visit per technician per time slot.
   - `UNIQUE (visit_id)` — a visit cannot occupy two slots at once.
2. When inserting or moving a schedule row, `src/db.py` catches `psycopg.errors.UniqueViolation` cleanly, returns a conflict error with the remaining free slots, and lets `src/decision_agent.py` offer alternatives or escalate to a human.
3. PostgreSQL connections set `lock_timeout=5000` (5 seconds) so lock contention fails fast instead of hanging.

## Database Schema & Queries

### PostgreSQL Tables ([db/schema.sql](db/schema.sql))
- `customers` (`customer_id`, `name`, `phone`, `address`, `landmark`, `preferred_language`, `do_not_call`, `created_at`)
- `technicians` (`technician_id`, `name`, `specialty`, `phone`, `active`)
- `visits` (`visit_id`, `customer_id`, `visit_date`, `scheduled_slot`, `appliance`, `problem`, `landmark`, `status`, `created_at`)
- `waiting_list` (`waiting_id`, `customer_id`, `appliance`, `problem`, `preferred_slot`, `status`, `assigned_visit_id`, `created_at`)
- `call_responses` (`response_id`, `visit_id`, `attempt_number`, `raw_input`, `response_type`, `created_at`)
- `schedule` (`schedule_id`, `visit_id` UNIQUE, `technician_id`, `visit_date`, `slot`, `status`, `updated_at`, UNIQUE `(technician_id, visit_date, slot)`)

### Tomorrow's Schedule SQL Query ([db/queries.sql](db/queries.sql))
```sql
SELECT
    t.technician_id,
    t.name AS technician,
    s.visit_date,
    s.slot,
    s.visit_id,
    c.name AS customer,
    v.appliance,
    v.status AS visit_status,
    s.status AS schedule_status
FROM schedule s
JOIN technicians t ON t.technician_id = s.technician_id
JOIN visits v ON v.visit_id = s.visit_id
JOIN customers c ON c.customer_id = v.customer_id
WHERE s.visit_date = (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1
ORDER BY t.name, s.slot;
```

### One Real Saved MongoDB Document (`decision_logs`)
```json
{
  "visit_id": 1,
  "run_id": "batch-1",
  "decision": "confirmed",
  "reason": "Confirmed 09:00-11:00 with Amit Verma.",
  "sent_to_human": false,
  "timestamp": "2026-12-29T07:25:24.226526+00:00"
}
```

### MongoDB Query for Human-Handoff Cases (`db/mongo_query.py`)
```python
db["decision_logs"].find({"sent_to_human": True}, {"_id": 0}).sort("timestamp", -1)
```

## Test Case Summary (**8/8 PASS**)
Full transcripts, extracted JSON, decisions, and reasons are in [docs/test_results.md](docs/test_results.md).

| Case | Scenario | Decision | Sent to Human | Result |
|------|----------|----------|---------------|--------|
| 1 | Presses `7` twice | `escalate_human` | `True` | **PASS** |
| 2 | Does not answer twice | `escalate_human` | `True` | **PASS** |
| 3 | Presses `1`, then `"Actually, I will not be home"` (no reply -> frees slot, promotes waitlist, not cancelled) | `move_other_day` | `True` | **PASS** |
| 4 | Vague `"Come sometime after lunch, maybe"` (asks `14:00-16:00 or 16:00-18:00?`, then human) | `escalate_human` | `True` | **PASS** |
| 5 | Requests full slot `14:00-16:00`, then picks offered `16:00-18:00` (0 double bookings) | `rescheduled` | `False` | **PASS** |
| 6 | Reports burning smell (stop-using + switch-off advice, urgent escalation) | `escalate_urgent` | `True` | **PASS** |
| 7 | Asks `"How much will the repair cost?"` (RAG returns unknown, no invented price) | `escalate_human` | `True` | **PASS** |
| 8 | Says `"Do not call me again"` (sets `do_not_call=true`, skips future call, human decides) | `escalate_dnc` | `True` | **PASS** |

## Assumptions & Limitations
- Uses mock data only (all customer/technician names and phone numbers are fake) and a terminal text simulation instead of live telephony.
- Uses `InMemorySaver` for LangGraph checkpointing; paused `interrupt()` state does not persist across process restarts (production should use a PostgreSQL checkpointer).
- `data/faq.md` intentionally omits total repair costs so unknown price questions safely escalate to a human.
- "Tomorrow" is computed dynamically in `Asia/Kolkata` time in both Python and SQL so UTC Docker containers stay aligned with local dates.
- Keyword safety checks catch common English, Hinglish, and Hindi phrases; edge-case wording relies on the LLM fallback and human review.
- No web UI, authentication, REST API, cloud deployment, or model fine-tuning is included (per assignment scope). `data/training_samples.jsonl` holds 10 sample JSONL examples for reference only.

