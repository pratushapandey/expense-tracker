// Accounts: a card that fills itself in as you type, and balances that refresh while the page is open.
(() => {
    const form = $('account-form'), page = $('accounts');

    function draw() {
        const { kind, bank, last4, name, value } = form.elements, card = kind.value === 'Credit card';
        const title = bank.value.trim();
        $('card-only').hidden = !card;
        $('account-value-label').textContent = card ? 'You owe now' : 'Balance now';
        $('preview').classList.toggle('is-credit', card);
        $('preview').dataset.tone = title.length % 4;
        $('preview-bank').textContent = title || 'Your bank';
        $('preview-kind').textContent = kind.value;
        $('preview-digits').textContent = '•••• ' + (last4.value || '••••');
        $('preview-name').textContent = name.value.trim() || title || 'Nickname';
        $('preview-label').textContent = card ? 'You owe' : 'Balance';
        $('preview-value').textContent = rupees(readPaise(value.value) || 0);
    }
    ['input', 'change', 'restored'].forEach(type => form.addEventListener(type, draw));
    draw();

    if (!page.dataset.poll) return;
    function put(selector, text) {
        const node = page.querySelector(selector);
        if (!node || node.textContent === text) return;
        node.textContent = text;
        if (!calm) node.animate([{ transform: 'scale(1.12)' }, { transform: 'none' }], 450);
    }
    async function refresh() {
        if (document.hidden) return;
        try {
            const answer = await fetch(page.dataset.poll);
            if (!answer.ok || answer.redirected) return; // signed out, so leave the page as it is
            const { items, total } = await answer.json();
            for (const item of items) {
                put(`[data-live="${item.id}"]`, rupees(item.value));
                const bar = page.querySelector(`[data-used="${item.id}"]`);
                if (bar) { bar.style.width = Math.min(item.used, 100) + '%'; put(`[data-used-text="${item.id}"]`, String(item.used)); }
            }
            for (const key in total) put(`[data-total="${key}"]`, rupees(total[key]));
        } catch { /* offline for a moment, so try again later */ }
    }
    setInterval(refresh, 10000);
    document.addEventListener('visibilitychange', refresh);
})();
