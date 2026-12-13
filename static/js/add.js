// Add an expense: quick amounts and a receipt that fills itself in.
(() => {
    const form = $('expense-form');
    const { amount, note, date } = form.elements;

    function draw() {
        const chosen = form.querySelector('[name=category]:checked');
        $('receipt-amount').textContent = rupees(readPaise(amount.value) || 0);
        $('receipt-note').textContent = note.value.trim() || 'Something nice';
        $('receipt-category').textContent = chosen.value;
        $('receipt-date').textContent = date.value
            ? new Date(date.value + 'T00:00').toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' }) : '';
        $('receipt-icon').replaceChildren(chosen.nextElementSibling.querySelector('svg').cloneNode(true));
        $('receipt').style.setProperty('--c', chosen.parentElement.style.getPropertyValue('--c'));
        document.querySelectorAll('[data-day]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.day === date.value)));
    }

    document.querySelectorAll('[data-add]').forEach(button => button.addEventListener('click', () => {
        const step = Number(button.dataset.add) * 100;
        const total = step ? (readPaise(amount.value) || 0) + step : 0;
        amount.value = total ? (total % 100 ? (total / 100).toFixed(2) : total / 100) : '';
        draw();
    }));
    document.querySelectorAll('[data-day]').forEach(button => button.addEventListener('click', () => { date.value = button.dataset.day; draw(); }));
    document.querySelectorAll('[data-add-tag]').forEach(button => button.addEventListener('click', () => {
        const tags = form.elements.tags, used = tags.value.toLowerCase().split(/[\s,#]+/).filter(Boolean);
        if (!used.includes(button.dataset.addTag)) tags.value = [...used, button.dataset.addTag].join(', ');
    }));
    ['input', 'change', 'restored'].forEach(type => form.addEventListener(type, draw));
    draw();
})();
