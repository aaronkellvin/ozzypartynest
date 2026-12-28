"""SQLite and PostgreSQL helpers for Ozzy Party Nest bookings."""
from __future__ import annotations

import sqlite3

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path

from werkzeug.security import check_password_hash, generate_password_hash

DB_PATH = Path(__file__).resolve().parent / "ozzy.db"

DATABASE_URL = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")


if DATABASE_URL:
    import psycopg
    from psycopg.rows import dict_row

    class BookingCursor(psycopg.Cursor):
        """Use positional placeholders shared with SQLite."""
        def execute(self, query, params=None, **kwargs):
            if params:
                query = query.replace("?", "%s")
            return super().execute(query, params, **kwargs)

    reference_errors = (sqlite3.IntegrityError, psycopg.errors.UniqueViolation)
else:
    reference_errors = (sqlite3.IntegrityError,)


SERVICE_PRICES = {
    "Sound System": 2500,
    "Tables": 1500,
    "Chairs": 800,
    "Van": 1800,
}

BOOKING_CATEGORIES = {
    "tables-chairs": {
        "slug": "tables-chairs",
        "label": "Tables & Chairs",
        "short": "Furniture",
        "blurb": "Banquet tables and seating with quantities for your guest count.",
        "services": ["Tables", "Chairs"],
        "image": "service-tables.jpg",
    },
    "sound": {
        "slug": "sound",
        "label": "Sound System",
        "short": "Sound",
        "blurb": "Speakers, DJ setup, and mics for any venue size.",
        "services": ["Sound System"],
        "image": "service-sound.jpg",
    },
    "van": {
        "slug": "van",
        "label": "Van",
        "short": "Van",
        "blurb": "Guest transport, shuttles, and event logistics.",
        "services": ["Van"],
        "image": "service-van.jpg",
    },
}

CATEGORY_FILTERS = [
    ("all", "All items"),
    ("tables-chairs", "Tables & Chairs"),
    ("sound", "Sound System"),
    ("van", "Van"),
]

RESERVATION_PERCENT = int(os.getenv("RESERVATION_PERCENT", "30"))
if not 0 < RESERVATION_PERCENT < 100:
    raise ValueError("Reservation percentage must be between 1 and 99")


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


TIME_OPTIONS = [f"{hour:02d}:00" for hour in range(8, 23)]


def time_to_minutes(value: str) -> int | None:
    try:
        parts = (value or "").strip().split(":")
        if len(parts) < 2:
            return None
        return int(parts[0]) * 60 + int(parts[1])
    except (TypeError, ValueError):
        return None


def add_one_hour(value: str) -> str:
    minutes = time_to_minutes(value)
    if minutes is None:
        return "09:00"
    minutes = min(minutes + 60, 22 * 60)
    return f"{minutes // 60:02d}:00"


def clock(value):
    return datetime.strptime(value, "%H:%M").strftime("%I:%M %p").lstrip("0")


def format_time_range(start, end=None):
    return f"{clock(start)} – {clock(end or add_one_hour(start))}"


def enrich_booking(row):
    booking = dict(row)
    booking["time_label"] = format_time_range(booking["event_time"], booking["event_time_end"])
    booking["fee"] = (booking["amount"] * RESERVATION_PERCENT + 99) // 100
    if booking.get("reviewed_at") and booking.get("status") == "approved":
        deadline = datetime.fromisoformat(booking["reviewed_at"]) + timedelta(hours=24)
        booking["deadline"] = (deadline + timedelta(hours=8)).strftime("%b %d, %Y at %I:%M:%S %p PHT")
    return booking


def normalize_category(value: str | None) -> str | None:
    if not value or value == "all":
        return None
    return value if value in BOOKING_CATEGORIES else None


def infer_category_from_services(services_text: str) -> str:
    text = (services_text or "").lower()
    has_tables = "table" in text
    has_chairs = "chair" in text
    has_sound = "sound" in text
    has_van = "van" in text
    if has_tables or has_chairs:
        return "tables-chairs"
    if has_sound:
        return "sound"
    if has_van:
        return "van"
    return "tables-chairs"


def _category_sql_clause(category: str | None, *, column: str = "category") -> tuple[str, list]:
    if not category:
        return "", []
    return f" AND {column} = ?", [category]


def get_connection():
    if DATABASE_URL:
        return psycopg.connect(
            DATABASE_URL, row_factory=dict_row, cursor_factory=BookingCursor,
            connect_timeout=8, prepare_threshold=None,
        )
    if os.getenv("VERCEL"):
        raise RuntimeError("Connect Postgres to this Vercel environment using DATABASE_URL.")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def db():
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_postgres(conn):
    # Multiple cold starts may try to initialize the same database.
    conn.execute("SELECT pg_advisory_xact_lock(85392401)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            full_name TEXT NOT NULL,
            username TEXT NOT NULL,
            email TEXT NOT NULL DEFAULT '',
            password_hash TEXT NOT NULL,
            is_admin INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
    """)
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS usernames ON users(lower(username))")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id),
            full_name TEXT NOT NULL,
            contact_number TEXT NOT NULL,
            email TEXT NOT NULL,
            event_date TEXT NOT NULL,
            event_time TEXT NOT NULL,
            event_time_end TEXT NOT NULL,
            event_location TEXT NOT NULL,
            services TEXT NOT NULL,
            referral_source TEXT NOT NULL,
            referral_other_text TEXT NOT NULL DEFAULT '',
            tables_qty INTEGER NOT NULL DEFAULT 0,
            chairs_qty INTEGER NOT NULL DEFAULT 0,
            category TEXT NOT NULL,
            amount INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL,
            reviewed_at TEXT,
            payment_plan TEXT,
            payment_reference TEXT,
            paid_amount INTEGER NOT NULL DEFAULT 0,
            submitted_at TEXT,
            paid_at TEXT
        )
    """)
    conn.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS payment_refs ON bookings(lower(payment_reference))
        WHERE status IN ('verifying','paid')
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS booking_holds
        ON bookings(category, event_date, status, event_time, event_time_end)
    """)
    # Reserve the admin username until the owner sets the initial password.
    admin = conn.execute("SELECT id,password_hash FROM users WHERE is_admin=1 LIMIT 1").fetchone()
    password = os.getenv("ADMIN_PASSWORD")
    if not admin:
        conn.execute("""
            INSERT INTO users (full_name, username, email, password_hash, is_admin, created_at)
            VALUES ('Booking Admin', 'admin', ?, ?, 1, ?)
        """, (os.getenv("ADMIN_EMAIL", ""), generate_password_hash(password) if password else "", utc_now().isoformat()))
    elif not admin["password_hash"] and password:
        conn.execute("UPDATE users SET password_hash=? WHERE id=?",
                     (generate_password_hash(password), admin["id"]))


def init_db() -> None:
    with db() as conn:
        if DATABASE_URL:
            init_postgres(conn)
            return
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                email TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL,
                is_admin INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                full_name TEXT NOT NULL,
                contact_number TEXT NOT NULL,
                email TEXT NOT NULL,
                event_date TEXT NOT NULL,
                event_time TEXT NOT NULL,
                event_location TEXT NOT NULL,
                services TEXT NOT NULL,
                referral_source TEXT NOT NULL,
                referral_other_text TEXT NOT NULL DEFAULT '',
                amount INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                reviewed_at TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
            """
        )

        conn.execute("BEGIN IMMEDIATE")
        # Migrate older DBs that only had email.
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(users)").fetchall()
        }
        if "username" not in columns:
            conn.execute(
                "ALTER TABLE users ADD COLUMN username TEXT NOT NULL DEFAULT ''"
            )
            conn.execute(
                """
                UPDATE users
                SET username = CASE
                    WHEN email LIKE '%@%' THEN lower(substr(email, 1, instr(email, '@') - 1))
                    ELSE lower(email)
                END
                WHERE username = '' OR username IS NULL
                """
            )

        if not conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            _ensure_test_accounts(conn)

        booking_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(bookings)").fetchall()
        }
        if "payment_plan" not in booking_columns:
            conn.execute("ALTER TABLE bookings ADD COLUMN payment_plan TEXT")
            conn.execute("ALTER TABLE bookings ADD COLUMN payment_reference TEXT COLLATE NOCASE")
            conn.execute("ALTER TABLE bookings ADD COLUMN paid_amount INTEGER NOT NULL DEFAULT 0")
            conn.execute("ALTER TABLE bookings ADD COLUMN submitted_at TEXT")
            conn.execute("ALTER TABLE bookings ADD COLUMN paid_at TEXT")
            conn.execute("""CREATE UNIQUE INDEX payment_refs ON bookings(payment_reference)
                         WHERE status IN ('verifying','paid')""")
            conn.execute("UPDATE bookings SET reviewed_at = created_at WHERE status='approved' AND reviewed_at IS NULL")
        if "tables_qty" not in booking_columns:
            conn.execute(
                "ALTER TABLE bookings ADD COLUMN tables_qty INTEGER NOT NULL DEFAULT 0"
            )
        if "chairs_qty" not in booking_columns:
            conn.execute(
                "ALTER TABLE bookings ADD COLUMN chairs_qty INTEGER NOT NULL DEFAULT 0"
            )
        if "category" not in booking_columns:
            conn.execute(
                "ALTER TABLE bookings ADD COLUMN category TEXT NOT NULL DEFAULT ''"
            )
        if "event_time_end" not in booking_columns:
            conn.execute(
                "ALTER TABLE bookings ADD COLUMN event_time_end TEXT NOT NULL DEFAULT ''"
            )
        conn.execute("""
            CREATE INDEX IF NOT EXISTS booking_holds
            ON bookings(category, event_date, status, event_time, event_time_end)
        """)
        missing_end = conn.execute(
            """
            SELECT id, event_time FROM bookings
            WHERE event_time_end = '' OR event_time_end IS NULL
            """
        ).fetchall()
        for row in missing_end:
            conn.execute(
                "UPDATE bookings SET event_time_end = ? WHERE id = ?",
                (add_one_hour(row["event_time"]), row["id"]),
            )
        empty_cats = conn.execute(
            "SELECT id, services FROM bookings WHERE category = '' OR category IS NULL"
        ).fetchall()
        for row in empty_cats:
            conn.execute(
                "UPDATE bookings SET category = ? WHERE id = ?",
                (infer_category_from_services(row["services"]), row["id"]),
            )


def _ensure_test_accounts(conn: sqlite3.Connection) -> None:
    now = utc_now().isoformat(timespec="seconds")
    accounts = [
        ("Ozzy Admin", "admin", "admin@ozzypartynest.com", "admin123", 1),
        ("Test User", "user", "user@ozzypartynest.com", "user123", 0),
        ("Test User 1", "user1", "user1@ozzypartynest.com", "user123", 0),
    ]
    for full_name, username, email, password, is_admin in accounts:
        row = conn.execute(
            "SELECT id FROM users WHERE lower(username) = lower(?)",
            (username,),
        ).fetchone()
        if not row:
            conn.execute(
                """
                INSERT INTO users (full_name, username, email, password_hash, is_admin, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    full_name,
                    username,
                    email,
                    generate_password_hash(password),
                    is_admin,
                    now,
                ),
            )


def create_user(
    full_name: str,
    username: str,
    password: str,
    email: str = "",
) -> tuple[bool, str | int]:
    username = username.strip().lower()
    email = email.strip().lower()
    if not username:
        return False, "Username is required."
    if " " in username:
        return False, "Username cannot contain spaces."

    with db() as conn:
        cur = conn.execute(
            """
            INSERT INTO users (full_name, username, email, password_hash, is_admin, created_at)
            VALUES (?, ?, ?, ?, 0, ?) ON CONFLICT DO NOTHING RETURNING id
            """,
            (
                full_name.strip(),
                username,
                email,
                generate_password_hash(password),
                utc_now().isoformat(timespec="seconds"),
            ),
        )
        row = cur.fetchone()
        if not row:
            return False, "That username is already taken."
        return True, row["id"]


def authenticate(username: str, password: str) -> dict | None:
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE lower(username) = lower(?)",
            (username.strip().lower(),),
        ).fetchone()
    if not row or not row["password_hash"] or not check_password_hash(row["password_hash"], password):
        return None
    return dict(row)


def get_user(user_id: int) -> dict | None:
    with db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def format_services_display(
    services: list[str], *, tables_qty: int = 0, chairs_qty: int = 0
) -> str:
    parts: list[str] = []
    for name in services:
        if name == "Tables" and tables_qty > 0:
            parts.append(f"Tables × {tables_qty}")
        elif name == "Chairs" and chairs_qty > 0:
            parts.append(f"Chairs × {chairs_qty}")
        else:
            parts.append(name)
    return ", ".join(parts)


def calc_amount(
    services: list[str], *, tables_qty: int = 0, chairs_qty: int = 0
) -> int:
    total = 0
    for name in services:
        if name == "Tables":
            total += SERVICE_PRICES["Tables"] * max(tables_qty, 1)
        elif name == "Chairs":
            total += SERVICE_PRICES["Chairs"] * max(chairs_qty, 1)
        else:
            total += SERVICE_PRICES.get(name, 0)
    return total


def create_booking(user_id: int, form: dict) -> int:
    services = form["services"]
    tables_qty = int(form.get("tables_qty") or 0)
    chairs_qty = int(form.get("chairs_qty") or 0)
    category = form.get("category") or infer_category_from_services(", ".join(services))
    amount = calc_amount(
        services, tables_qty=tables_qty, chairs_qty=chairs_qty
    )
    services_text = format_services_display(
        services, tables_qty=tables_qty, chairs_qty=chairs_qty
    )
    with db() as conn:
        if DATABASE_URL:
            # Serialize competing slot requests across serverless instances.
            lock_key = f"{category}:{form['event_date']}"
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(?))", (lock_key,))
        else:
            conn.execute("BEGIN IMMEDIATE")
        expire_holds(conn)
        if conflict(conn, category, form["event_date"], form["event_time"], form["event_time_end"]):
            raise SlotConflict
        cur = conn.execute(
            """
            INSERT INTO bookings (
                user_id, full_name, contact_number, email,
                event_date, event_time, event_time_end, event_location, services,
                tables_qty, chairs_qty, category,
                referral_source, referral_other_text, amount, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?) RETURNING id
            """,
            (
                user_id,
                form["full_name"],
                form["contact_number"],
                form["email"],
                form["event_date"],
                form["event_time"],
                form["event_time_end"],
                form["event_location"],
                services_text,
                tables_qty,
                chairs_qty,
                category,
                form["referral_source"],
                form["referral_other_text"],
                amount,
                utc_now().isoformat(timespec="seconds"),
            ),
        )
        return cur.fetchone()["id"]


def list_bookings(
    *,
    status: str | None = None,
    search: str | None = None,
    user_id: int | None = None,
    category: str | None = None,
) -> list[dict]:
    query = "SELECT * FROM bookings WHERE 1=1"
    params: list = []

    if user_id is not None:
        query += " AND user_id = ?"
        params.append(user_id)
    if status and status != "all":
        query += " AND status = ?"
        params.append(status)
    clause, cat_params = _category_sql_clause(normalize_category(category))
    query += clause
    params.extend(cat_params)
    if search:
        query += " AND (full_name LIKE ? OR services LIKE ? OR email LIKE ?)"
        like = f"%{search}%"
        params.extend([like, like, like])

    query += " ORDER BY event_date, event_time, created_at DESC"

    with db() as conn:
        expire_holds(conn)
        rows = conn.execute(query, params).fetchall()
    return [enrich_booking(r) for r in rows]


def get_booking(booking_id: int) -> dict | None:
    with db() as conn:
        expire_holds(conn)
        row = conn.execute(
            "SELECT * FROM bookings WHERE id = ?", (booking_id,)
        ).fetchone()
    return enrich_booking(row) if row else None


class SlotConflict(Exception):
    pass


def expire_holds(conn):
    """Release overdue slots before reading or changing availability, even after downtime."""
    cutoff = (utc_now() - timedelta(hours=24)).isoformat()
    conn.execute("""
        UPDATE bookings SET status='expired'
        WHERE status='approved' AND reviewed_at <= ?
    """, (cutoff,))


def set_booking_status(booking_id, status):
    transitions = {
        "approved": ("pending", "reviewed_at"),
        "rejected": ("pending", "reviewed_at"),
        "paid": ("verifying", "paid_at"),
        "invalid": ("verifying", "reviewed_at"),
    }
    if status not in transitions:
        return False
    previous, timestamp = transitions[status]
    with db() as conn:
        if not DATABASE_URL:
            conn.execute("BEGIN IMMEDIATE")
        expire_holds(conn)
        result = conn.execute(
            f"UPDATE bookings SET status=?, {timestamp}=? WHERE id=? AND status=?",
            (status, utc_now().isoformat(), booking_id, previous),
        )
        return result.rowcount == 1


def submit_payment(booking_id, user_id, plan, reference):
    if plan not in ("fee", "full") or not 4 <= len(reference) <= 100:
        return False
    with db() as conn:
        if not DATABASE_URL:
            conn.execute("BEGIN IMMEDIATE")
        expire_holds(conn)
        query = "SELECT * FROM bookings WHERE id=? AND user_id=? AND status='approved'"
        if DATABASE_URL:
            query += " FOR UPDATE"
        row = conn.execute(query, (booking_id, user_id)).fetchone()
        if not row:
            return False
        booking = enrich_booking(row)
        amount = booking["fee"] if plan == "fee" else booking["amount"]
        try:
            conn.execute("""
                UPDATE bookings SET status='verifying', payment_plan=?, paid_amount=?,
                    payment_reference=?, submitted_at=? WHERE id=?
            """, (plan, amount, reference, utc_now().isoformat(), booking_id))
        except reference_errors:
            conn.rollback()
            return False
        return True


def booked_slots_for_category(category, day=None):
    with db() as conn:
        expire_holds(conn)
        query = """
            SELECT event_date, event_time, event_time_end FROM bookings
            WHERE category=? AND status IN ('pending','approved','verifying','paid')
        """
        params = [category]
        if day:
            query += " AND event_date=?"
            params.append(day)
        else:
            query += " AND event_date >= ?"
            params.append((utc_now() + timedelta(hours=8)).date().isoformat())
        rows = conn.execute(query + " ORDER BY event_date, event_time", params).fetchall()
    slots = {}
    for row in rows:
        start, end = row["event_time"], row["event_time_end"]
        slots.setdefault(row["event_date"], []).append({
            "start": start, "end": end, "label": format_time_range(start, end)
        })
    return slots


def conflict(conn, category, day, start, end):
    return conn.execute("""
        SELECT 1 FROM bookings
        WHERE category=? AND event_date=? AND event_time < ? AND event_time_end > ?
          AND status IN ('pending','approved','verifying','paid') LIMIT 1
    """, (category, day, end, start)).fetchone() is not None


def has_slot_conflict(category, event_date, event_time, event_time_end):
    with db() as conn:
        expire_holds(conn)
        return conflict(conn, category, event_date, event_time, event_time_end)


def admin_contact():
    with db() as conn:
        row = conn.execute("SELECT email FROM users WHERE is_admin=1 ORDER BY id LIMIT 1").fetchone()
        return dict(row) if row else None
