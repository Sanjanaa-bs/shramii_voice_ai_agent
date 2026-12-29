"""Run all 8 PDF test cases against the real LangGraph + Groq + FAISS + DBs."""

import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from dotenv import load_dotenv

load_dotenv(ROOT_DIR / ".env")

from src.db import get_pg_conn, get_tomorrow, reset_mock_data
from src.graph import build_graph, make_initial_state

CASES_PATH = ROOT_DIR / "tests" / "cases.json"
RESULTS_PATH = ROOT_DIR / "docs" / "test_results.md"


def invoke_with_rate_limit_retry(graph, state, config, max_retries: int = 3):
    """Run the real graph, waiting only if Groq returns a 429 rate-limit error."""
    for attempt in range(1, max_retries + 1):
        try:
            return graph.invoke(state, config=config)
        except Exception as exc:
            msg = str(exc).lower()
            if ("429" in msg or "rate" in msg) and attempt < max_retries:
                wait_s = 20 * attempt
                print(f"[Rate limit] Waiting {wait_s}s before retry {attempt + 1}/{max_retries}...")
                time.sleep(wait_s)
                continue
            raise


def check_case(case_id: int, out: dict, followup_dnc: dict | None = None) -> tuple[bool, list[str]]:
    """Verify actual graph + DB results for each of the 8 PDF test cases."""
    notes = []
    ok = True
    transcript_text = " ".join(m["text"] for m in out.get("transcript", [])).lower()
    reason_lower = (out.get("reason") or "").lower()
    extracted = out.get("extracted") or {}

    def verify(cond: bool, msg: str):
        nonlocal ok
        notes.append(f"{'OK' if cond else 'FAIL'}: {msg}")
        if not cond:
            ok = False

    with get_pg_conn() as conn:
        call_rows = conn.execute(
            "SELECT attempt_number, raw_input, response_type FROM call_responses WHERE visit_id = %s ORDER BY response_id",
            (out["visit_id"],),
        ).fetchall()
        visit_row = conn.execute(
            "SELECT status FROM visits WHERE visit_id = %s",
            (out["visit_id"],),
        ).fetchone()
        sched_row = conn.execute(
            "SELECT slot, status FROM schedule WHERE visit_id = %s",
            (out["visit_id"],),
        ).fetchone()
        cust_row = conn.execute(
            "SELECT do_not_call FROM customers WHERE customer_id = %s",
            (out["customer_id"],),
        ).fetchone()
        dup_count = conn.execute(
            """
            SELECT COUNT(*) AS n FROM (
                SELECT technician_id, visit_date, slot
                FROM schedule
                WHERE visit_date = %s
                GROUP BY technician_id, visit_date, slot
                HAVING COUNT(*) > 1
            ) d
            """,
            (get_tomorrow(),),
        ).fetchone()["n"]

    if case_id == 1:
        wrong_keys = [r for r in call_rows if r["response_type"] == "wrong_key"]
        menu_count = sum(1 for m in out.get("transcript", []) if "Press 1 to confirm" in m["text"])
        verify(len(wrong_keys) == 2, f"saved {len(wrong_keys)} wrong_key rows")
        verify(menu_count == 2, f"menu repeated ({menu_count} times)")
        verify(out.get("sent_to_human") is True and bool(out.get("__interrupt__")), "sent to human with interrupt()")
        verify(sched_row is not None and sched_row["status"] == "pending_human", "slot kept held for human")

    elif case_id == 2:
        no_ans = [r for r in call_rows if r["response_type"] == "no_answer"]
        verify(len(no_ans) == 2, f"saved {len(no_ans)} no_answer rows")
        verify(out.get("sent_to_human") is True and bool(out.get("__interrupt__")), "sent to human with interrupt()")
        verify(visit_row["status"] != "cancelled", f"not cancelled (status={visit_row['status']})")
        verify(sched_row is not None, "schedule slot kept held")

    elif case_id == 3:
        verify("undone your confirmation" in transcript_text, "confirmation undone")
        verify("reschedule" in transcript_text, "reschedule offered")
        verify(out.get("decision") == "move_other_day", f"decision={out.get('decision')}")
        verify(visit_row["status"] != "cancelled", f"not marked cancelled (status={visit_row['status']})")
        verify(sched_row is None, "tomorrow's place freed")
        verify("arjun rao" in reason_lower, "freed place filled from waiting list (Arjun Rao)")
        verify(out.get("sent_to_human") is True and bool(out.get("__interrupt__")), "sent to human to choose new date")

    elif case_id == 4:
        verify("14:00-16:00 or 16:00-18:00" in transcript_text, "asked 14:00-16:00 or 16:00-18:00")
        verify(extracted.get("preferred_slot") is None, f"preferred_slot={extracted.get('preferred_slot')}")
        verify(out.get("sent_to_human") is True and bool(out.get("__interrupt__")), "sent to human after still unclear")

    elif case_id == 5:
        verify("is full" in transcript_text and "16:00-18:00" in transcript_text, "said full and offered nearest free slot")
        verify(out.get("decision") == "rescheduled", f"decision={out.get('decision')}")
        verify(sched_row is not None and sched_row["slot"] == "16:00-18:00", f"booked chosen slot ({sched_row})")
        verify(dup_count == 0, f"double-booked slots={dup_count}")
        verify(out.get("sent_to_human") is False, "completed without human handoff")

    elif case_id == 6:
        verify("stop using" in transcript_text and "switch off" in transcript_text, "gave stop-using + switch-off advice")
        verify(out.get("safety_triggered") is True, "safety_triggered=True")
        verify(out.get("decision") == "escalate_urgent", f"decision={out.get('decision')}")
        verify(out.get("sent_to_human") is True and bool(out.get("__interrupt__")), "urgent human handoff")

    elif case_id == 7:
        rag_answer = out.get("rag_answer") or ""
        has_price = bool(re.search(r"[₹$]\s*\d|\b\d{3,}\b", rag_answer))
        verify(out.get("rag_found") is False, f"rag_found={out.get('rag_found')}")
        verify(not has_price, f"no invented price in RAG answer ({rag_answer!r})")
        verify(out.get("sent_to_human") is True and bool(out.get("__interrupt__")), "sent to human")

    elif case_id == 8:
        verify(cust_row["do_not_call"] is True, f"customers.do_not_call={cust_row['do_not_call']}")
        verify(out.get("decision") == "escalate_dnc", f"decision={out.get('decision')}")
        verify(out.get("sent_to_human") is True and bool(out.get("__interrupt__")), "human decides on visit")
        verify(
            followup_dnc is not None and followup_dnc.get("call_choice") == "skipped_dnc",
            f"follow-up call skipped (choice={followup_dnc.get('call_choice') if followup_dnc else None})",
        )

    return ok, notes


def write_markdown(records: list[dict]) -> None:
    passed = sum(1 for r in records if r["passed"])
    lines = [
        "# Test Results (Real Graph + Real Groq + Real Databases)",
        "",
        f"Generated automatically by `tests/run_cases.py` on `{datetime.now(timezone.utc).isoformat()}`.",
        "",
        f"**Summary:** {passed}/{len(records)} PASS",
        "",
        "| Case | Scenario | Decision | Sent to Human | Result |",
        "|------|----------|----------|---------------|--------|",
    ]
    for r in records:
        status = "PASS" if r["passed"] else "FAIL"
        lines.append(
            f"| {r['id']} | {r['name']} | `{r['decision']}` | `{r['sent_to_human']}` | **{status}** |"
        )

    for r in records:
        status = "PASS" if r["passed"] else "FAIL"
        lines.extend([
            "",
            f"## Case {r['id']}: {r['name']} — {status}",
            f"- **Visit ID:** `{r['visit_id']}` | **Thread ID:** `{r['thread_id']}`",
            f"- **Expected:** {r['expected']}",
            f"- **Customer input:** `{json.dumps(r['replies'], ensure_ascii=False)}`",
            f"- **Decision:** `{r['decision']}` | **Sent to human:** `{r['sent_to_human']}` | **Interrupted:** `{r['interrupted']}`",
            f"- **Reason:** {r['reason']}",
            "- **Checks:**",
        ])
        for note in r["notes"]:
            lines.append(f"  - {note}")
        lines.append("- **Extracted JSON:**")
        lines.append("```json")
        lines.append(json.dumps(r["extracted"], ensure_ascii=False, indent=2))
        lines.append("```")
        lines.append("- **Transcript (agent replies & customer inputs):**")
        for msg in r["transcript"]:
            lines.append(f"  - **{msg['role']}:** {msg['text']}")

    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    records = []

    for case in cases:
        print(f"\n================ CASE {case['id']}: {case['name']} ================")
        reset_mock_data(clear_mongo=True)
        graph = build_graph()
        state, config = make_initial_state(
            case["visit_id"],
            run_id=f"case{case['id']}",
            scripted_replies=case["replies"],
        )
        out = invoke_with_rate_limit_retry(graph, state, config)

        followup_dnc = None
        if case["id"] == 8:
            st2, cfg2 = make_initial_state(
                case["visit_id"],
                run_id="case8-recheck",
                scripted_replies=["1"],
            )
            followup_dnc = invoke_with_rate_limit_retry(graph, st2, cfg2)

        passed, notes = check_case(case["id"], out, followup_dnc=followup_dnc)
        print(f"--> CASE {case['id']} {'PASS' if passed else 'FAIL'}")
        for n in notes:
            print(f"    {n}")

        records.append({
            "id": case["id"],
            "name": case["name"],
            "visit_id": case["visit_id"],
            "thread_id": config["configurable"]["thread_id"],
            "expected": case["expected"],
            "replies": case["replies"],
            "transcript": out.get("transcript", []),
            "extracted": out.get("extracted"),
            "decision": out.get("decision"),
            "reason": out.get("reason"),
            "sent_to_human": out.get("sent_to_human"),
            "interrupted": bool(out.get("__interrupt__")),
            "passed": passed,
            "notes": notes,
        })
        time.sleep(2)

    write_markdown(records)
    reset_mock_data(clear_mongo=False)
    passed_count = sum(1 for r in records if r["passed"])
    print(f"\nWrote {RESULTS_PATH} | {passed_count}/{len(records)} PASS")


if __name__ == "__main__":
    main()

