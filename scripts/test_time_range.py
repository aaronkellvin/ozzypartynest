from app import app
import db

c = app.test_client()
c.post("/login", data={"username": "user", "password": "user123"})

base = {
    "full_name": "Range User",
    "contact_number": "0917",
    "email": "r@t.com",
    "event_date": "2026-12-01",
    "event_location": "Hall",
    "referral_source": "Facebook",
    "category": "sound",
}

# 10:00–13:00 sound
r = c.post("/book/sound", data={**base, "event_time": "10:00", "event_time_end": "13:00"})
assert "pending" in r.get_data(as_text=True).lower()

# Overlap 12:00–14:00 blocked
r = c.post("/book/sound", data={**base, "event_time": "12:00", "event_time_end": "14:00", "full_name": "Overlap"})
assert "overlap" in r.get_data(as_text=True).lower()

# Adjacent 13:00–15:00 allowed
r = c.post("/book/sound", data={**base, "event_time": "13:00", "event_time_end": "15:00", "full_name": "After"})
assert "pending" in r.get_data(as_text=True).lower()

# Different item same range allowed
r = c.post(
    "/book/van",
    data={
        **base,
        "category": "van",
        "event_time": "10:00",
        "event_time_end": "13:00",
        "full_name": "Van Same",
    },
)
assert "pending" in r.get_data(as_text=True).lower()

# Until before From rejected
r = c.post("/book/sound", data={**base, "event_date": "2026-12-02", "event_time": "15:00", "event_time_end": "10:00"})
assert "until" in r.get_data(as_text=True).lower()

assert db.format_time_range("10:00", "13:00") == "10:00 – 13:00"
print("OK from-until ranges")
