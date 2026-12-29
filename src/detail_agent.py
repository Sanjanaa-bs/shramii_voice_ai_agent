"""Detail agent (LLM): safety/DNC check first, Hindi/English/Hinglish JSON extraction."""

import os
from typing import Literal, Optional

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq
from pydantic import BaseModel, Field

from src.calling_agent import (
    DANGER_MESSAGE,
    DNC_MESSAGE,
    check_danger_keywords,
    check_dnc_keywords,
    get_customer_reply,
)
from src.db import save_extraction, save_transcript, set_do_not_call
from src.rag import answer_question
from src.state import AgentState

load_dotenv()

SlotLiteral = Literal["09:00-11:00", "11:00-13:00", "14:00-16:00", "16:00-18:00"]

ASK_DETAILS_PROMPT = (
    "Please share your appliance problem, a nearby address landmark, "
    "and your preferred time slot (09:00-11:00, 11:00-13:00, 14:00-16:00, or 16:00-18:00)."
)

EXTRACTION_SYSTEM_PROMPT = (
    "Extract structured visit details from the customer's reply (Hindi, English, or Hinglish). "
    "Use null for any unknown or vague field—never guess. "
    "Only set preferred_slot when an exact slot is clear: 09:00-11:00, 11:00-13:00, 14:00-16:00, or 16:00-18:00. "
    "Phrases like 'after lunch' or 'afternoon' or 'sometime later' are vague, so preferred_slot MUST be null. "
    "If the customer says they will not be home, set intent='cancel' (latest statement overrides an earlier menu press). "
    "If the customer asks a question (e.g. cost, fee, hours, policy), set intent='question'. "
    "Set other_day_requested=true if they ask for another day besides tomorrow. "
    "Set urgent=true only for real safety danger (burning smell, smoke, sparks, shock, gas leak)."
)

VAGUE_AFTERNOON_TERMS = [
    "after lunch", "afternoon", "lunch ke baad", "dopahar", "shaam", "evening", "sometime", "maybe",
    "दोपहर", "शाम", "लंच के बाद",
]


class VisitDetails(BaseModel):
    intent: Literal["confirm", "cancel", "reschedule", "question", "unclear"] = Field(
        description="Customer's latest clear intent."
    )
    problem: Optional[str] = Field(
        default=None, description="Appliance problem stated by customer, or null."
    )
    landmark: Optional[str] = Field(
        default=None, description="Nearby address landmark stated by customer, or null."
    )
    preferred_slot: Optional[SlotLiteral] = Field(
        default=None,
        description="Exact slot (09:00-11:00, 11:00-13:00, 14:00-16:00, 16:00-18:00) or null if vague/missing.",
    )
    other_day_requested: bool = Field(
        default=False, description="True if customer requests a day other than tomorrow."
    )
    urgent: bool = Field(default=False, description="True if safety danger is reported.")
    needs_human: bool = Field(
        default=False, description="True if request cannot be resolved automatically."
    )
    language: Literal["hi", "en", "mixed"] = Field(
        default="en", description="Detected language: hi, en, or mixed (Hinglish)."
    )


def get_structured_llm():
    """Return a ChatGroq runnable bound to the VisitDetails Pydantic schema."""
    model_name = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
    llm = ChatGroq(model=model_name, temperature=0, max_retries=0)
    return llm.with_structured_output(VisitDetails)


def _extract_with_retry(text: str, call_choice: str | None, extractor=None) -> tuple[dict | None, str | None]:
    """Call the structured LLM once, retry once on failure or invalid output."""
    messages = [
        SystemMessage(content=EXTRACTION_SYSTEM_PROMPT),
        HumanMessage(
            content=f"Earlier menu choice: {call_choice}\nCustomer reply: {text}"
        ),
    ]
    last_error = None
    for _ in range(2):
        try:
            runner = extractor if extractor is not None else get_structured_llm()
            raw = runner.invoke(messages)
            if isinstance(raw, VisitDetails):
                return raw.model_dump(), None
            if isinstance(raw, dict):
                return VisitDetails.model_validate(raw).model_dump(), None
            raise ValueError(f"Unexpected output type: {type(raw).__name__}")
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
    return None, last_error


def _needs_followup(extracted: dict, raw_text: str) -> str | None:
    """Return a single follow-up question if details are vague or missing, else None."""
    intent = extracted["intent"]
    if intent in ("cancel", "question") or extracted.get("other_day_requested") or extracted.get("urgent"):
        return None

    lowered = raw_text.lower()
    if extracted["preferred_slot"] is None and any(t in lowered for t in VAGUE_AFTERNOON_TERMS):
        return "Would you prefer 14:00-16:00 or 16:00-18:00?"

    if intent == "unclear":
        return "Sorry, I didn't catch that clearly. Would you prefer 14:00-16:00 or 16:00-18:00, and what is the problem and landmark?"

    missing = []
    if not extracted["problem"]:
        missing.append("appliance problem")
    if not extracted["landmark"]:
        missing.append("address landmark")
    if not extracted["preferred_slot"]:
        missing.append("preferred slot (09:00-11:00, 11:00-13:00, 14:00-16:00, or 16:00-18:00)")

    if missing:
        return f"Could you please share the {', '.join(missing)}?"
    return None


def _merge_details(prev: dict | None, new: dict) -> dict:
    """Keep previously collected non-null fields while letting latest intent win."""
    if not prev:
        return new
    merged = dict(prev)
    merged["intent"] = new["intent"] if new["intent"] != "unclear" else prev["intent"]
    for field in ("problem", "landmark", "preferred_slot"):
        if new.get(field) is not None:
            merged[field] = new[field]
    merged["other_day_requested"] = prev.get("other_day_requested", False) or new.get("other_day_requested", False)
    merged["urgent"] = prev.get("urgent", False) or new.get("urgent", False)
    merged["needs_human"] = new.get("needs_human", False)
    merged["language"] = new.get("language", prev.get("language", "en"))
    return merged


def detail_agent_node(state: AgentState, extractor=None, rag_llm=None) -> dict:
    """Collect and extract visit details with safety checks, 1 follow-up, and RAG."""
    visit_id = state["visit_id"]
    run_id = state["run_id"]
    transcript = list(state.get("transcript", []))
    reply_index = state.get("reply_index", 0)
    call_choice = state.get("call_choice")

    merged: dict | None = None
    prompt_text = ASK_DETAILS_PROMPT
    attempts_used = 0
    rag_answer = None
    rag_found = None

    for attempt in range(1, 3):  # Initial ask + at most 1 follow-up
        attempts_used = attempt
        print(f"[Detail Agent]: {prompt_text}")
        transcript.append({"role": "agent", "text": prompt_text})

        temp_state = {**state, "reply_index": reply_index}
        raw_reply, reply_index = get_customer_reply(temp_state, "[Customer]: ")
        cleaned = (raw_reply or "").strip()
        transcript.append({"role": "customer", "text": cleaned if cleaned else "<no answer>"})

        # Keyword checks ALWAYS run BEFORE any LLM call
        if check_danger_keywords(cleaned):
            print(f"[Detail Agent]: {DANGER_MESSAGE}")
            transcript.append({"role": "agent", "text": DANGER_MESSAGE})
            danger_json = {
                "intent": "unclear",
                "problem": cleaned or None,
                "landmark": None,
                "preferred_slot": None,
                "other_day_requested": False,
                "urgent": True,
                "needs_human": True,
                "language": "mixed" if any("\u0900" <= ch <= "\u097f" for ch in cleaned) else "en",
            }
            save_extraction(visit_id, run_id, cleaned, danger_json, attempt)
            save_transcript(visit_id, run_id, transcript)
            return {
                "extracted": danger_json,
                "detail_attempts": attempts_used,
                "safety_triggered": True,
                "needs_human": True,
                "transcript": transcript,
                "reply_index": reply_index,
            }

        if check_dnc_keywords(cleaned):
            print(f"[Detail Agent]: {DNC_MESSAGE}")
            transcript.append({"role": "agent", "text": DNC_MESSAGE})
            set_do_not_call(state["customer_id"])
            dnc_json = {
                "intent": "cancel",
                "problem": None,
                "landmark": None,
                "preferred_slot": None,
                "other_day_requested": False,
                "urgent": False,
                "needs_human": True,
                "language": "mixed" if any("\u0900" <= ch <= "\u097f" for ch in cleaned) else "en",
            }
            save_extraction(visit_id, run_id, cleaned, dnc_json, attempt)
            save_transcript(visit_id, run_id, transcript)
            return {
                "extracted": dnc_json,
                "detail_attempts": attempts_used,
                "dnc_requested": True,
                "do_not_call": True,
                "needs_human": True,
                "transcript": transcript,
                "reply_index": reply_index,
            }

        if not cleaned:
            save_extraction(visit_id, run_id, "", None, attempt, error="empty reply")
            if attempt < 2:
                prompt_text = "I didn't hear anything. Please share your problem, landmark, and preferred slot."
                continue
            handoff_msg = "I still did not receive the details. Sending this visit to a human agent."
            print(f"[Detail Agent]: {handoff_msg}")
            transcript.append({"role": "agent", "text": handoff_msg})
            save_transcript(visit_id, run_id, transcript)
            return {
                "extracted": merged,
                "detail_attempts": attempts_used,
                "needs_human": True,
                "transcript": transcript,
                "reply_index": reply_index,
            }

        # Structured LLM extraction (with 1 automatic retry)
        extracted, err = _extract_with_retry(cleaned, call_choice, extractor=extractor)
        save_extraction(visit_id, run_id, cleaned, extracted, attempt, error=err)

        if extracted is None:
            handoff_msg = "I had trouble understanding your reply automatically. Sending this visit to a human agent."
            print(f"[Detail Agent]: {handoff_msg}")
            transcript.append({"role": "agent", "text": handoff_msg})
            save_transcript(visit_id, run_id, transcript)
            return {
                "extracted": merged,
                "detail_attempts": attempts_used,
                "needs_human": True,
                "transcript": transcript,
                "reply_index": reply_index,
            }

        merged = _merge_details(merged, extracted)

        # Latest clear statement overrides earlier menu press (Case 3)
        if call_choice == "confirm" and merged["intent"] == "cancel":
            override_msg = (
                "No problem, I have undone your confirmation. "
                "Would you like to reschedule to another slot tomorrow, move to another day, or cancel?"
            )
            print(f"[Detail Agent]: {override_msg}")
            transcript.append({"role": "agent", "text": override_msg})

            temp_state = {**state, "reply_index": reply_index}
            follow_raw, reply_index = get_customer_reply(temp_state, "[Customer]: ")
            follow_clean = (follow_raw or "").strip()
            transcript.append({"role": "customer", "text": follow_clean if follow_clean else "<no answer>"})

            if not follow_clean:
                # No answer after undoing confirmation -> free tomorrow's slot, send to human (do NOT cancel)
                merged["intent"] = "reschedule"
                merged["other_day_requested"] = True
                merged["needs_human"] = False
            else:
                follow_ext, follow_err = _extract_with_retry(follow_clean, "reschedule", extractor=extractor)
                save_extraction(visit_id, run_id, follow_clean, follow_ext, attempt + 1, error=follow_err)
                if follow_ext and follow_ext.get("intent") == "cancel" and "cancel" in follow_clean.lower():
                    merged["intent"] = "cancel"
                    merged["other_day_requested"] = False
                    merged["needs_human"] = False
                elif follow_ext and follow_ext.get("preferred_slot") and not follow_ext.get("other_day_requested"):
                    merged = _merge_details(merged, follow_ext)
                    merged["intent"] = "reschedule"
                    merged["needs_human"] = False
                else:
                    # Customer wants another day or was unclear -> free slot, waitlist, human picks date
                    if follow_ext:
                        merged = _merge_details(merged, follow_ext)
                    merged["intent"] = "reschedule"
                    merged["other_day_requested"] = True
                    merged["needs_human"] = False

            save_transcript(visit_id, run_id, transcript)
            return {
                "extracted": merged,
                "detail_attempts": attempts_used + 1,
                "needs_human": False,
                "transcript": transcript,
                "reply_index": reply_index,
            }

        # Handle FAQ questions strictly through RAG (Case 7)
        if merged["intent"] == "question":
            rag_res = answer_question(cleaned, llm=rag_llm)
            rag_answer = rag_res["answer"]
            rag_found = rag_res["found"]
            print(f"[RAG]: {rag_answer}")
            transcript.append({"role": "agent", "text": rag_answer})
            if not rag_found:
                merged["needs_human"] = True
                save_transcript(visit_id, run_id, transcript)
                return {
                    "extracted": merged,
                    "detail_attempts": attempts_used,
                    "rag_answer": rag_answer,
                    "rag_found": False,
                    "needs_human": True,
                    "transcript": transcript,
                    "reply_index": reply_index,
                }
            # FAQ answered cleanly; ask once more if details are still pending
            if attempt < 2:
                prompt_text = "Hope that helps! " + ASK_DETAILS_PROMPT
                continue
            save_transcript(visit_id, run_id, transcript)
            return {
                "extracted": merged,
                "detail_attempts": attempts_used,
                "rag_answer": rag_answer,
                "rag_found": True,
                "needs_human": True,
                "transcript": transcript,
                "reply_index": reply_index,
            }

        followup = _needs_followup(merged, cleaned)
        if followup and attempt < 2:
            prompt_text = followup
            continue

        if followup and attempt == 2:
            merged["needs_human"] = True
            handoff_msg = "Those details are still unclear, so I am sending this visit to a human agent."
            print(f"[Detail Agent]: {handoff_msg}")
            transcript.append({"role": "agent", "text": handoff_msg})
        break

    save_transcript(visit_id, run_id, transcript)
    return {
        "extracted": merged,
        "detail_attempts": attempts_used,
        "safety_triggered": bool(merged and merged.get("urgent")),
        "rag_answer": rag_answer,
        "rag_found": rag_found,
        "needs_human": bool(merged and (merged.get("needs_human") or merged.get("urgent"))),
        "transcript": transcript,
        "reply_index": reply_index,
    }

