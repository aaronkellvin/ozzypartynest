from app import app

c = app.test_client()
c.post("/login", data={"username": "admin", "password": "admin123"})
r = c.get("/admin")
t = r.get_data(as_text=True)
assert r.status_code == 200
assert "bookings-data" in t
assert "data-booking-id" in t
assert 'data-booking="{' not in t  # old broken pattern
print("OK admin dashboard modal setup")

c.get("/logout")
c.post("/login", data={"username": "user", "password": "user123"})
r = c.get("/dashboard")
t = r.get_data(as_text=True)
assert "booking-modal.js" in t
assert "bookings-data" in t
print("OK user dashboard modal setup")
