// Recurring payments: switch between day, month and year, and untick payments to see the saving.
(() => {
    const cards = [...document.querySelectorAll('.repeat')].map(node => ({
        node, yearly: Number(node.dataset.yearly), box: node.querySelector('input'), cost: node.querySelector('[data-cost]'),
    }));
    const shares = [...document.querySelectorAll('[data-share]')];
    const whole = (paise, share) => rupees(Math.round(paise / share / 100) * 100);

    function draw() {
        const button = shares.find(b => b.getAttribute('aria-pressed') === 'true');
        const share = Number(button.dataset.share);
        const sum = list => list.reduce((total, card) => total + card.yearly, 0);
        const dropped = cards.filter(card => !card.box.checked);
        cards.forEach(card => {
            card.cost.textContent = whole(card.yearly, share);
            card.node.classList.toggle('is-off', !card.box.checked);
        });
        $('repeat-total').textContent = whole(sum(cards) - sum(dropped), share);
        $('repeat-per').textContent = button.textContent.toLowerCase();
        $('repeat-note').textContent = dropped.length
            ? `Without ${dropped.length === 1 ? 'it' : 'them'} you'd save ${whole(sum(dropped), 1)} a year. Cancel with the company itself; nothing changes here.`
            : 'Untick a payment below to see what cancelling it would save.';
    }

    shares.forEach(button => button.addEventListener('click', () => {
        shares.forEach(other => other.setAttribute('aria-pressed', String(other === button)));
        draw();
    }));
    cards.forEach(card => card.box.addEventListener('change', draw));
    draw();
})();
