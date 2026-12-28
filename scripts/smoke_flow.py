from app import app
import db

c = app.test_client()
r = c.post(
    "/register",
    data={
        "full_name": "Maria Santos",
        "email": "maria@test.com",
        "password": "test1234",
        "confirm_password": "test1234",
    },
    follow_redirects=False,
)
print("register", r.status_code, r.headers.get("Location"))

r = c.post(
    "/book",
    data={
        "full_name": "Maria Santos",
        "contact_number": "09171234567",
        "email": "maria@test.com",
        "event_date": "2026-08-12",
        "event_time": "14:00",
        "event_location": "Makati",
        "services": ["Sound System"],
        "referral_source": "Facebook",
    },
    follow_redirects=True,
)
print("book", r.status_code, "pending" in r.get_data(as_text=True).lower())

c.get("/logout")
c.post("/login", data={"email": "admin@ozzypartynest.com", "password": "admin123"})
r = c.get("/admin")
print("admin page", r.status_code, "Maria Santos" in r.get_data(as_text=True))

bookings = db.list_bookings(status="pending")
print("pending", len(bookings))
if bookings:
    r = c.post(f"/admin/bookings/{bookings[0]['id']}/approve")
    print("approve", r.status_code)

print("stats", db.admin_stats())
print("approved", db.approved_dates_all())
