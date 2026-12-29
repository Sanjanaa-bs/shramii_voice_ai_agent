# Agent Flow Diagram

Matches the real nodes and conditional routes defined in [src/graph.py](../src/graph.py).

```mermaid
flowchart TD
    START([START]) --> calling_agent["calling_agent<br/>(no LLM, max 2 attempts)"]

    calling_agent -->|"do_not_call = true<br/>(skipped_dnc)"| END_NODE([END])
    calling_agent -->|"key 1 (confirm) or 3 (reschedule)"| detail_agent["detail_agent<br/>(keyword checks, Groq JSON,<br/>Case 3 override, RAG, max 1 follow-up)"]
    calling_agent -->|"key 2 (cancel), 2x no_answer,<br/>2x wrong_key, urgent_safety,<br/>or dnc_request"| decision_agent["decision_agent<br/>(Python rules, no LLM)"]

    detail_agent --> decision_agent

    decision_agent -->|"sent_to_human = false<br/>(confirmed, cancelled, rescheduled)"| END_NODE
    decision_agent -->|"sent_to_human = true<br/>(escalate_urgent, escalate_dnc,<br/>escalate_human, move_other_day,<br/>slot_full, slot_conflict)"| human_handoff["human_handoff<br/>interrupt() -> Command(resume=keep|cancel|move)<br/>no DB writes before interrupt()"]

    human_handoff --> END_NODE
```

## Node Summary
- **`calling_agent` (`src/calling_agent.py`):** Checks `do_not_call`, runs safety and DNC keyword checks before `wrong_key`, asks the exact `Press 1/2/3` menu (up to 2 attempts), and saves every response to PostgreSQL `call_responses` and MongoDB `transcripts`.
- **`detail_agent` (`src/detail_agent.py`):** Runs Hindi/English/Hinglish danger and DNC keyword checks before calling Groq, extracts structured JSON (1 retry on failure), handles Case 3 confirmation override, answers FAQ questions strictly via FAISS RAG (`src/rag.py`), and asks at most 1 follow-up for vague or missing details.
- **`decision_agent` (`src/decision_agent.py`):** Applies deterministic Python rules (no LLM) to keep, reschedule, offer nearest free slots, free tomorrow's slot, promote the first matching waiting-list customer, or hold for a human. Logs a one-line reason in MongoDB `decision_logs`.
- **`human_handoff` (`src/decision_agent.py`):** Pauses the graph via LangGraph `interrupt()` using `InMemorySaver` checkpointing. Only after `Command(resume=...)` arrives with `keep`, `cancel`, or `move` does it write the final decision to PostgreSQL and MongoDB.
