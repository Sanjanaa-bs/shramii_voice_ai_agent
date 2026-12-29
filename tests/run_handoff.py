"""Stage 5 handoff and scheduling tests using fake LLM replies (0 Groq calls)."""

import os
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

# Disable LangSmith network uploads inside this offline handoff test only
os.environ["LANGSMITH_TRACING"] = "false"

from dotenv import load_dotenv

load_dotenv(ROOT_DIR / ".env", override=False)

from langgraph.types import Command

import src.detail_agent as da
from src.db import get_mongo_db, get_tomorrow_schedule, reset_mock_data
from src.graph import build_graph, make_initial_state


class FakeLLM:
    def __init__(self, payloads):
        self.payloads = list(payloads)

    def invoke(self, _):
        return da.VisitDetails(**self.payloads.pop(0))


def run_case(label: str, visit_id: int, replies: list[str], payloads: list[dict], resume=None) -> dict:
    print(f"\n=== {label} ===")
    t0 = time.time()
    orig = da.get_structured_llm
    da.get_structured_llm = lambda: FakeLLM(payloads)
    try:
        g = build_graph()
        st, cfg = make_initial_state(visit_id, scripted_replies=replies)
        out = g.invoke(st, config=cfg)
        if out.get("__interrupt__"):
            info = out["__interrupt__"][0].value
            print(f"  [interrupt() paused]: {info['reason']}")
            if resume is not None:
                out = g.invoke(Command(resume=resume), config=cfg)
        print(f"  -> final decision={out.get('decision')} | elapsed={time.time() - t0:.2f}s")
        return out
    finally:
        da.get_structured_llm = orig


def main() -> None:
    reset_mock_data(clear_mongo=True)

    # 1. Cancel with waiting-list match (V6 in 14:00-16:00 -> Rahul Mehta)
    r1 = run_case("1. Cancel WITH waitlist match (V6)", 6, ["2"], [])
    assert r1["decision"] == "cancelled" and "Rahul Mehta" in r1["reason"]

    # 2. Cancel with NO waiting-list match (V1 in 09:00-11:00)
    r2 = run_case("2. Cancel with NO waitlist match (V1)", 1, ["2"], [])
    assert r2["decision"] == "cancelled" and "no waiting customer" in r2["reason"].lower()

    # 3. Move to another day (V7 in 14:00-16:00 -> frees place, promotes Pooja Desai)
    r3 = run_case(
        "3. Move to another day (V7)",
        7,
        ["3", "Spin stops, Opposite Water Tank, next Tuesday please"],
        [{"intent": "reschedule", "problem": "Spin stops", "landmark": "Opposite Water Tank", "other_day_requested": True, "language": "en"}],
        resume="keep",
    )
    assert r3["decision"] == "human_keep"

    # 4. Human handoff resumed with KEEP (V3 no_answer)
    r4 = run_case("4. Human handoff resumed: KEEP (V3)", 3, ["", ""], [], resume="keep")
    assert r4["decision"] == "human_keep"

    # 5. Human handoff resumed with CANCEL (V4 wrong_key in 11:00-13:00 -> Arjun Rao)
    r5 = run_case("5. Human handoff resumed: CANCEL (V4)", 4, ["7", "7"], [], resume="cancel")
    assert r5["decision"] == "human_cancel" and "Arjun Rao" in r5["reason"]

    # 6. Human handoff resumed with MOVE (V5 urgent -> moved to free 16:00-18:00)
    r6 = run_case(
        "6. Human handoff resumed: MOVE (V5)",
        5,
        ["burning smell from purifier"],
        [],
        resume={"action": "move", "slot": "16:00-18:00"},
    )
    assert r6["decision"] == "human_move"

    # 7. Full slot where customer chooses NONE -> sent to human
    r7 = run_case(
        "7. Full slot, customer chooses NONE (V2)",
        2,
        ["3", "Water not draining, Opposite City Bank, 14:00-16:00", ""],
        [{"intent": "reschedule", "problem": "Water not draining", "landmark": "Opposite City Bank", "preferred_slot": "14:00-16:00", "language": "en"}],
        resume="keep",
    )
    assert r7["decision"] == "human_keep"

    print("\n=== Final Schedule (by technician) ===")
    for row in get_tomorrow_schedule():
        print(
            f"  {row['technician']:13s} | {row['slot']} | V{row['visit_id']:<2d} | "
            f"{row['customer']:15s} | visit={row['visit_status']:13s} | sched={row['schedule_status']}"
        )

    logs = list(get_mongo_db()["decision_logs"].find({}, {"_id": 0, "visit_id": 1, "decision": 1, "sent_to_human": 1}))
    print(f"\nMongoDB decision_logs saved: {len(logs)}")

    reset_mock_data(clear_mongo=True)
    print("ALL HANDOFF TESTS PASSED. Mock data reset.")


if __name__ == "__main__":
    main()

