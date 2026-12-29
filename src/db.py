"""PostgreSQL and MongoDB connection and simple data helpers."""

import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg
from dotenv import load_dotenv
from psycopg import errors
from psycopg.rows import dict_row
from pymongo import MongoClient

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

SLOTS = ["09:00-11:00", "11:00-13:00", "14:00-16:00", "16:00-18:00"]
IST = ZoneInfo("Asia/Kolkata")


def get_tomorrow() -> date:
    """Return tomorrow's date computed dynamically in Asia/Kolkata."""
    return datetime.now(IST).date() + timedelta(days=1)


def get_pg_dsn() -> str:
    user = os.getenv("POSTGRES_USER", "shramii")
    password = os.getenv("POSTGRES_PASSWORD", "shramii_dev")
    host = os.getenv("POSTGRES_HOST", "localhost")
    # Docker binds 127.0.0.1:5432; using IPv4 skips Windows' ~2s IPv6 ::1 fallback delay.
    if host == "localhost":
        host = "127.0.0.1"
    port = os.getenv("POSTGRES_PORT", "5432")
    dbname = os.getenv("POSTGRES_DB", "shramii_voice")
    return f"postgresql://{user}:{password}@{host}:{port}/{dbname}"


def get_pg_conn() -> psycopg.Connection:
    return psycopg.connect(
        get_pg_dsn(),
        row_factory=dict_row,
        options="-c lock_timeout=5000",
    )


def get_mongo_db():
    uri = os.getenv("MONGO_URI", "mongodb://localhost:27018")
    db_name = os.getenv("MONGO_DB", "shramii_voice")
    client = MongoClient(uri, serverSelectionTimeoutMS=3000)
    return client[db_name]


def reset_mock_data(clear_mongo: bool = False) -> None:
    """Reset PostgreSQL to the initial 10 visits + 4 waiting customers."""
    seed_sql = (ROOT_DIR / "db" / "seed.sql").read_text(encoding="utf-8")
    with get_pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(seed_sql)
        conn.commit()

    if clear_mongo:
        mongo = get_mongo_db()
        for col in ("transcripts", "extractions", "decision_logs"):
            mongo[col].delete_many({})


def get_tomorrow_schedule(visit_date: date | None = None) -> list[dict]:
    """Return tomorrow's booked schedule ordered by technician and slot."""
    target_date = visit_date or get_tomorrow()
    sql = """
        SELECT
            t.technician_id,
            t.name AS technician,
            s.visit_date,
            s.slot,
            s.visit_id,
            c.name AS customer,
            v.appliance,
            v.status AS visit_status,
            s.status AS schedule_status
        FROM schedule s
        JOIN technicians t ON t.technician_id = s.technician_id
        JOIN visits v ON v.visit_id = s.visit_id
        JOIN customers c ON c.customer_id = v.customer_id
        WHERE s.visit_date = %s
        ORDER BY t.name, s.slot
    """
    with get_pg_conn() as conn:
        return conn.execute(sql, (target_date,)).fetchall()


def get_free_places(visit_date: date | None = None, slot: str | None = None) -> list[dict]:
    """Return unbooked (technician, slot) pairs for tomorrow."""
    target_date = visit_date or get_tomorrow()
    with get_pg_conn() as conn:
        techs = conn.execute(
            "SELECT technician_id, name FROM technicians WHERE active = TRUE ORDER BY technician_id"
        ).fetchall()
        booked = conn.execute(
            "SELECT technician_id, slot FROM schedule WHERE visit_date = %s",
            (target_date,),
        ).fetchall()

    taken = {(row["technician_id"], row["slot"]) for row in booked}
    slot_list = [slot] if slot else SLOTS
    free = []
    for s in slot_list:
        for tech in techs:
            if (tech["technician_id"], s) not in taken:
                free.append({
                    "technician_id": tech["technician_id"],
                    "technician": tech["name"],
                    "slot": s,
                })
    return free


def book_schedule_slot(
    visit_id: int,
    technician_id: int,
    visit_date: date,
    slot: str,
    status: str = "confirmed",
) -> dict:
    """Insert a schedule row, catching double-booking conflicts cleanly."""
    sql = """
        INSERT INTO schedule (visit_id, technician_id, visit_date, slot, status)
        VALUES (%s, %s, %s, %s, %s)
        RETURNING schedule_id
    """
    try:
        with get_pg_conn() as conn:
            row = conn.execute(sql, (visit_id, technician_id, visit_date, slot, status)).fetchone()
            conn.commit()
        return {"ok": True, "schedule_id": row["schedule_id"]}
    except errors.UniqueViolation as exc:
        free_slots = sorted({p["slot"] for p in get_free_places(visit_date)})
        return {
            "ok": False,
            "error": "conflict",
            "message": str(exc.diag.constraint_name or "unique constraint violation"),
            "free_slots": free_slots,
        }


def get_visit_details(visit_id: int) -> dict | None:
    """Fetch a visit along with customer and currently held technician info."""
    sql = """
        SELECT
            v.visit_id,
            v.customer_id,
            v.visit_date,
            v.scheduled_slot,
            v.appliance,
            v.problem,
            v.landmark,
            v.status AS visit_status,
            c.name AS customer_name,
            c.phone,
            c.address,
            c.preferred_language,
            c.do_not_call,
            s.technician_id,
            t.name AS technician_name
        FROM visits v
        JOIN customers c ON c.customer_id = v.customer_id
        LEFT JOIN schedule s ON s.visit_id = v.visit_id
        LEFT JOIN technicians t ON t.technician_id = s.technician_id
        WHERE v.visit_id = %s
    """
    with get_pg_conn() as conn:
        return conn.execute(sql, (visit_id,)).fetchone()


def save_call_response(
    visit_id: int,
    attempt_number: int,
    raw_input: str | None,
    response_type: str,
) -> None:
    """Save every calling-agent attempt (including no_answer and wrong_key)."""
    sql = """
        INSERT INTO call_responses (visit_id, attempt_number, raw_input, response_type)
        VALUES (%s, %s, %s, %s)
    """
    with get_pg_conn() as conn:
        conn.execute(sql, (visit_id, attempt_number, raw_input, response_type))
        conn.commit()


def set_do_not_call(customer_id: int) -> None:
    """Mark a customer as do_not_call = true so future calls are skipped."""
    with get_pg_conn() as conn:
        conn.execute(
            "UPDATE customers SET do_not_call = TRUE WHERE customer_id = %s",
            (customer_id,),
        )
        conn.commit()


def save_extraction(
    visit_id: int,
    run_id: str,
    raw_text: str,
    extracted: dict | None,
    attempt_number: int,
    error: str | None = None,
) -> None:
    """Store a detail-agent JSON extraction document in MongoDB."""
    db = get_mongo_db()
    db["extractions"].insert_one({
        "visit_id": visit_id,
        "run_id": run_id,
        "attempt_number": attempt_number,
        "raw_text": raw_text,
        "extracted": extracted,
        "error": error,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })


def save_transcript(visit_id: int, run_id: str, transcript: list[dict]) -> None:
    """Upsert a call transcript document in MongoDB."""
    db = get_mongo_db()
    db["transcripts"].update_one(
        {"visit_id": visit_id, "run_id": run_id},
        {
            "$set": {
                "visit_id": visit_id,
                "run_id": run_id,
                "messages": transcript,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        },
        upsert=True,
    )


def update_visit_record(
    visit_id: int,
    status: str,
    problem: str | None = None,
    landmark: str | None = None,
    scheduled_slot: str | None = None,
) -> None:
    """Update visit status and any newly collected non-null details."""
    updates = ["status = %s"]
    params: list = [status]
    if problem:
        updates.append("problem = %s")
        params.append(problem)
    if landmark:
        updates.append("landmark = %s")
        params.append(landmark)
    if scheduled_slot:
        updates.append("scheduled_slot = %s")
        params.append(scheduled_slot)
    params.append(visit_id)
    with get_pg_conn() as conn:
        conn.execute(f"UPDATE visits SET {', '.join(updates)} WHERE visit_id = %s", params)
        conn.commit()


def update_schedule_status(visit_id: int, status: str) -> None:
    """Update the status of a held schedule row."""
    with get_pg_conn() as conn:
        conn.execute(
            "UPDATE schedule SET status = %s, updated_at = NOW() WHERE visit_id = %s",
            (status, visit_id),
        )
        conn.commit()


def free_schedule_place(visit_id: int) -> dict | None:
    """Delete a visit's schedule row so the technician slot can be reused."""
    sql = """
        DELETE FROM schedule
        WHERE visit_id = %s
        RETURNING technician_id, visit_date, slot
    """
    with get_pg_conn() as conn:
        freed = conn.execute(sql, (visit_id,)).fetchone()
        conn.commit()
    return freed


def move_visit_to_place(
    visit_id: int,
    technician_id: int,
    visit_date: date,
    slot: str,
    status: str = "rescheduled",
) -> dict:
    """Move an existing schedule row (or insert one) while blocking double booking."""
    try:
        with get_pg_conn() as conn:
            existing = conn.execute(
                "SELECT technician_id, visit_date, slot FROM schedule WHERE visit_id = %s",
                (visit_id,),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE schedule
                    SET technician_id = %s, visit_date = %s, slot = %s, status = %s, updated_at = NOW()
                    WHERE visit_id = %s
                    """,
                    (technician_id, visit_date, slot, status, visit_id),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO schedule (visit_id, technician_id, visit_date, slot, status)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (visit_id, technician_id, visit_date, slot, status),
                )
            conn.commit()
        return {"ok": True, "old_place": existing}
    except errors.UniqueViolation as exc:
        free_slots = sorted({p["slot"] for p in get_free_places(visit_date)})
        return {
            "ok": False,
            "error": "conflict",
            "constraint": str(exc.diag.constraint_name or "unique constraint violation"),
            "free_slots": free_slots,
        }


def promote_waiting_customer(technician_id: int, visit_date: date, slot: str) -> dict | None:
    """Give a freed place to the first waiting customer whose preferred_slot matches."""
    with get_pg_conn() as conn:
        waiter = conn.execute(
            """
            SELECT w.waiting_id, w.customer_id, c.name AS customer_name, w.appliance, w.problem
            FROM waiting_list w
            JOIN customers c ON c.customer_id = w.customer_id
            WHERE w.status = 'waiting' AND w.preferred_slot = %s
            ORDER BY w.waiting_id ASC
            LIMIT 1
            """,
            (slot,),
        ).fetchone()
        if not waiter:
            return None

        new_visit = conn.execute(
            """
            INSERT INTO visits (customer_id, visit_date, scheduled_slot, appliance, problem, status)
            VALUES (%s, %s, %s, %s, %s, 'confirmed')
            RETURNING visit_id
            """,
            (waiter["customer_id"], visit_date, slot, waiter["appliance"], waiter["problem"]),
        ).fetchone()

        try:
            conn.execute(
                """
                INSERT INTO schedule (visit_id, technician_id, visit_date, slot, status)
                VALUES (%s, %s, %s, %s, 'promoted')
                """,
                (new_visit["visit_id"], technician_id, visit_date, slot),
            )
        except errors.UniqueViolation:
            conn.rollback()
            return None

        conn.execute(
            """
            UPDATE waiting_list
            SET status = 'assigned', assigned_visit_id = %s
            WHERE waiting_id = %s
            """,
            (new_visit["visit_id"], waiter["waiting_id"]),
        )
        conn.commit()

    return {
        "waiting_id": waiter["waiting_id"],
        "customer_name": waiter["customer_name"],
        "visit_id": new_visit["visit_id"],
        "technician_id": technician_id,
        "slot": slot,
    }


def save_decision_log(
    visit_id: int,
    run_id: str,
    decision: str,
    reason: str,
    sent_to_human: bool,
) -> None:
    """Store a decision log entry in MongoDB."""
    db = get_mongo_db()
    db["decision_logs"].insert_one({
        "visit_id": visit_id,
        "run_id": run_id,
        "decision": decision,
        "reason": reason,
        "sent_to_human": sent_to_human,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })


def _smoke_check() -> None:
    tomorrow = get_tomorrow()
    schedule = get_tomorrow_schedule(tomorrow)
    free = get_free_places(tomorrow)
    print(f"PostgreSQL OK | tomorrow={tomorrow} | booked={len(schedule)} | free_places={len(free)}")
    for row in schedule:
        print(f"  {row['technician']:13s} | {row['slot']} | V{row['visit_id']:<2d} | {row['customer']}")
    print("Free places:", [(p["technician"], p["slot"]) for p in free])

    # Test UNIQUE (technician_id, visit_date, slot) with a different unscheduled visit, then roll back
    constraint_name = None
    with get_pg_conn() as conn:
        temp_visit = conn.execute(
            """
            INSERT INTO visits (customer_id, visit_date, scheduled_slot, appliance, problem, status)
            VALUES (1, %s, '14:00-16:00', 'Test Appliance', 'Double-booking check', 'scheduled')
            RETURNING visit_id
            """,
            (tomorrow,),
        ).fetchone()
        try:
            conn.execute(
                """
                INSERT INTO schedule (visit_id, technician_id, visit_date, slot, status)
                VALUES (%s, 1, %s, '14:00-16:00', 'confirmed')
                """,
                (temp_visit["visit_id"], tomorrow),
            )
        except errors.UniqueViolation as exc:
            constraint_name = exc.diag.constraint_name
        finally:
            conn.rollback()
    print(f"Double-booking test (rolled back) | blocked by constraint: {constraint_name}")

    mongo = get_mongo_db()
    mongo.command("ping")
    print("MongoDB OK | collections:", mongo.list_collection_names())


if __name__ == "__main__":
    _smoke_check()

