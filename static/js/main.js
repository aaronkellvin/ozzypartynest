const menu = document.querySelector('.menu');
menu.addEventListener('click', () => {
  const opened = menu.closest('header').classList.toggle('open');
  menu.setAttribute('aria-expanded', String(opened));
});
document.querySelector('nav').addEventListener('click', () => {
  menu.closest('header').classList.remove('open');
  menu.setAttribute('aria-expanded', 'false');
});

const slides = document.querySelectorAll('.slides img');
if (slides.length) {
  const dots = document.querySelectorAll('.dots i');
  let index = 0;
  function changePhoto(step) {
    slides[index].hidden = true;
    dots[index].classList.remove('on');
    index = (index + step + slides.length) % slides.length;
    slides[index].hidden = false;
    dots[index].classList.add('on');
  }
  document.querySelector('.forward').onclick = () => changePhoto(1);
  document.querySelector('.back').onclick = () => changePhoto(-1);
}

function describeDay(slots) {
  return slots.length
    ? 'Unavailable: ' + slots.map(slot => slot.label).join(', ') + '.'
    : 'No holds for this date. Rental hours are 8 AM to 10 PM.';
}

const dialog = document.querySelector('dialog');
if (dialog) {
  const rental = document.querySelector('#rental');
  const day = document.querySelector('#check-date');
  const reserve = document.querySelector('#reserve');
  const message = document.querySelector('#availability');
  let requestNumber = 0;
  async function checkDay() {
    const current = ++requestNumber;
    reserve.hidden = true;
    if (!day.value || !day.validity.valid) {
      message.textContent = 'Choose today or a later date.';
      return;
    }
    message.textContent = 'Checking availability…';
    try {
      const response = await fetch('/availability/' + rental.value + '?date=' + day.value);
      if (!response.ok) throw new Error('Could not check availability');
      const data = await response.json();
      if (current !== requestNumber) return;
      message.textContent = data.available ? describeDay(data.slots) : 'No time slots left for this day.';
      reserve.href = '/book/' + rental.value + '?date=' + day.value;
      reserve.hidden = !data.available;
    } catch {
      if (current === requestNumber) message.textContent = 'Could not check availability. Please try again.';
    }
  }
  document.querySelector('#check').onclick = () => {
    dialog.showModal();
    checkDay();
  };
  document.querySelector('#close').onclick = () => dialog.close();
  day.onchange = rental.onchange = checkDay;
}

const form = document.querySelector('#request');
if (form) {
  const {event_date: day, event_time: start, event_time_end: end,
         referral_source: referral, referral_other_text: other} = form.elements;
  const slots = JSON.parse(document.querySelector('#slots').textContent);
  const money = new Intl.NumberFormat('en-PH', {style:'currency', currency:'PHP',maximumFractionDigits:0});
  const total = document.querySelector('#total');
  const quantities = [...form.querySelectorAll('[data-price]')];

  function updateBooking() {
    const holds = slots[day.value] || [];
    const now = new Date(Date.now() + 8 * 3600000).toISOString();
    const isPast = time => day.value + 'T' + time <= now.slice(0, 16);
    const overlaps = (a, b) => holds.some(slot => a < slot.end && b > slot.start);
    for (const option of start.options) {
      if (!option.value) continue;
      option.disabled = !day.value || isPast(option.value) ||
        holds.some(slot => slot.start <= option.value && option.value < slot.end);
    }
    if (start.selectedOptions[0]?.disabled) start.value = '';
    for (const option of end.options) {
      if (!option.value) continue;
      option.disabled = !start.value || option.value <= start.value || overlaps(start.value, option.value);
    }
    if (end.selectedOptions[0]?.disabled) end.value = '';
    end.disabled = !start.value;
    const allTaken = [...start.options].slice(1).every(option => option.disabled);
    document.querySelector('#availability').textContent = !day.value ? '' :
      allTaken ? 'No slots left. Pick another date.' : describeDay(holds);
    document.querySelector('#slot').textContent = day.value && start.value && end.value
      ? [day.value, start.selectedOptions[0].text, end.selectedOptions[0].text].join(' · ')
      : 'Choose a date and time';
    const amount = quantities.reduce((sum, input) =>
      sum + Number(input.dataset.price) * Math.max(0, Number(input.value)), Number(total.dataset.base));
    total.textContent = money.format(amount);
    other.hidden = referral.value !== 'Other';
    other.required = !other.hidden;
    form.querySelector('button').disabled = !amount || (day.value && allTaken);
  }
  form.addEventListener('input', updateBooking);
  window.addEventListener('pageshow', updateBooking);
  updateBooking();
}