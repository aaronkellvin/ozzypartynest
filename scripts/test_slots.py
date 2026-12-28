from app import app
import db

c = app.test_client()
c.post("/login", data={"username": "user", "password": "user123"})

# Book sound on a date/time
r = c.post(
    "/book/sound",
    data={
        "full_name": "Slot A",
        "contact_number": "0917",
        "email": "a@t.com",
        "event_date": "2026-11-20",
        "event_time": "10:00",
        "event_location": "Hall",
        "referral_source": "Facebook",
        "category": "sound",
    },
)
assert r.status_code == 200
assert "pending" in r.get_data(as_text=True).lower()

# Same item + same day + same time => blocked
r = c.post(
    "/book/sound",
    data={
        "full_name": "Slot B",
        "contact_number": "0918",
        "email": "b@t.com",
        "event_date": "2026-11-20",
        "event_time": "10:00",
        "event_location": "Hall",
        "referral_source": "Facebook",
        "category": "sound",
    },
)
html = r.get_data(as_text=True).lower()
assert "already booked" in html

# Same item + same day + different time => allowed
r = c.post(
    "/book/sound",
    data={
        "full_name": "Slot C",
        "contact_number": "0919",
        "email": "c@t.com",
        "event_date": "2026-11-20",
        "event_time": "14:00",
        "event_location": "Hall",
        "referral_source": "Facebook",
        "category": "sound",
    },
)
assert "pending" in r.get_data(as_text=True).lower()

# Different item + same day + same time => allowed
r = c.post(
    "/book/van",
    data={
        "full_name": "Slot D",
        "contact_number": "0920",
        "email": "d@t.com",
        "event_date": "2026-11-20",
        "event_time": "10:00",
        "event_location": "Hall",
        "referral_source": "Facebook",
        "category": "van",
    },
)
assert "pending" in r.get_data(as_text=True).lower()

slots = db.booked_slots_for_category("sound")
assert "10:00" in slots["2026-11-20"]
assert "14:00" in slots["2026-11-20"]
print("OK same-day rules")
