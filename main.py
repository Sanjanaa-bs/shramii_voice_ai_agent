"""Run all 10 visits with scripted replies, or one visit interactively via keyboard."""

import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT_DIR))

from dotenv import load_dotenv

load_dotenv(ROOT_DIR / ".env")

from langgraph.types import Command

from src.db import get_mongo_db, get_tomorrow_schedule, reset_mock_data
from src.graph import build_graph, make_initial_state

# One scripted call per seeded visit (1..10) to demonstrate the full day's batch run.
SCRIPTED_DAY = {
    1:  (["1", "Split AC not cooling, near Metro Gate 2, 09:00-11:00"], None),
    2:  (["1", "वॉशिंग मशीन से पानी नहीं निकल रहा, सिटी बैंक के सामने, सुबह 9 से 11"], None),
    3:  (["2"], None),  # cancels 11:00-13:00 -> promotes waiting customer Arjun Rao
    4:  (["7", "7"], "keep"),  # wrong key twice -> human keeps
    5:  (["3", "Water purifier low flow, next to Apollo Clinic, 14:00-16:00", "16:00-18:00"], None),
    6:  (["2"], None),  # cancels 14:00-16:00 -> promotes waiting customer Rahul Mehta
    7:  (["1", "There is a burning smell from my washing machine"], "keep"),  # urgent safety
    8:  (["Do not call me again"], "keep"),  # DNC request
    9:  (["", ""], "keep"),  # no answer twice
    10: (["1", "How much will the repair cost?"], "keep"),  # unknown FAQ -> human
}


def run_single_interactive(visit_id: int) -> None:
    """Run one visit using live keyboard input (and interactive human review if paused)."""
    graph = build_graph()
    state, config = make_initial_state(visit_id)
    print(f"=== Interactive Call: Visit {visit_id} ({state['customer_name']}) | thread={config['configurable']['thread_id']} ===")
    out = graph.invoke(state, config=config)
    if out.get("__interrupt__"):
        info = out["__interrupt__"][0].value
        print(f"\n[HUMAN HANDOFF] {info['prompt']}")
        print(f"  Reason: {info['reason']} | Free slots: {info['free_slots']}")
        choice = input("[Human Reviewer (keep/cancel/move)]: ").strip().lower()
        out = graph.invoke(Command(resume=choice), config=config)
    print(f"=== Done | decision={out.get('decision')} | sent_to_human={out.get('sent_to_human')} ===")


def run_all_ten() -> None:
    """Reset mock data, simulate all 10 visits, print human cases and final schedule."""
    reset_mock_data(clear_mongo=True)
    graph = build_graph()

    for visit_id in range(1, 11):
        replies, resume_action = SCRIPTED_DAY[visit_id]
        state, config = make_initial_state(visit_id, run_id=f"batch-{visit_id}", scripted_replies=replies)
        print(f"\n--- Visit {visit_id}: {state['customer_name']} ({state['scheduled_slot']}) ---")
        out = graph.invoke(state, config=config)
        if out.get("__interrupt__") and resume_action:
            out = graph.invoke(Command(resume=resume_action), config=config)
        time.sleep(1.5)

    print("\n=== Cases Sent to a Human (MongoDB decision_logs) ===")
    human_logs = list(
        get_mongo_db()["decision_logs"].find({"sent_to_human": True}, {"_id": 0}).sort("visit_id", 1)
    )
    for log in human_logs:
        print(f"  V{log['visit_id']:<2d} | {log['decision']:16s} | {log['reason']}")

    print("\n=== Final Tomorrow Schedule (PostgreSQL, by technician) ===")
    for row in get_tomorrow_schedule():
        print(
            f"  {row['technician']:13s} | {row['slot']} | V{row['visit_id']:<2d} | "
            f"{row['customer']:15s} | visit={row['visit_status']:13s} | sched={row['schedule_status']}"
        )


if __name__ == "__main__":
    if len(sys.argv) > 1:
        run_single_interactive(int(sys.argv[1]))
    else:
        run_all_ten()

