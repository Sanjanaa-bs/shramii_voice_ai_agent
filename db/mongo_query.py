"""Quick helper script to inspect MongoDB documents for the demo."""

import json
import sys
from pathlib import Path

# Allow running directly as: python db/mongo_query.py
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.db import get_mongo_db


def main() -> None:
    db = get_mongo_db()

    print("=== One saved document (from decision_logs, transcripts, or extractions) ===")
    sample = None
    for name in ("decision_logs", "extractions", "transcripts"):
        doc = db[name].find_one({}, {"_id": 0})
        if doc:
            sample = (name, doc)
            break

    if sample:
        print(f"Collection: {sample[0]}")
        print(json.dumps(sample[1], indent=2, default=str))
    else:
        print("No documents saved yet. Run the agent graph first.")

    print("\n=== All cases sent to a human (decision_logs.sent_to_human = true) ===")
    human_cases = list(
        db["decision_logs"].find({"sent_to_human": True}, {"_id": 0}).sort("timestamp", -1)
    )
    if human_cases:
        print(json.dumps(human_cases, indent=2, default=str))
    else:
        print("No human handoff cases found yet.")


if __name__ == "__main__":
    main()

