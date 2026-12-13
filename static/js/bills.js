// Bills: tap a day on the calendar to fill in the form and find the bills due then.
(() => {
    const form = $('bill-form');
    const { name, amount, due_day: due } = form.elements;
    const days = [...$('calendar').querySelectorAll('button')];
    const cards = [...document.querySelectorAll('.bill-card')];

    function draw() {
        const shown = Math.min(Number(due.value), days.length); // day 31 lands on the last day
        days.forEach(d => d.setAttribute('aria-pressed', String(Number(d.dataset.day) === shown)));
        const paise = readPaise(amount.value);
        $('bill-note').textContent = paise && name.value.trim()
            ? `${rupees(paise)} will be set aside for ${name.value.trim()} each month.` : 'Tap a day on the calendar to set when it\'s due.';
    }

    $('calendar').addEventListener('click', event => {
        const day = event.target.closest('button');
        if (!day) return;
        due.value = day.dataset.day;
        draw();
        cards.forEach(card => card.classList.toggle('is-picked', card.dataset.day === day.dataset.day));
        name.focus({ preventScroll: true });
    });
    document.querySelectorAll('[data-name]').forEach(button => button.addEventListener('click', () => {
        name.value = button.dataset.name;
        amount.focus();
        draw();
    }));
    ['input', 'restored'].forEach(type => form.addEventListener(type, draw));
    draw();
})();
