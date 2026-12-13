// Split with friends: a table that seats everyone, and a QR code for each share.
(() => {
    const form = $('split-form');
    const people = $('split-people'), amount = $('split-amount'), upi = $('split-upi');
    const KEY = 'cashlume.upi-id';
    const COLORS = ['#f5b041', '#ff9d76', '#8fd3ff', '#9be3b8', '#ffb3d6'];

    // Friends pay whole paise and any remainder stays with you, as on the server.
    function share() {
        const count = Number(people.value), paise = readPaise(amount.value);
        return Number.isInteger(count) && count >= 2 && count <= 20 && paise >= count ? Math.floor(paise / count) : 0;
    }

    function draw() {
        const count = Math.max(2, Math.min(20, Math.floor(Number(people.value)) || 2));
        $('split-share').textContent = rupees(share());
        const gap = 1.2, size = 100 / count;
        $('table-ring').innerHTML = Array.from({ length: count }, (_, i) =>
            `<circle cx="100" cy="100" r="70" pathLength="100" stroke="${i ? COLORS[(i - 1) % COLORS.length] : '#fff'}" stroke-dasharray="${size - gap} ${100 - size + gap}" stroke-dashoffset="${-(i * size + gap / 2)}"/>`).join('');
        const dots = $('people-dots');
        while (dots.children.length > count) dots.lastChild.remove();
        while (dots.children.length < count) dots.append(document.createElement('i'));
        [...dots.children].forEach((dot, i) => {
            const angle = (i + 0.5) / count * 2 * Math.PI - Math.PI / 2;
            dot.textContent = i ? i + 1 : 'You';
            dot.style.cssText = `left:${50 + 46 * Math.cos(angle)}%;top:${50 + 46 * Math.sin(angle)}%;background:${i ? COLORS[(i - 1) % COLORS.length] : '#fff'}`;
        });
        dots.classList.toggle('is-crowded', count > 10);
    }

    document.querySelectorAll('[data-step]').forEach(button => button.addEventListener('click', () => {
        people.value = Math.max(2, Math.min(20, (Number(people.value) || 2) + Number(button.dataset.step)));
        draw();
    }));

    $('split-show').addEventListener('click', () => {
        const id = upi.value.trim();
        const error = !share() ? 'Enter the total bill first.'
            : !/^[a-z0-9._-]{2,256}@[a-z][a-z0-9.-]{1,63}$/i.test(id) ? 'Enter your UPI ID, such as name@bank.' : '';
        $('split-error').textContent = error;
        $('split-error').hidden = !error;
        if (error) { (share() ? upi : amount).focus(); return; }
        if (askToSignIn(form)) return;
        if (allowsCookies('preferences')) try { localStorage.setItem(KEY, id); } catch { /* only saves retyping */ }
        QR.draw($('split-qr'), `upi://pay?pa=${id}&am=${(share() / 100).toFixed(2)}&cu=INR`);
        $('qr-share').textContent = rupees(share());
        $('split-dialog').showModal();
    });

    if (!document.body.hasAttribute('data-guest')) {
        try { upi.value = localStorage.getItem(KEY) || ''; } catch { /* leave it empty */ }
    }
    ['input', 'restored'].forEach(type => form.addEventListener(type, draw));
    draw();
})();
