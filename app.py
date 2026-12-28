import os
from datetime import date, datetime, timedelta
from functools import lru_cache, wraps
import re

from calendar import monthcalendar, month_name

from flask import (
    Flask,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

import db

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")
if os.getenv("VERCEL"):
    app.config["SESSION_COOKIE_SECURE"] = True
else:
    app.secret_key = app.secret_key or os.urandom(32)
app.config["PAYMENT_INSTRUCTIONS"] = os.getenv(
    "PAYMENT_INSTRUCTIONS",
    "Arrange payment with the admin before entering your receipt reference."
)
app.jinja_env.filters["clock"] = db.clock
app.jinja_env.filters["money"] = lambda n: f"₱{n:,}"
app.jinja_env.filters["day"] = lambda d: date.fromisoformat(d).strftime("%b %d, %Y")


def local_now():
    return db.utc_now() + timedelta(hours=8)


def next_page(default):
    target = request.args.get("next", "")
    if re.fullmatch(r"/[a-zA-Z0-9_/-]*(?:[?]date=[0-9-]{10})?", target) and not target.startswith("//"):
        return target
    return url_for(default)


VALID_REFERRALS = {
    "Facebook",
    "Instagram",
    "Facebook Community Group",
    "Family/friend",
    "Other",
}


def book_extras(category_slug):
    return {
        "category": db.BOOKING_CATEGORIES[category_slug],
        "booked_slots": db.booked_slots_for_category(category_slug),
        "time_options": db.TIME_OPTIONS,
    }


@lru_cache
def initialize(path):
    db.init_db()


@app.before_request
def ensure_db():
    g.user = None
    if request.endpoint in ("static", "home", "services", None) and not session.get("user_id"):
        return
    if os.getenv("VERCEL") and (not db.DATABASE_URL or not app.secret_key):
        app.logger.error("Booking setup requires DATABASE_URL and SECRET_KEY.")
        if request.endpoint == "availability":
            return {"error": "Bookings are temporarily unavailable."}, 503
        return render_template("unavailable.html"), 503
    initialize(db.DB_PATH)
    if request.method == "POST" and request.headers.get("Sec-Fetch-Site") == "cross-site":
        return "Cross-site form submission blocked.", 403
    g.user = db.get_user(session["user_id"]) if session.get("user_id") else None
    if session.get("user_id") and not g.user:
        session.clear()


@app.context_processor
def inject_globals():
    return dict(referrals=sorted(VALID_REFERRALS), current_user=g.user,
                today=local_now().date(), categories=db.BOOKING_CATEGORIES,
                prices=db.SERVICE_PRICES, percent=db.RESERVATION_PERCENT,
                labels={"pending": "Pending review", "approved": "Awaiting payment",
                        "verifying": "Verifying payment", "paid": "Confirmed",
                        "expired": "Expired", "rejected": "Rejected", "invalid": "Payment declined"})


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.user:
            flash("Please log in to continue.", "error")
            return redirect(url_for("login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @login_required
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = g.user
        if not user["is_admin"]:
            flash("Admin access required.", "error")
            return redirect(url_for("dashboard"))
        return view(*args, **kwargs)

    return wrapped


def empty_form():
    return {
        "full_name": "",
        "contact_number": "",
        "email": "",
        "event_date": "",
        "event_time": "",
        "event_time_end": "",
        "event_location": "",
        "services": [],
        "tables_qty": "",
        "chairs_qty": "",
        "category": "",
        "referral_source": "",
        "referral_other_text": "",
    }


def _parse_qty(raw: str) -> int:
    raw = (raw or "").strip()
    if not raw:
        return 0
    try:
        return int(raw)
    except ValueError:
        return -1


def form_from_request():
    return {
        "full_name": request.form.get("full_name", "").strip(),
        "contact_number": request.form.get("contact_number", "").strip(),
        "email": request.form.get("email", "").strip(),
        "event_date": request.form.get("event_date", "").strip(),
        "event_time": request.form.get("event_time", "").strip(),
        "event_time_end": request.form.get("event_time_end", "").strip(),
        "event_location": request.form.get("event_location", "").strip(),
        "services": request.form.getlist("services"),
        "tables_qty": request.form.get("tables_qty", "").strip(),
        "chairs_qty": request.form.get("chairs_qty", "").strip(),
        "category": request.form.get("category", "").strip(),
        "referral_source": request.form.get("referral_source", "").strip(),
        "referral_other_text": request.form.get("referral_other_text", "").strip(),
    }


def validate_booking(form, *, category_slug: str):
    errors = []
    cat = db.BOOKING_CATEGORIES.get(category_slug)
    if not cat:
        errors.append("Invalid booking category.")
        return errors

    form["category"] = category_slug

    if not form["full_name"]:
        errors.append("Full Name is required.")
    if not form["contact_number"]:
        errors.append("Contact Number is required.")
    if form["email"] and "@" not in form["email"]:
        errors.append("Please enter a valid email address.")
    start, end = form["event_time"], form["event_time_end"]
    if start not in db.TIME_OPTIONS or end not in db.TIME_OPTIONS or start >= end:
        errors.append("Choose an end time after the start time, between 8 AM and 10 PM.")
    else:
        try:
            event = datetime.strptime(form["event_date"] + " " + start, "%Y-%m-%d %H:%M")
            if event <= local_now():
                errors.append("Choose a future date and start time.")
            form["event_date"] = event.date().isoformat()
        except ValueError:
            errors.append("Choose a valid date.")
    if not form["event_location"]:
        errors.append("Event Location is required.")

    services = []
    if category_slug == "tables-chairs":
        tables_qty = _parse_qty(form["tables_qty"])
        chairs_qty = _parse_qty(form["chairs_qty"])
        if not 0 <= tables_qty <= 500 or not 0 <= chairs_qty <= 2000:
            errors.append("Enter up to 500 tables and 2,000 chairs.")
        if tables_qty:
            services.append("Tables")
        if chairs_qty:
            services.append("Chairs")
        if not services:
            errors.append("Add at least one table or chair.")
    else:
        services = cat["services"]
        tables_qty = chairs_qty = 0
    form["services"] = services
    if form["referral_source"] == "Other" and not form["referral_other_text"]:
        errors.append("Enter your referral source.")
    if form["referral_source"] and form["referral_source"] not in VALID_REFERRALS:
        errors.append("Select a valid referral source.")
    if not errors:
        form["tables_qty"] = tables_qty
        form["chairs_qty"] = chairs_qty

    return errors


@app.route("/")
def home():
    return render_template("index.html")


@app.get("/availability/<slug>")
def availability(slug):
    if slug not in db.BOOKING_CATEGORIES:
        return {}, 404
    day = request.args.get("date", "")
    try:
        day = date.fromisoformat(day).isoformat()
    except ValueError:
        return {"available": False, "slots": []}, 400
    slots = db.booked_slots_for_category(slug, day).get(day, [])
    now = local_now().isoformat()
    available = any(
        f"{day}T{start}" > now and not any(slot["start"] <= start < slot["end"] for slot in slots)
        for start in db.TIME_OPTIONS[:-1]
    )
    return {"available": available, "slots": slots}


@app.route("/services")
def services():
    return render_template("services.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))

    if request.method == "GET":
        return render_template("register.html", errors=None, form={})

    full_name = request.form.get("full_name", "").strip()
    username = request.form.get("username", "").strip()
    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")
    confirm = request.form.get("confirm_password", "")
    errors = []

    if not full_name:
        errors.append("Full name is required.")
    if not username:
        errors.append("Username is required.")
    elif " " in username:
        errors.append("Username cannot contain spaces.")
    if email and "@" not in email:
        errors.append("Please enter a valid email address.")
    if len(password) < 6:
        errors.append("Password must be at least 6 characters.")
    if password != confirm:
        errors.append("Passwords do not match.")

    form_data = {"full_name": full_name, "username": username, "email": email}
    if errors:
        return render_template("register.html", errors=errors, form=form_data)

    ok, result = db.create_user(full_name, username, password, email)
    if not ok:
        return render_template("register.html", errors=[result], form=form_data)

    session["user_id"] = result
    flash("Account created. You can now submit a booking request.", "success")
    next_url = next_page("book")
    return redirect(next_url)


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        user = g.user
        if user and user["is_admin"]:
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("dashboard"))

    if request.method == "GET":
        return render_template("login.html", error=None, username="")

    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    user = db.authenticate(username, password)
    if not user:
        return render_template(
            "login.html",
            error="Invalid username or password.",
            username=username,
        )

    session["user_id"] = user["id"]
    flash(f"Welcome back, {user['full_name'].split()[0]}!", "success")
    return redirect(next_page("admin_dashboard" if user["is_admin"] else "dashboard"))


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("home"))


@app.route("/book")
@login_required
def book():
    return render_template("book_select.html")


@app.route("/book/<category_slug>", methods=["GET", "POST"])
@login_required
def book_category(category_slug):
    if category_slug not in db.BOOKING_CATEGORIES:
        flash("Choose a booking type to continue.", "error")
        return redirect(url_for("book"))

    user = g.user
    if request.method == "GET":
        form = empty_form()
        form["event_date"] = request.args.get("date", "")
        form["full_name"] = user["full_name"]
        form["email"] = user.get("email") or ""
        return render_template("book.html", form=form, **book_extras(category_slug))

    form = form_from_request()
    form["category"] = category_slug
    if not form["email"]:
        form["email"] = user.get("email") or ""
    errors = validate_booking(form, category_slug=category_slug)

    if not errors:
        try:
            booking_id = db.create_booking(user["id"], form)
        except db.SlotConflict:
            errors.append("This time overlaps another booking. Choose a free time below.")
        else:
            flash("Request sent. Your time is held for admin review.", "success")
            return redirect(url_for("booking_detail", booking_id=booking_id))
    return render_template("book.html", form=form, errors=errors, **book_extras(category_slug))


@app.route("/dashboard")
@login_required
def dashboard():
    user = g.user
    status = request.args.get("status", "all")
    search = request.args.get("q", "").strip()
    item = db.normalize_category(request.args.get("item"))
    bookings = db.list_bookings(user_id=None if user["is_admin"] else user["id"],
                                category=item, status=status, search=search)
    return render_template("dashboard.html", bookings=bookings, status=status, search=search, item=item)


@app.route("/bookings/<int:booking_id>")
@login_required
def booking_detail(booking_id):
    user = g.user
    booking = db.get_booking(booking_id)
    if not booking or not user["is_admin"] and booking["user_id"] != user["id"]:
        flash("Booking unavailable.", "error")
        return redirect(url_for("dashboard"))
    admin = db.admin_contact() if booking["status"] == "approved" else None
    return render_template("booking_detail.html", b=booking, admin=admin)


@app.post("/bookings/<int:booking_id>/pay")
@login_required
def payment(booking_id):
    if db.submit_payment(booking_id, session["user_id"], request.form.get("plan"),
                         request.form.get("reference", "").strip()):
        flash("Reference submitted for verification.", "success")
    else:
        flash("Check your booking status and enter a unique payment reference.", "error")
    return redirect(url_for("booking_detail", booking_id=booking_id))


@app.route("/calendar")
@login_required
def calendar_view():
    user = g.user
    today = local_now().date()
    item = db.normalize_category(request.args.get("item"))
    year = request.args.get("year", today.year, type=int)
    month = request.args.get("month", today.month, type=int)
    if not 2 <= year <= 9998 or not 1 <= month <= 12:
        year, month = today.year, today.month
    events = db.list_bookings(status="paid", category=item,
                              user_id=None if user["is_admin"] else user["id"])
    by_date = {}
    for event in sorted(events, key=lambda row: row["event_time"]):
        if event["event_date"].startswith(f"{year:04}-{month:02}-"):
            by_date.setdefault(int(event["event_date"][-2:]), []).append(event)
    first = date(year, month, 1)
    return render_template("calendar.html", weeks=monthcalendar(year, month), item=item,
                           month_label=f"{month_name[month]} {year}", first=first,
                           prev=first-timedelta(days=1), following=first+timedelta(days=32),
                           by_date=by_date)


@app.route("/admin", endpoint="admin_dashboard")
@admin_required
def admin_index():
    return dashboard()


@app.post("/admin/bookings/<int:booking_id>/<action>")
@admin_required
def admin_review(booking_id, action):
    status = {"approve": "approved", "reject": "rejected", "verify": "paid", "decline": "invalid"}.get(action)
    if db.set_booking_status(booking_id, status):
        flash("Booking updated.", "success")
    else:
        flash("This booking is no longer awaiting that action.", "error")
    return redirect(url_for("booking_detail", booking_id=booking_id))


if __name__ == "__main__":
    app.run(port=5001)
