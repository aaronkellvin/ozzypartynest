"""Run with python -m unittest discover -s tests. Always uses a temporary database."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import db
from app import app


class BookingFlow(TestCase):
    database_url = None

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(db, "DATABASE_URL", self.database_url))
        self.enterContext(patch.object(db, "DB_PATH", Path(tmp.name) / "test.db"))
        self.time = datetime(2027, 9, 20, 0)
        self.enterContext(patch.object(db, "utc_now", side_effect=lambda: self.time))
        self.enterContext(patch.dict(app.config, TESTING=True))
        self.admin, self.one, self.two = [app.test_client() for _ in range(3)]
        self.admin.post("/login", data={"username": "admin", "password": "admin123"})
        for client, name in [(self.one, "Anna"), (self.two, "Bella")]:
            client.post("/register", data=dict(full_name=name, username=name,
                                               password="test123", confirm_password="test123"))
        self.form = dict(event_date="2027-09-26", event_time="09:00", event_time_end="12:00",
                         event_location="Hall", full_name="Anna", contact_number="09123456789",
                         tables_qty=1, chairs_qty=2)

    def book(self, client, category="sound", **changes):
        return client.post("/book/" + category, data={**self.form, **changes})

    def review(self, action, booking_id=1):
        return self.admin.post(f"/admin/bookings/{booking_id}/{action}", follow_redirects=True)

    def pay(self, client, plan="fee", booking_id=1):
        return client.post(f"/bookings/{booking_id}/pay",
                           data={"plan": plan, "reference": f"Receipt{booking_id}"}, follow_redirects=True)

    def test_payment_and_calendar(self):
        response = self.book(self.one)
        self.assertEqual(response.location, "/bookings/1")
        self.assertEqual(self.two.get(response.location).status_code, 302)
        self.pay(self.one)
        self.assertEqual(db.get_booking(1)["status"], "pending")
        self.two.post("/admin/bookings/1/approve")
        self.assertEqual(db.get_booking(1)["status"], "pending")
        self.review("approve")
        self.pay(self.two)
        self.assertEqual(db.get_booking(1)["status"], "approved")
        self.pay(self.one)
        self.time += timedelta(days=2)
        self.assertEqual(db.get_booking(1)["status"], "verifying")
        self.assertEqual(db.get_booking(1)["paid_amount"], 750)
        self.assertEqual(self.book(self.two).status_code, 200)
        calendar = "/calendar?year=2027&month=9"
        for client in (self.one, self.admin):
            self.assertNotIn(b"/bookings/1", client.get(calendar).data)
        self.review("verify")
        for client in (self.one, self.admin):
            self.assertIn(b"/bookings/1", client.get(calendar).data)
        self.assertNotIn(b"/bookings/1", self.two.get(calendar).data)
        self.assertNotIn(b"/bookings/1", self.two.get("/dashboard").data)
        self.assertEqual(self.book(self.two).status_code, 200)
        self.assertEqual(self.book(self.two, event_time="13:00", event_time_end="17:00").status_code, 302)
        self.review("approve", 2)
        self.pay(self.two, "full", 2)
        self.review("verify", 2)
        self.assertEqual(db.get_booking(2)["paid_amount"], 2500)
        self.assertEqual(self.admin.get(calendar).data.count(b'class="event"'), 2)

    def test_release_and_adjacent_slots(self):
        for category in ("sound", "van", "tables-chairs"):
            self.assertEqual(self.book(self.one, category).status_code, 302)
            self.assertEqual(self.book(self.two, category, event_time="08:00", event_time_end="13:00").status_code, 200)
            self.assertEqual(self.book(self.two, category, event_time="12:00", event_time_end="13:00").status_code, 302)
        info = self.two.get("/availability/sound?date=2027-09-26").json
        self.assertEqual(len(info["slots"]), 2)
        self.assertNotIn("Anna", str(info))
        self.assertEqual(self.book(self.two, event_time="09:30").status_code, 200)
        self.assertEqual(self.book(self.two, event_date="2027-09-19").status_code, 200)
        self.review("reject")
        self.assertEqual(self.book(self.two).status_code, 302)
        self.review("approve", 7)
        self.time += timedelta(hours=23, minutes=59, seconds=59)
        self.assertEqual(self.book(self.one).status_code, 200)
        self.time += timedelta(seconds=1)
        self.pay(self.two, booking_id=7)
        self.assertEqual(db.get_booking(7)["status"], "expired")
        self.assertEqual(self.book(self.one).status_code, 302)

    def test_reference_validation_and_decline(self):
        self.book(self.one)
        self.book(self.two, "van")
        self.review("approve")
        self.review("approve", 2)
        self.pay(self.one)
        self.two.post("/bookings/2/pay", data={"plan": "full", "reference": "receipt1"})
        self.assertEqual(db.get_booking(2)["status"], "approved")
        self.assertEqual(db.get_booking(1)["status"], "verifying")
        self.review("decline")
        self.assertEqual(self.book(self.two).status_code, 302)

    def test_concurrent_requests(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.book, [self.one, self.two]))
        self.assertEqual(sorted(r.status_code for r in results), [200, 302])
        self.assertEqual(len(db.list_bookings()), 1)
