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

    // The category for a name they've used before, unless they've already picked one here.
    let picked = false, wait, latest = 0;
    const WHY = { yours: 'Same category as last time.', similar: 'Picked from similar expenses you logged.', common: 'Picked from the name. Change it if it\'s wrong.', learned: 'A guess, learned from similar names. Change it if it\'s wrong.' };
    form.addEventListener('change', event => { if (event.target.name === 'category') { picked = true; $('category-why').textContent = ''; } });
    note.addEventListener('input', () => {
        clearTimeout(wait);
        if (picked) return;
        wait = setTimeout(async () => {
            const round = ++latest, name = note.value.trim();
            if (name.length < 3) { $('category-why').textContent = ''; return; }
            try {
                const { category, why } = await (await fetch('/expenses/category?note=' + encodeURIComponent(name))).json();
                if (round !== latest || picked) return;
                if (category) { form.elements.category.value = category; draw(); }
                $('category-why').textContent = category ? WHY[why] : '';
            } catch { /* they can pick it themselves */ }
        }, 350);
    });

    if (!$('scan')) return;
    $('photo').addEventListener('change', async event => {
        const [file] = event.target.files, status = $('scan-status');
        event.target.value = '';
        if (!file) return;
        status.textContent = 'Reading your receipt…';
        let photo;
        try { photo = await shrink(file); } catch { status.textContent = "We couldn't open that photo. Try a JPG or PNG."; return; }
        const data = new FormData();
        data.set('csrf_token', form.elements.csrf_token.value);
        data.set('photo', photo, 'receipt.jpg');
        try {
            const found = await (await fetch($('scan').dataset.url, { method: 'POST', body: data })).json();
            if (found.error) { status.textContent = found.error; return; }
            amount.value = found.amount % 100 ? (found.amount / 100).toFixed(2) : found.amount / 100;
            note.value = found.note;
            if (found.date) date.value = found.date;
            form.elements.category.value = found.category;
            status.textContent = 'Filled in below. Check it, then press Add expense.';
            draw();
        } catch { status.textContent = "We couldn't read that. Type it in instead."; }
    });
})();
