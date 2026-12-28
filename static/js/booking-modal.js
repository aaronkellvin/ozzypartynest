(function () {
  function initBookingModal() {
    var modal = document.getElementById("booking-modal");
    var dataEl = document.getElementById("bookings-data");
    if (!modal || !dataEl) return;

    var bookingsById = {};
    try {
      var list = JSON.parse(dataEl.textContent || "[]");
      list.forEach(function (b) {
        bookingsById[String(b.id)] = b;
      });
    } catch (e) {
      console.error("Could not load bookings data", e);
      return;
    }

    var isAdmin = dataEl.getAttribute("data-is-admin") === "true";
    var statusEl = document.getElementById("modal-status");
    var servicesEl = document.getElementById("modal-services");
    var adminActions = document.getElementById("modal-admin-actions");
    var approveForm = document.getElementById("modal-approve-form");
    var rejectForm = document.getElementById("modal-reject-form");

    function statusClass(status) {
      if (status === "pending") return "bg-pink-100 text-ozzy-pink";
      if (status === "approved") return "bg-lime-100 text-lime-700";
      return "bg-red-100 text-red-600";
    }

    function statusLabel(status) {
      if (!status) return "—";
      return status.charAt(0).toUpperCase() + status.slice(1);
    }

    function openModal(data) {
      if (!data) {
        console.warn("Booking not found in page data");
        return;
      }
      document.getElementById("booking-modal-title").textContent = "Request #" + data.id;
      if (statusEl) {
        statusEl.className =
          "inline-flex px-2.5 py-1 rounded-full text-xs font-semibold " + statusClass(data.status);
        statusEl.textContent = statusLabel(data.status);
      }
      var amountEl = document.getElementById("modal-amount");
      if (amountEl) {
        amountEl.textContent = "₱" + Number(data.amount || 0).toLocaleString();
      }

      if (servicesEl) {
        servicesEl.innerHTML = "";
        String(data.services || "")
          .split(",")
          .forEach(function (item) {
            item = item.trim();
            if (!item) return;
            var span = document.createElement("span");
            span.className =
              "inline-flex px-3 py-1.5 rounded-full text-sm bg-ozzy-soft border border-pink-100 text-ozzy-ink";
            span.textContent = item;
            servicesEl.appendChild(span);
          });
      }

      var set = function (id, val) {
        var el = document.getElementById(id);
        if (el) el.textContent = val || "—";
      };
      set("modal-date", data.event_date);
      var timeLabel = data.time_label;
      if (!timeLabel && data.event_time) {
        timeLabel = data.event_time_end
          ? data.event_time + " – " + data.event_time_end
          : data.event_time;
      }
      set("modal-time", timeLabel);
      set("modal-location", data.event_location);
      set("modal-name", data.full_name);
      set("modal-phone", data.contact_number);
      set("modal-email", data.email);
      var referral = data.referral_source || "—";
      if (data.referral_source === "Other" && data.referral_other_text) {
        referral += " — " + data.referral_other_text;
      }
      set("modal-referral", referral);
      set("modal-created", data.created_at);
      set("modal-reviewed", data.reviewed_at);

      if (adminActions && approveForm && rejectForm) {
        if (isAdmin && data.status === "pending") {
          adminActions.classList.remove("hidden");
          approveForm.action = "/admin/bookings/" + data.id + "/approve";
          rejectForm.action = "/admin/bookings/" + data.id + "/reject";
        } else {
          adminActions.classList.add("hidden");
        }
      }

      modal.classList.add("is-open");
      modal.classList.remove("hidden");
      modal.setAttribute("aria-hidden", "false");
      document.body.style.overflow = "hidden";
    }

    function closeModal() {
      modal.classList.remove("is-open");
      modal.classList.add("hidden");
      modal.setAttribute("aria-hidden", "true");
      document.body.style.overflow = "";
    }

    document.addEventListener("click", function (e) {
      var btn = e.target.closest("[data-booking-view]");
      if (btn) {
        e.preventDefault();
        e.stopPropagation();
        var id = btn.getAttribute("data-booking-id");
        openModal(bookingsById[id]);
        return;
      }
      if (e.target.closest("[data-modal-close]")) {
        closeModal();
      }
    });

    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && modal.classList.contains("is-open")) closeModal();
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initBookingModal);
  } else {
    initBookingModal();
  }
})();
