"""LangGraph workflow connecting the three agents (Stage 2: basic flow)."""

import sys
import uuid
from pathlib import Path

# Allow running directly as: python src/graph.py
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from dotenv import load_dotenv

load_dotenv(ROOT_DIR / ".env")

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from src.calling_agent import calling_agent_node
from src.db import get_visit_details
from src.decision_agent import decision_agent_node, human_handoff_node
from src.detail_agent import detail_agent_node
from src.state import AgentState


def route_after_calling(state: AgentState) -> str:
    """Route based on the calling agent's saved choice."""
    choice = state.get("call_choice")
    if choice == "skipped_dnc":
        return "end"
    if choice in ("confirm", "reschedule"):
        return "detail_agent"
    # cancel, no_answer (2x), wrong_key (2x), urgent_safety, dnc_request
    return "decision_agent"


def route_after_decision(state: AgentState) -> str:
    """Pause for human handoff only when sent_to_human is True."""
    return "human_handoff" if state.get("sent_to_human") else "end"


def build_graph(checkpointer=None):
    """Build and compile the Shramii Voice AI Agent graph."""
    builder = StateGraph(AgentState)

    builder.add_node("calling_agent", calling_agent_node)
    builder.add_node("detail_agent", detail_agent_node)
    builder.add_node("decision_agent", decision_agent_node)
    builder.add_node("human_handoff", human_handoff_node)

    builder.add_edge(START, "calling_agent")
    builder.add_conditional_edges(
        "calling_agent",
        route_after_calling,
        {
            "detail_agent": "detail_agent",
            "decision_agent": "decision_agent",
            "end": END,
        },
    )
    builder.add_edge("detail_agent", "decision_agent")
    builder.add_conditional_edges(
        "decision_agent",
        route_after_decision,
        {
            "human_handoff": "human_handoff",
            "end": END,
        },
    )
    builder.add_edge("human_handoff", END)

    return builder.compile(checkpointer=checkpointer or InMemorySaver())


def make_initial_state(
    visit_id: int,
    run_id: str | None = None,
    scripted_replies: list[str] | None = None,
) -> tuple[AgentState, dict]:
    """Load visit info from PostgreSQL and build (initial_state, graph_config)."""
    visit = get_visit_details(visit_id)
    if not visit:
        raise ValueError(f"Visit {visit_id} not found in PostgreSQL.")

    actual_run_id = run_id or uuid.uuid4().hex[:8]
    thread_id = f"visit-{visit_id}-{actual_run_id}"

    state: AgentState = {
        "visit_id": visit["visit_id"],
        "run_id": actual_run_id,
        "customer_id": visit["customer_id"],
        "customer_name": visit["customer_name"],
        "appliance": visit["appliance"],
        "visit_date": str(visit["visit_date"]),
        "scheduled_slot": visit["scheduled_slot"],
        "technician_id": visit["technician_id"],
        "technician_name": visit["technician_name"],
        "do_not_call": visit["do_not_call"],
        "scripted_replies": scripted_replies,
        "reply_index": 0,
        "transcript": [],
        "call_attempts": 0,
        "call_choice": None,
        "needs_human": False,
        "detail_attempts": 0,
        "safety_triggered": False,
        "dnc_requested": False,
        "sent_to_human": False,
    }
    config = {"configurable": {"thread_id": thread_id}}
    return state, config


if __name__ == "__main__":
    graph = build_graph()
    vid = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    initial_state, config = make_initial_state(vid)
    print(f"=== Running Visit {vid} ({initial_state['customer_name']}) | thread_id={config['configurable']['thread_id']} ===")
    result = graph.invoke(initial_state, config=config)
    if result.get("__interrupt__"):
        info = result["__interrupt__"][0].value
        print(f"\n[INTERRUPTED] {info['prompt']}")
        print(f"  Reason: {info['reason']} | Free slots: {info['free_slots']}")
        choice = input("[Human Reviewer (keep/cancel/move)]: ").strip().lower()
        result = graph.invoke(Command(resume=choice), config=config)
    print(f"=== Done | decision={result.get('decision')} | sent_to_human={result.get('sent_to_human')} ===")

