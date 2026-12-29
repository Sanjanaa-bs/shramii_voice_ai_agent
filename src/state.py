"""Shared LangGraph state for one customer call run."""

from typing import Optional
from typing_extensions import TypedDict


class AgentState(TypedDict, total=False):
    # Identifiers and loaded visit info
    visit_id: int
    run_id: str
    customer_id: int
    customer_name: str
    appliance: str
    visit_date: str
    scheduled_slot: str
    technician_id: Optional[int]
    technician_name: Optional[str]
    do_not_call: bool

    # Input mode: None = live keyboard input(), list = scripted test replies
    scripted_replies: Optional[list[str]]
    reply_index: int
    transcript: list[dict]

    # Calling agent outputs
    call_attempts: int
    call_choice: Optional[str]  # confirm | cancel | reschedule | no_answer | wrong_key | skipped_dnc
    needs_human: bool

    # Detail agent outputs (Stage 3)
    extracted: Optional[dict]
    detail_attempts: int
    safety_triggered: bool
    dnc_requested: bool

    # RAG outputs (Stage 4)
    rag_answer: Optional[str]
    rag_found: Optional[bool]

    # Decision agent & human handoff outputs (Stage 5)
    decision: Optional[str]
    reason: Optional[str]
    sent_to_human: bool
    human_action: Optional[str]

