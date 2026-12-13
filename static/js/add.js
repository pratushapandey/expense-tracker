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

    if (!$('scan')) return;
    // Shrinking the photo first makes it quick to send, and drops the place and time stored inside it.
    async function shrink(file) {
        const image = await createImageBitmap(file), scale = Math.min(1, 1600 / Math.max(image.width, image.height));
        const canvas = document.createElement('canvas');
        canvas.width = Math.round(image.width * scale);
        canvas.height = Math.round(image.height * scale);
        canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
        return new Promise(done => canvas.toBlob(done, 'image/jpeg', 0.85));
    }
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
