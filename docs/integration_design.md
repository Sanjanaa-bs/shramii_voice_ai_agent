# Integration Design (One Page, No Code)

How the Voice AI Agent plugs into an existing home appliance booking platform.

```mermaid
flowchart LR
    BP["Booking Platform<br/>(existing backend)"] -->|"POST /calls/confirm-batch<br/>(visit list for tomorrow)"| API["Voice Agent API<br/>& Queue Worker"]
    API -->|"Trigger outbound call<br/>(with visit_id + run_id)"| TEL["Telephony Provider<br/>(Twilio / Exotel)<br/>+ Speech-to-Text / TTS"]
    TEL -->|"Webhooks: dtmf, speech,<br/>call_status, recording"| WH["Webhook Receiver<br/>(idempotent event ID)"]
    WH --> GRAPH["LangGraph Orchestrator<br/>(Calling, Detail, RAG,<br/>Decision Agents)"]
    GRAPH --> PG[("PostgreSQL<br/>visits, schedule,<br/>call_responses, waiting_list")]
    GRAPH --> MG[("MongoDB<br/>transcripts, extractions,<br/>decision_logs")]
    GRAPH -->|"Callback webhook<br/>(confirmed / rescheduled /<br/>cancelled / pending_human)"| BP
    GRAPH -->|"Pause on urgent/unclear"| OPS["Human Support Dashboard<br/>(keep / cancel / move)"]
    OPS -->|"POST /handoffs/{id}/resolve"| GRAPH
```

## APIs
- **Booking Platform → Voice Agent:** Starts tomorrow's confirmation campaign with the list of scheduled visit IDs, customer phone numbers (excluding `do_not_call`), appliance details, and current technician slots. Also supports querying live call status per visit.
- **Voice Agent → Booking Platform:** Reports final outcomes (confirmed, rescheduled with new slot/technician, cancelled plus waiting-list promotion, or held for human review) and lets support staff resume a paused handoff with `keep`, `cancel`, or `move`.
- **Internal FAQ Endpoint:** Serves read-only approved policy/visit-fee entries so the RAG index refreshes without code changes.

## Webhooks
- **Inbound from Telephony Provider:**
  - *Call status* (ringing, answered, no-answer, failed) saved to `call_responses`.
  - *DTMF / key press* (`1`, `2`, `3`, or invalid key) routed to the calling agent.
  - *Speech transcript* (Hindi/English/Hinglish text from ASR) routed through keyword safety checks before the LLM.
- **Outbound to Booking Platform:** Fires once a decision is finalized or a human resolves an escalated case. Every webhook is signed (HMAC header) and carries a unique `event_id` for safe deduplication.

## Database Tables & Ownership
- **PostgreSQL (system of record):** `customers` (including `do_not_call`), `technicians`, `visits`, `waiting_list`, `call_responses`, and `schedule`. Unique constraints on `(technician_id, visit_date, slot)` and `(visit_id)` enforce zero double booking even under concurrent calls.
- **MongoDB (unstructured logs):** `transcripts` (full call turns), `extractions` (raw text + structured JSON + any retry errors), and `decision_logs` (decision, one-line reason, `sent_to_human`, timestamp).
- **Checkpointer Storage (Production):** Replace the demo's in-memory checkpointer with PostgreSQL checkpoint storage so paused `interrupt()` calls survive worker restarts.

## Failure Handling
- **Retries:** Temporary telephony, ASR, or LLM timeouts retry with short exponential backoff (capped at 2 attempts in call/detail flows; failed extractions escalate to a human rather than guessing).
- **Duplicate Webhooks:** Store each processed telephony `event_id` / booking `idempotency_key` before running state updates; duplicate deliveries return `200 OK` immediately without double-charging, double-calling, or re-booking.
- **Telephony Provider Down:** Keep jobs in a durable retry queue; if unreachable after the retry window, mark the call attempt failed and keep tomorrow's schedule slot **held** for human follow-up instead of cancelling.
- **Database Down:** Reject webhook processing with `5xx` so the provider retries later, use a 5-second `lock_timeout` on PostgreSQL to avoid stuck workers, and alert ops if either database fails health checks. Never confirm a slot to the customer before the PostgreSQL commit succeeds.
