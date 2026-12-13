// Future simulator: monthly saving with growth, shown in today's prices as well.
(() => {
    const read = id => (/^0*$/.test($(id).value.trim()) ? 0 : readPaise($(id).value) || 0);
    const years = n => `${n} year${n === 1 ? '' : 's'}`;

    function draw() {
        const cut = Number($('cut').value), growth = Number($('growth').value), rise = Number($('inflation').value), length = Number($('length').value);
        const earned = read('earned'), spent = read('spent') * (1 - cut / 100), start = read('start');
        const monthly = Math.max(0, earned - spent), rate = growth / 1200;
        let total = start, put = start;
        const points = [];
        for (let month = 1; month <= length * 12; month++) {
            total = total * (1 + rate) + monthly; put += monthly;
            if (month % 12 === 0) points.push({ total, put });
        }
        const tidy = paise => rupees(Math.round(paise / 100) * 100);
        const peak = Math.max(total, 1);
        $('cut-text').textContent = cut + '%'; $('growth-text').textContent = growth + '%'; $('inflation-text').textContent = rise + '%';
        $('length-text').textContent = $('years-text').textContent = years(length);
        $('future-total').textContent = tidy(total);
        $('future-note').textContent = earned <= spent
            ? "You'd spend everything you earn, so only what you've already saved can grow. Try cutting back a little more."
            : `That's ${tidy(monthly)} saved a month. With prices rising ${rise}% a year, it would buy what ${tidy(total / (1 + rise / 100) ** length)} buys today.`;
        $('years').replaceChildren(...points.map((point, i) => {
            const bar = document.createElement('div');
            bar.tabIndex = 0;
            bar.setAttribute('role', 'img');
            bar.setAttribute('aria-label', `Year ${i + 1}: ${tidy(point.total)}, of which ${tidy(point.put)} put in`);
            const marked = length <= 10 || (i + 1) % 5 === 0;
            bar.innerHTML = `<span><i style="height:${(point.total - point.put) / peak * 100}%"></i><s style="height:${point.put / peak * 100}%"></s></span><b>${marked ? i + 1 : ''}</b><em>Year ${i + 1}<br><strong>${tidy(point.total)}</strong><br>${tidy(point.put)} put in</em>`;
            return bar;
        }));

        // Goals hold up to one crore rupees.
        const target = Math.min(1e9, Math.max(100, Math.round(total / 100) * 100)), due = new Date();
        due.setDate(1); due.setFullYear(due.getFullYear() + length);
        const form = $('future-goal').elements;
        form.target.value = target / 100;
        form.due.value = `${due.getFullYear()}-${String(due.getMonth() + 1).padStart(2, '0')}-01`;
        $('goal-text').textContent = `Save towards ${rupees(target)} by ${due.getFullYear()}${total > 1e9 ? ', the most one goal can hold' : ''}.`;
    }
    $('future-form').addEventListener('input', draw);
    $('future-form').addEventListener('submit', event => event.preventDefault());
    draw();
})();
