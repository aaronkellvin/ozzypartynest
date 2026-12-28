import re
from app import app

c = app.test_client()
c.get("/logout")
c.post("/login", data={"username": "user", "password": "user123"})
html = c.get("/dashboard").get_data(as_text=True)
start = html.find("<!-- Booking detail modal")
end = html.find("{% block extra_scripts %}", start)
if end == -1:
    end = html.find("</body>", start)
chunk = html[start:end]
with open("scripts/_modal_rendered.html", "w", encoding="utf-8") as f:
    f.write(chunk)
print("wrote", len(chunk), "chars")
