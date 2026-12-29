"""Decision agent (plain Python rules, no LLM) and LangGraph interrupt() human handoff."""

from datetime import date

from langgraph.types import interrupt

from src.calling_agent import get_customer_reply
from src.db import (
    SLOTS,
    free_schedule_place,
    get_free_places,
    move_visit_to_place,
    promote_waiting_customer,
    save_decision_log,
    save_transcript,
    update_schedule_status,
    update_visit_record,
)
from src.state import AgentState


def nearest_free_slots(target_slot: str, free_places: list[dict]) -> list[str]:
    """Return unique free slots sorted by distance from target_slot."""
    unique_slots = sorted({p["slot"] for p in free_places})
    if target_slot not in SLOTS:
        return unique_slots
    target_idx = SLOTS.index(target_slot)
    return sorted(unique_slots, key=lambda s: (abs(SLOTS.index(s) - target_idx), SLOTS.index(s)))


def _handle_freed_place(freed: dict | None) -> str:
    """Try to fill a freed place from the waiting list and describe the result."""
    if not freed:
        return "No schedule place needed freeing."
    promoted = promote_waiting_customer(freed["technician_id"], freed["visit_date"], freed["slot"])
    if promoted:
        return (
            f"Freed {freed['slot']} filled by waiting customer "
            f"{promoted['customer_name']} (new Visit {promoted['visit_id']})."
        )
    return f"Freed {freed['slot']} left open (no waiting customer matched)."


def decision_agent_node(state: AgentState) -> dict:
    """Apply deterministic Python scheduling rules and log a one-line reason."""
    visit_id = state["visit_id"]
    run_id = state["run_id"]
    visit_date = date.fromisoformat(state["visit_date"])
    current_slot = state["scheduled_slot"]
    extracted = state.get("extracted") or {}
    call_choice = state.get("call_choice")
    transcript = list(state.get("transcript", []))
    reply_index = state.get("reply_index", 0)

    problem = extracted.get("problem")
    landmark = extracted.get("landmark")
    preferred_slot = extracted.get("preferred_slot")
    intent = extracted.get("intent")

    def finish(decision: str, reason: str, sent_to_human: bool) -> dict:
        print(f"[Decision Agent]: {decision} | {reason}")
        transcript.append({"role": "system", "text": f"Decision: {decision} — {reason}"})
        save_transcript(visit_id, run_id, transcript)
        save_decision_log(visit_id, run_id, decision, reason, sent_to_human)
        return {
            "decision": decision,
            "reason": reason,
            "sent_to_human": sent_to_human,
            "transcript": transcript,
            "reply_index": reply_index,
        }

    # 1. Urgent safety case -> keep held and escalate immediately
    if state.get("safety_triggered") or extracted.get("urgent"):
        update_visit_record(visit_id, "pending_human", problem=problem, landmark=landmark)
        update_schedule_status(visit_id, "pending_human")
        return finish(
            "escalate_urgent",
            f"Urgent safety issue reported; slot {current_slot} held for human action.",
            True,
        )

    # 2. Do-not-call request -> keep held for human to decide on the visit
    if state.get("dnc_requested") or call_choice == "dnc_request":
        update_visit_record(visit_id, "pending_human")
        update_schedule_status(visit_id, "pending_human")
        return finish(
            "escalate_dnc",
            f"Customer requested do-not-call; slot {current_slot} held for human decision.",
            True,
        )

    # 3. No answer, wrong key, unclear details, or unknown FAQ question
    if state.get("needs_human") or call_choice in ("no_answer", "wrong_key") or extracted.get("needs_human"):
        update_visit_record(visit_id, "pending_human", problem=problem, landmark=landmark)
        update_schedule_status(visit_id, "pending_human")
        if call_choice == "no_answer":
            reason = f"No answer after 2 attempts; slot {current_slot} held for human review."
        elif call_choice == "wrong_key":
            reason = f"Repeated invalid key presses; slot {current_slot} held for human review."
        elif state.get("rag_found") is False:
            reason = f"FAQ did not have the requested answer; slot {current_slot} held for human."
        else:
            reason = f"Unclear or incomplete details; slot {current_slot} held for human review."
        return finish("escalate_human", reason, True)

    # 4. Customer asked for another day -> free tomorrow's place, fill from waitlist, human picks date
    if extracted.get("other_day_requested"):
        freed = free_schedule_place(visit_id)
        update_visit_record(visit_id, "pending_human", problem=problem, landmark=landmark)
        wait_note = _handle_freed_place(freed)
        return finish(
            "move_other_day",
            f"Another day requested; sent to human to pick date. {wait_note}",
            True,
        )

    # 5. Cancelled (via menu press 2 or later clear override)
    if call_choice == "cancel" or intent == "cancel":
        freed = free_schedule_place(visit_id)
        update_visit_record(visit_id, "cancelled", problem=problem, landmark=landmark)
        wait_note = _handle_freed_place(freed)
        return finish("cancelled", f"Visit cancelled. {wait_note}", False)

    # 6. Reschedule within tomorrow
    if preferred_slot and (intent == "reschedule" or call_choice == "reschedule" or preferred_slot != current_slot):
        if preferred_slot == current_slot:
            update_visit_record(visit_id, "confirmed", problem=problem, landmark=landmark)
            update_schedule_status(visit_id, "confirmed")
            return finish(
                "confirmed",
                f"Customer kept existing slot {current_slot} with {state.get('technician_name')}.",
                False,
            )

        open_in_slot = get_free_places(visit_date, slot=preferred_slot)
        if not open_in_slot:
            nearest = nearest_free_slots(preferred_slot, get_free_places(visit_date))
            offer = ", ".join(nearest) if nearest else "none left tomorrow"
            offer_msg = (
                f"Slot {preferred_slot} is full. Nearest free slots: {offer}. "
                "Please choose one of these slots, or press Enter to ask a human."
            )
            print(f"[Decision Agent]: {offer_msg}")
            transcript.append({"role": "agent", "text": offer_msg})

            chosen_slot = None
            if nearest:
                temp_state = {**state, "reply_index": reply_index}
                raw_pick, reply_index = get_customer_reply(temp_state, "[Customer]: ")
                pick_clean = (raw_pick or "").strip()
                transcript.append({"role": "customer", "text": pick_clean if pick_clean else "<no answer>"})
                for s in nearest:
                    if s in pick_clean:
                        chosen_slot = s
                        break

            if chosen_slot:
                target_list = get_free_places(visit_date, slot=chosen_slot)
                if target_list:
                    target = target_list[0]
                    moved = move_visit_to_place(
                        visit_id, target["technician_id"], visit_date, chosen_slot, "rescheduled"
                    )
                    if moved["ok"]:
                        update_visit_record(
                            visit_id, "rescheduled", problem=problem, landmark=landmark, scheduled_slot=chosen_slot
                        )
                        wait_note = _handle_freed_place(moved["old_place"])
                        return finish(
                            "rescheduled",
                            f"Requested {preferred_slot} was full; booked chosen free slot {chosen_slot} with {target['technician']}. {wait_note}",
                            False,
                        )
                    update_visit_record(visit_id, "pending_human", problem=problem, landmark=landmark)
                    update_schedule_status(visit_id, "pending_human")
                    alt = ", ".join(moved["free_slots"]) if moved["free_slots"] else "none left tomorrow"
                    return finish(
                        "slot_conflict",
                        f"DB blocked double booking ({moved['constraint']}); free slots: {alt}.",
                        True,
                    )

            update_visit_record(visit_id, "pending_human", problem=problem, landmark=landmark)
            update_schedule_status(visit_id, "pending_human")
            return finish(
                "slot_full",
                f"Slot {preferred_slot} is full; offered nearest free slots ({offer}), none chosen. Current slot {current_slot} held.",
                True,
            )

        target = open_in_slot[0]
        moved = move_visit_to_place(visit_id, target["technician_id"], visit_date, preferred_slot, "rescheduled")
        if not moved["ok"]:
            nearest = nearest_free_slots(preferred_slot, [{"slot": s} for s in moved["free_slots"]])
            update_visit_record(visit_id, "pending_human", problem=problem, landmark=landmark)
            update_schedule_status(visit_id, "pending_human")
            offer = ", ".join(nearest) if nearest else "none left tomorrow"
            return finish(
                "slot_conflict",
                f"DB blocked double booking ({moved['constraint']}); nearest free slots: {offer}.",
                True,
            )

        update_visit_record(visit_id, "rescheduled", problem=problem, landmark=landmark, scheduled_slot=preferred_slot)
        wait_note = _handle_freed_place(moved["old_place"])
        return finish(
            "rescheduled",
            f"Moved to {preferred_slot} with {target['technician']}. {wait_note}",
            False,
        )

    # 7. Confirmed -> keep existing technician and slot
    update_visit_record(visit_id, "confirmed", problem=problem, landmark=landmark)
    update_schedule_status(visit_id, "confirmed")
    return finish(
        "confirmed",
        f"Confirmed {current_slot} with {state.get('technician_name')}.",
        False,
    )


def human_handoff_node(state: AgentState) -> dict:
    """Pause with interrupt() for a human decision (keep, cancel, or move).

    IMPORTANT: No database writes occur before interrupt(), because LangGraph
    restarts this node from its first line when resumed with Command(resume=...).
    """
    visit_date = date.fromisoformat(state["visit_date"])
    free_places = get_free_places(visit_date)
    payload = {
        "visit_id": state["visit_id"],
        "customer_name": state.get("customer_name"),
        "reason": state.get("reason"),
        "current_slot": state.get("scheduled_slot"),
        "free_slots": sorted({p["slot"] for p in free_places}),
        "prompt": "Human decision required: reply 'keep', 'cancel', or 'move' (or {'action': 'move', 'slot': '...'}).",
    }

    # Execution pauses here until Command(resume=...) is called
    resume_value = interrupt(payload)

    # --- Database writes start ONLY after resume ---
    visit_id = state["visit_id"]
    run_id = state["run_id"]
    if isinstance(resume_value, dict):
        action = str(resume_value.get("action", "")).strip().lower()
        requested_slot = resume_value.get("slot")
    else:
        action = str(resume_value).strip().lower()
        requested_slot = None

    transcript = list(state.get("transcript", []))
    if action == "keep":
        if state.get("decision") == "move_other_day":
            update_visit_record(visit_id, "pending_human")
            decision, reason = "human_keep", "Human kept visit pending to assign another day."
        else:
            update_visit_record(visit_id, "confirmed")
            update_schedule_status(visit_id, "confirmed")
            decision, reason = "human_keep", f"Human kept {state.get('scheduled_slot')} confirmed."
    elif action == "cancel":
        freed = free_schedule_place(visit_id)
        update_visit_record(visit_id, "cancelled")
        wait_note = _handle_freed_place(freed)
        decision, reason = "human_cancel", f"Human cancelled visit. {wait_note}"
    elif action == "move":
        candidates = get_free_places(visit_date, slot=requested_slot) if requested_slot else get_free_places(visit_date)
        if not candidates:
            nearest = nearest_free_slots(requested_slot or state["scheduled_slot"], get_free_places(visit_date))
            offer = ", ".join(nearest) if nearest else "none"
            decision, reason = "human_move_failed", f"Requested slot unavailable; free slots: {offer}."
        else:
            target = candidates[0]
            moved = move_visit_to_place(visit_id, target["technician_id"], visit_date, target["slot"], "rescheduled")
            if not moved["ok"]:
                offer = ", ".join(moved["free_slots"]) if moved["free_slots"] else "none"
                decision, reason = "human_move_conflict", f"DB conflict ({moved['constraint']}); free slots: {offer}."
            else:
                update_visit_record(visit_id, "rescheduled", scheduled_slot=target["slot"])
                wait_note = _handle_freed_place(moved["old_place"])
                decision, reason = (
                    "human_move",
                    f"Human moved visit to {target['slot']} with {target['technician']}. {wait_note}",
                )
    else:
        decision, reason = "human_invalid", f"Unknown human action '{action}'; visit kept held."

    print(f"[Human Handoff]: {decision} | {reason}")
    transcript.append({"role": "human", "text": f"{decision}: {reason}"})
    save_transcript(visit_id, run_id, transcript)
    save_decision_log(visit_id, run_id, decision, reason, True)
    return {
        "human_action": action,
        "decision": decision,
        "reason": reason,
        "transcript": transcript,
    }

