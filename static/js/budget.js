// Budget: sliders share the month out between categories.
(() => {
    const form = $('limits-form');
    const cards = [...document.querySelectorAll('.limit-card')];

    function draw() {
        const monthly = readPaise(form.elements.monthly_budget.value) || 0;
        let given = 0;
        const limits = cards.map(card => {
            const limit = readPaise(form.elements['limit_' + card.dataset.name].value) || 0;
            const spent = Number(card.dataset.spent);
            given += limit;
            const note = card.querySelector('p b');
            note.textContent = limit && spent ? (spent > limit ? `⚠ ${rupees(spent - limit)} over` : `${rupees(limit - spent)} left`) : '';
            card.classList.toggle('is-over', limit > 0 && spent > limit);
            card.classList.toggle('is-set', limit > 0);
            return limit;
        });
        const whole = Math.max(monthly, given, 1);
        cards.forEach((card, i) => {
            const part = document.querySelector(`[data-part="${card.dataset.name}"]`);
            part.style.width = limits[i] / whole * 100 + '%';
            part.classList.toggle('is-thin', limits[i] / whole * $('jar').clientWidth < 90);
        });
        const over = monthly > 0 && given > monthly;
        $('jar').classList.toggle('is-over', over);
        $('jar-text').textContent = !monthly ? 'Set your monthly amount, then share it out below.'
            : over ? `⚠ Your limits add up to ${rupees(given - monthly)} more than your budget.`
            : `${rupees(given)} shared out, ${rupees(monthly - given)} free for anything.`;
    }
    ['input', 'change', 'restored'].forEach(type => form.addEventListener(type, draw));
    draw();
})();
