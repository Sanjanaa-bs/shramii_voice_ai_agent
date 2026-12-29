"""Calling agent (no LLM): menu prompt, keyword safety/DNC checks, 2 attempts."""

import re

from src.db import save_call_response, save_decision_log, save_transcript, set_do_not_call
from src.state import AgentState

MENU_PROMPT = "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule."
MAX_CALL_ATTEMPTS = 2

DANGER_MESSAGE = (
    "Please stop using the appliance immediately and switch off the power supply "
    "if it is safe to do so. I am escalating this urgently to a human agent."
)
DNC_MESSAGE = (
    "Understood. I will not call you again and have added you to our do-not-call list. "
    "A human agent will decide how to handle tomorrow's visit. Thank you."
)

# English, Hinglish, and Hindi keywords checked BEFORE any LLM call or wrong_key check.
DANGER_KEYWORDS = [
    "burning smell", "burning", "burnt", "smoke", "spark", "sparks", "sparking",
    "shock", "electric shock", "gas leak", "gas smell", "fire", "flame", "short circuit",
    "jalne ki badboo", "jalne ki smell", "jal raha", "jal rahi", "dhua", "dhuan",
    "chingari", "current lag", "jhatka", "gas ki badboo", "aag",
    "जलने की बदबू", "जल रहा", "जल रही", "धुआं", "धुआँ", "चिंगारी",
    "करंट", "झटका", "गैस लीक", "गैस की बदबू", "आग", "शॉर्ट सर्किट",
]

DNC_KEYWORDS = [
    "do not call", "don't call", "dont call", "stop calling", "never call",
    "no more calls", "remove my number", "unsubscribe", "do not disturb",
    "mat call karo", "call mat karo", "call mat karna", "dobara call mat",
    "dubara call mat", "phone mat karo", "phone mat karna", "call band karo",
    "मत कॉल करो", "कॉल मत करो", "कॉल मत करना", "दोबारा कॉल मत",
    "दुबारा कॉल मत", "फोन मत करो", "फोन मत करना", "कॉल बंद करो",
]

KEY_MAP = {
    "1": ("confirm", "Thank you for confirming tomorrow's visit. Let me collect a few quick details."),
    "2": ("cancel", "Understood. I will mark tomorrow's visit for cancellation."),
    "3": ("reschedule", "Sure, I can help reschedule tomorrow's visit. Let me take your preferred details."),
}


# Treat ASCII letters/digits/underscore and all Devanagari letters + vowel signs as word chars.
_WORD_CHAR = r"[A-Za-z0-9_\u0900-\u097F]"
_BENIGN_FIRE_PHRASES = re.compile(rf"(?<!{_WORD_CHAR})fire\s+station(?!{_WORD_CHAR})")


def check_danger_keywords(text: str) -> bool:
    """Match danger words/phrases as whole words in English, Hinglish, and Hindi."""
    lowered = _BENIGN_FIRE_PHRASES.sub(" ", (text or "").lower())
    return any(
        re.search(rf"(?<!{_WORD_CHAR}){re.escape(kw)}(?!{_WORD_CHAR})", lowered)
        for kw in DANGER_KEYWORDS
    )


def check_dnc_keywords(text: str) -> bool:
    lowered = (text or "").lower()
    return any(kw in lowered for kw in DNC_KEYWORDS)


def get_customer_reply(state: AgentState, prompt: str) -> tuple[str, int]:
    """Read the next reply from scripted_replies (tests) or keyboard input()."""
    scripted = state.get("scripted_replies")
    idx = state.get("reply_index", 0)
    if scripted is not None:
        reply = scripted[idx] if idx < len(scripted) else ""
        print(f"[Customer (scripted)]: {reply!r}")
        return reply, idx + 1

    try:
        reply = input(prompt)
    except EOFError:
        reply = ""
    return reply, idx + 1


def calling_agent_node(state: AgentState) -> dict:
    """Run the menu call with up to 2 attempts, saving every response to PostgreSQL."""
    visit_id = state["visit_id"]
    run_id = state["run_id"]
    transcript = list(state.get("transcript", []))
    reply_index = state.get("reply_index", 0)

    # Skip customers marked do_not_call
    if state.get("do_not_call"):
        msg = "Customer is marked do_not_call. Skipping outbound call."
        print(f"[Calling Agent]: {msg}")
        transcript.append({"role": "system", "text": msg})
        save_call_response(visit_id, 1, None, "skipped_dnc")
        save_transcript(visit_id, run_id, transcript)
        save_decision_log(visit_id, run_id, "skipped_dnc", "Customer opted out (do_not_call=true).", False)
        return {
            "call_attempts": 0,
            "call_choice": "skipped_dnc",
            "needs_human": False,
            "transcript": transcript,
            "reply_index": reply_index,
        }

    last_choice = "no_answer"
    attempts_used = 0

    for attempt in range(1, MAX_CALL_ATTEMPTS + 1):
        attempts_used = attempt
        print(f"\n[Calling Agent] (Attempt {attempt}/{MAX_CALL_ATTEMPTS}): {MENU_PROMPT}")
        transcript.append({"role": "agent", "text": MENU_PROMPT})

        temp_state = {**state, "reply_index": reply_index}
        raw_reply, reply_index = get_customer_reply(temp_state, "[Customer]: ")
        cleaned = (raw_reply or "").strip()
        transcript.append({"role": "customer", "text": cleaned if cleaned else "<no answer>"})

        # Safety and DNC checks MUST run before treating text as wrong_key
        if cleaned and check_danger_keywords(cleaned):
            print(f"[Calling Agent]: {DANGER_MESSAGE}")
            transcript.append({"role": "agent", "text": DANGER_MESSAGE})
            save_call_response(visit_id, attempt, cleaned, "text_reply")
            save_transcript(visit_id, run_id, transcript)
            return {
                "call_attempts": attempts_used,
                "call_choice": "urgent_safety",
                "safety_triggered": True,
                "needs_human": True,
                "transcript": transcript,
                "reply_index": reply_index,
            }

        if cleaned and check_dnc_keywords(cleaned):
            print(f"[Calling Agent]: {DNC_MESSAGE}")
            transcript.append({"role": "agent", "text": DNC_MESSAGE})
            set_do_not_call(state["customer_id"])
            save_call_response(visit_id, attempt, cleaned, "text_reply")
            save_transcript(visit_id, run_id, transcript)
            return {
                "call_attempts": attempts_used,
                "call_choice": "dnc_request",
                "dnc_requested": True,
                "do_not_call": True,
                "needs_human": True,
                "transcript": transcript,
                "reply_index": reply_index,
            }

        if cleaned in KEY_MAP:
            choice, reply_msg = KEY_MAP[cleaned]
            print(f"[Calling Agent]: {reply_msg}")
            transcript.append({"role": "agent", "text": reply_msg})
            save_call_response(visit_id, attempt, cleaned, choice)
            save_transcript(visit_id, run_id, transcript)
            return {
                "call_attempts": attempts_used,
                "call_choice": choice,
                "needs_human": False,
                "transcript": transcript,
                "reply_index": reply_index,
            }

        if cleaned == "":
            last_choice = "no_answer"
            save_call_response(visit_id, attempt, None, "no_answer")
            if attempt < MAX_CALL_ATTEMPTS:
                msg = "I did not hear a response. Let me try asking again."
            else:
                msg = "Still no response after 2 attempts. I am sending this to a human agent; your slot stays held."
        else:
            last_choice = "wrong_key"
            save_call_response(visit_id, attempt, cleaned, "wrong_key")
            if attempt < MAX_CALL_ATTEMPTS:
                msg = f"'{cleaned}' is not a valid option. Please try again."
            else:
                msg = "Still an invalid key after 2 attempts. Sending this visit to a human agent."

        print(f"[Calling Agent]: {msg}")
        transcript.append({"role": "agent", "text": msg})

    save_transcript(visit_id, run_id, transcript)
    return {
        "call_attempts": attempts_used,
        "call_choice": last_choice,
        "needs_human": True,
        "transcript": transcript,
        "reply_index": reply_index,
    }
