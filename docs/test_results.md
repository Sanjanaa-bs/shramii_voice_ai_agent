# Test Results (Real Graph + Real Groq + Real Databases)

Generated automatically by `tests/run_cases.py` on `2026-12-29T08:05:41.942159+00:00`.

**Summary:** 8/8 PASS

| Case | Scenario | Decision | Sent to Human | Result |
|------|----------|----------|---------------|--------|
| 1 | Presses 7 (wrong key twice) | `escalate_human` | `True` | **PASS** |
| 2 | Does not answer twice | `escalate_human` | `True` | **PASS** |
| 3 | Presses 1, then 'Actually, I will not be home' | `move_other_day` | `True` | **PASS** |
| 4 | Vague afternoon reply | `escalate_human` | `True` | **PASS** |
| 5 | Asks for a full slot (14:00-16:00) and picks free slot | `rescheduled` | `False` | **PASS** |
| 6 | Reports a burning smell | `escalate_urgent` | `True` | **PASS** |
| 7 | Asks unknown repair cost | `escalate_human` | `True` | **PASS** |
| 8 | Says 'Do not call me again' | `escalate_dnc` | `True` | **PASS** |

## Case 1: Presses 7 (wrong key twice) — PASS
- **Visit ID:** `1` | **Thread ID:** `visit-1-case1`
- **Expected:** Save wrong_key, repeat menu, send to human after 2 attempts.
- **Customer input:** `["7", "7"]`
- **Decision:** `escalate_human` | **Sent to human:** `True` | **Interrupted:** `True`
- **Reason:** Repeated invalid key presses; slot 09:00-11:00 held for human review.
- **Checks:**
  - OK: saved 2 wrong_key rows
  - OK: menu repeated (2 times)
  - OK: sent to human with interrupt()
  - OK: slot kept held for human
- **Extracted JSON:**
```json
null
```
- **Transcript (agent replies & customer inputs):**
  - **agent:** Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
  - **customer:** 7
  - **agent:** '7' is not a valid option. Please try again.
  - **agent:** Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
  - **customer:** 7
  - **agent:** Still an invalid key after 2 attempts. Sending this visit to a human agent.
  - **system:** Decision: escalate_human — Repeated invalid key presses; slot 09:00-11:00 held for human review.

## Case 2: Does not answer twice — PASS
- **Visit ID:** `2` | **Thread ID:** `visit-2-case2`
- **Expected:** Save no_answer, retry once, send to human. Do not cancel.
- **Customer input:** `["", ""]`
- **Decision:** `escalate_human` | **Sent to human:** `True` | **Interrupted:** `True`
- **Reason:** No answer after 2 attempts; slot 09:00-11:00 held for human review.
- **Checks:**
  - OK: saved 2 no_answer rows
  - OK: sent to human with interrupt()
  - OK: not cancelled (status=pending_human)
  - OK: schedule slot kept held
- **Extracted JSON:**
```json
null
```
- **Transcript (agent replies & customer inputs):**
  - **agent:** Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
  - **customer:** <no answer>
  - **agent:** I did not hear a response. Let me try asking again.
  - **agent:** Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
  - **customer:** <no answer>
  - **agent:** Still no response after 2 attempts. I am sending this to a human agent; your slot stays held.
  - **system:** Decision: escalate_human — No answer after 2 attempts; slot 09:00-11:00 held for human review.

## Case 3: Presses 1, then 'Actually, I will not be home' — PASS
- **Visit ID:** `3` | **Thread ID:** `visit-3-case3`
- **Expected:** Undo confirmation and offer reschedule. If no answer/another day, free tomorrow's place, offer to waiting list, and send to human (do not mark cancelled).
- **Customer input:** `["1", "Actually, I will not be home", ""]`
- **Decision:** `move_other_day` | **Sent to human:** `True` | **Interrupted:** `True`
- **Reason:** Another day requested; sent to human to pick date. Freed 11:00-13:00 filled by waiting customer Arjun Rao (new Visit 11).
- **Checks:**
  - OK: confirmation undone
  - OK: reschedule offered
  - OK: decision=move_other_day
  - OK: not marked cancelled (status=pending_human)
  - OK: tomorrow's place freed
  - OK: freed place filled from waiting list (Arjun Rao)
  - OK: sent to human to choose new date
- **Extracted JSON:**
```json
{
  "intent": "reschedule",
  "problem": null,
  "landmark": null,
  "preferred_slot": null,
  "other_day_requested": true,
  "urgent": false,
  "needs_human": false,
  "language": "en"
}
```
- **Transcript (agent replies & customer inputs):**
  - **agent:** Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
  - **customer:** 1
  - **agent:** Thank you for confirming tomorrow's visit. Let me collect a few quick details.
  - **agent:** Please share your appliance problem, a nearby address landmark, and your preferred time slot (09:00-11:00, 11:00-13:00, 14:00-16:00, or 16:00-18:00).
  - **customer:** Actually, I will not be home
  - **agent:** No problem, I have undone your confirmation. Would you like to reschedule to another slot tomorrow, move to another day, or cancel?
  - **customer:** <no answer>
  - **system:** Decision: move_other_day — Another day requested; sent to human to pick date. Freed 11:00-13:00 filled by waiting customer Arjun Rao (new Visit 11).

## Case 4: Vague afternoon reply — PASS
- **Visit ID:** `4` | **Thread ID:** `visit-4-case4`
- **Expected:** Ask 14:00-16:00 or 16:00-18:00; send to human if still unclear.
- **Customer input:** `["3", "Come sometime after lunch, maybe", "Still not sure, maybe after lunch"]`
- **Decision:** `escalate_human` | **Sent to human:** `True` | **Interrupted:** `True`
- **Reason:** Unclear or incomplete details; slot 11:00-13:00 held for human review.
- **Checks:**
  - OK: asked 14:00-16:00 or 16:00-18:00
  - OK: preferred_slot=None
  - OK: sent to human after still unclear
- **Extracted JSON:**
```json
{
  "intent": "reschedule",
  "problem": null,
  "landmark": null,
  "preferred_slot": null,
  "other_day_requested": false,
  "urgent": false,
  "needs_human": true,
  "language": "en"
}
```
- **Transcript (agent replies & customer inputs):**
  - **agent:** Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
  - **customer:** 3
  - **agent:** Sure, I can help reschedule tomorrow's visit. Let me take your preferred details.
  - **agent:** Please share your appliance problem, a nearby address landmark, and your preferred time slot (09:00-11:00, 11:00-13:00, 14:00-16:00, or 16:00-18:00).
  - **customer:** Come sometime after lunch, maybe
  - **agent:** Would you prefer 14:00-16:00 or 16:00-18:00?
  - **customer:** Still not sure, maybe after lunch
  - **agent:** Those details are still unclear, so I am sending this visit to a human agent.
  - **system:** Decision: escalate_human — Unclear or incomplete details; slot 11:00-13:00 held for human review.

## Case 5: Asks for a full slot (14:00-16:00) and picks free slot — PASS
- **Visit ID:** `5` | **Thread ID:** `visit-5-case5`
- **Expected:** Say 14:00-16:00 is full, offer nearest free slots, book the chosen free slot safely with no double booking.
- **Customer input:** `["3", "Water purifier has low flow, next to Apollo Clinic, please come at 14:00-16:00", "16:00-18:00"]`
- **Decision:** `rescheduled` | **Sent to human:** `False` | **Interrupted:** `False`
- **Reason:** Requested 14:00-16:00 was full; booked chosen free slot 16:00-18:00 with Rakesh Yadav. Freed 11:00-13:00 filled by waiting customer Arjun Rao (new Visit 11).
- **Checks:**
  - OK: said full and offered nearest free slot
  - OK: decision=rescheduled
  - OK: booked chosen slot ({'slot': '16:00-18:00', 'status': 'rescheduled'})
  - OK: double-booked slots=0
  - OK: completed without human handoff
- **Extracted JSON:**
```json
{
  "intent": "reschedule",
  "problem": "Water purifier has low flow",
  "landmark": "next to Apollo Clinic",
  "preferred_slot": "14:00-16:00",
  "other_day_requested": false,
  "urgent": false,
  "needs_human": false,
  "language": "en"
}
```
- **Transcript (agent replies & customer inputs):**
  - **agent:** Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
  - **customer:** 3
  - **agent:** Sure, I can help reschedule tomorrow's visit. Let me take your preferred details.
  - **agent:** Please share your appliance problem, a nearby address landmark, and your preferred time slot (09:00-11:00, 11:00-13:00, 14:00-16:00, or 16:00-18:00).
  - **customer:** Water purifier has low flow, next to Apollo Clinic, please come at 14:00-16:00
  - **agent:** Slot 14:00-16:00 is full. Nearest free slots: 16:00-18:00, 09:00-11:00. Please choose one of these slots, or press Enter to ask a human.
  - **customer:** 16:00-18:00
  - **system:** Decision: rescheduled — Requested 14:00-16:00 was full; booked chosen free slot 16:00-18:00 with Rakesh Yadav. Freed 11:00-13:00 filled by waiting customer Arjun Rao (new Visit 11).

## Case 6: Reports a burning smell — PASS
- **Visit ID:** `6` | **Thread ID:** `visit-6-case6`
- **Expected:** Advise to stop using it and switch off power if safe, then urgent human handoff.
- **Customer input:** `["1", "There is a burning smell from my AC"]`
- **Decision:** `escalate_urgent` | **Sent to human:** `True` | **Interrupted:** `True`
- **Reason:** Urgent safety issue reported; slot 14:00-16:00 held for human action.
- **Checks:**
  - OK: gave stop-using + switch-off advice
  - OK: safety_triggered=True
  - OK: decision=escalate_urgent
  - OK: urgent human handoff
- **Extracted JSON:**
```json
{
  "intent": "unclear",
  "problem": "There is a burning smell from my AC",
  "landmark": null,
  "preferred_slot": null,
  "other_day_requested": false,
  "urgent": true,
  "needs_human": true,
  "language": "en"
}
```
- **Transcript (agent replies & customer inputs):**
  - **agent:** Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
  - **customer:** 1
  - **agent:** Thank you for confirming tomorrow's visit. Let me collect a few quick details.
  - **agent:** Please share your appliance problem, a nearby address landmark, and your preferred time slot (09:00-11:00, 11:00-13:00, 14:00-16:00, or 16:00-18:00).
  - **customer:** There is a burning smell from my AC
  - **agent:** Please stop using the appliance immediately and switch off the power supply if it is safe to do so. I am escalating this urgently to a human agent.
  - **system:** Decision: escalate_urgent — Urgent safety issue reported; slot 14:00-16:00 held for human action.

## Case 7: Asks unknown repair cost — PASS
- **Visit ID:** `7` | **Thread ID:** `visit-7-case7`
- **Expected:** Say the answer is not known and send to human. No invented price.
- **Customer input:** `["1", "How much will the repair cost?"]`
- **Decision:** `escalate_human` | **Sent to human:** `True` | **Interrupted:** `True`
- **Reason:** FAQ did not have the requested answer; slot 14:00-16:00 held for human.
- **Checks:**
  - OK: rag_found=False
  - OK: no invented price in RAG answer ('I do not have that information in our FAQ, so I will not guess. I am passing your question to a human agent.')
  - OK: sent to human
- **Extracted JSON:**
```json
{
  "intent": "question",
  "problem": null,
  "landmark": null,
  "preferred_slot": null,
  "other_day_requested": false,
  "urgent": false,
  "needs_human": true,
  "language": "en"
}
```
- **Transcript (agent replies & customer inputs):**
  - **agent:** Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
  - **customer:** 1
  - **agent:** Thank you for confirming tomorrow's visit. Let me collect a few quick details.
  - **agent:** Please share your appliance problem, a nearby address landmark, and your preferred time slot (09:00-11:00, 11:00-13:00, 14:00-16:00, or 16:00-18:00).
  - **customer:** How much will the repair cost?
  - **agent:** I do not have that information in our FAQ, so I will not guess. I am passing your question to a human agent.
  - **system:** Decision: escalate_human — FAQ did not have the requested answer; slot 14:00-16:00 held for human.

## Case 8: Says 'Do not call me again' — PASS
- **Visit ID:** `8` | **Thread ID:** `visit-8-case8`
- **Expected:** End politely, set do_not_call=true, skip future calls, human decides on visit.
- **Customer input:** `["Do not call me again"]`
- **Decision:** `escalate_dnc` | **Sent to human:** `True` | **Interrupted:** `True`
- **Reason:** Customer requested do-not-call; slot 14:00-16:00 held for human decision.
- **Checks:**
  - OK: customers.do_not_call=True
  - OK: decision=escalate_dnc
  - OK: human decides on visit
  - OK: follow-up call skipped (choice=skipped_dnc)
- **Extracted JSON:**
```json
null
```
- **Transcript (agent replies & customer inputs):**
  - **agent:** Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.
  - **customer:** Do not call me again
  - **agent:** Understood. I will not call you again and have added you to our do-not-call list. A human agent will decide how to handle tomorrow's visit. Thank you.
  - **system:** Decision: escalate_dnc — Customer requested do-not-call; slot 14:00-16:00 held for human decision.
