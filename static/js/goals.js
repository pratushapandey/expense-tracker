// Savings goals: a monthly plan while you type, and the emergency fund calculator.
(() => {
    const form = $('goal-form');
    const { name, target, due } = form.elements;

    function plan() {
        const paise = readPaise(target.value);
        let text = 'Add a date to see how much to save each month.';
        if (paise && due.value) {
            const now = new Date(), end = new Date(due.value + 'T00:00');
            // The same count as the server: this month is included.
            const months = Math.max(1, (end.getFullYear() - now.getFullYear()) * 12 + end.getMonth() - now.getMonth() + (end.getDate() >= now.getDate()));
            text = `Save ${rupees(Math.ceil(paise / months / 100) * 100)} a month for ${months} month${months === 1 ? '' : 's'}.`;
        }
        $('goal-note').textContent = text;
    }

    function fund() {
        const months = Number($('cover').value);
        const paise = (readPaise($('need').value) || 0) * months;
        $('cover-text').textContent = `${months} month${months === 1 ? '' : 's'}`;
        $('fund').textContent = rupees(paise);
        return paise;
    }

    document.querySelectorAll('[data-idea]').forEach(button => button.addEventListener('click', () => { name.value = button.dataset.idea; target.focus(); }));
    $('use-fund').addEventListener('click', () => {
        name.value = 'Emergency fund';
        target.value = fund() / 100 || '';
        plan();
        form.scrollIntoView({ behavior: calm ? 'auto' : 'smooth', block: 'center' });
        target.focus({ preventScroll: true });
    });
    ['input', 'restored'].forEach(type => form.addEventListener(type, plan));
    [$('need'), $('cover')].forEach(input => input.addEventListener('input', fund));
    plan();
    fund();
})();
