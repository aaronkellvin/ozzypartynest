import json
import re
from app import app

c = app.test_client()
c.get("/logout")
c.post("/login", data={"username": "user", "password": "user123"})
html = c.get("/dashboard").get_data(as_text=True)
m = re.search(r'id="bookings-data">([\s\S]*?)</script>', html)
if not m:
    print("NO bookings-data block")
    exit(1)
raw = m.group(1).strip()
print("raw length", len(raw))
try:
    data = json.loads(raw)
    print("bookings", len(data))
    for b in data:
        print(" id", b.get("id"), type(b.get("id")))
except Exception as e:
    print("JSON ERROR:", e)
    print(raw[:500])

ids_in_html = re.findall(r'data-booking-id="(\d+)"', html)
print("button ids", ids_in_html)
