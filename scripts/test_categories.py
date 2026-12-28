from app import app
import db

c = app.test_client()
c.post("/login", data={"username": "user", "password": "user123"})

assert c.get("/book").status_code == 200

r = c.get("/book/tables-chairs")
assert r.status_code == 200
assert 'id="tables_qty"' in r.get_data(as_text=True)
assert "Sound System" not in r.get_data(as_text=True)

r = c.get("/book/sound")
html = r.get_data(as_text=True)
assert "Sound System" in html
assert 'id="tables_qty"' not in html
assert 'id="chairs_qty"' not in html

r = c.post(
    "/book/van",
    data={
        "full_name": "Van Person",
        "contact_number": "0917",
        "email": "u@t.com",
        "event_date": "2026-10-01",
        "event_time": "10:00",
        "event_location": "City",
        "referral_source": "Facebook",
        "category": "van",
    },
)
assert r.status_code == 200
assert "pending" in r.get_data(as_text=True).lower()
assert any(b["category"] == "van" for b in db.list_bookings(category="van"))

c.get("/logout")
c.post("/login", data={"username": "admin", "password": "admin123"})
assert c.get("/admin?item=van").status_code == 200
assert c.get("/calendar?item=tables-chairs").status_code == 200
print("OK categories + filters")
