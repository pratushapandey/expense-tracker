// Safe to spend: today's ring, the "what if" slider and the month strip.
(() => {
    const range = $('what-range');
    if (!range) return;
    const { left, today, daily, after } = Object.fromEntries(
        Object.entries($('safe').dataset).map(([key, value]) => [key, Number(value)]));

    function draw() {
        const extra = Number(range.value) * 100;
        $('what-amount').textContent = rupees(extra);
        $('safe-ring').style.strokeDashoffset = 100 - (daily ? Math.max(0, Math.min(1, (today - extra) / daily)) * 100 : 0);
        const result = $('what-result');
        if (left <= 0) { result.textContent = "There's nothing left in this month's budget."; return; }
        if (!after) { result.textContent = `You'd finish the month with ${rupees(left - extra)} left over.`; return; }
        result.textContent = extra
            ? `You'd have ${rupees(perDay(left - extra, after))} a day from tomorrow, instead of ${rupees(perDay(left, after))}.`
            : `Drag to see what it does to the rest of your month. Spend nothing more and you'll have ${rupees(perDay(left, after))} a day.`;
    }
    range.addEventListener('input', draw);
    requestAnimationFrame(draw);

    const read = $('day-read');
    const hint = read.textContent;
    document.querySelectorAll('.month-strip button').forEach(day => {
        const show = () => { read.textContent = day.dataset.read; };
        ['pointerenter', 'focus', 'click'].forEach(type => day.addEventListener(type, show));
    });
    document.querySelector('.month-strip').addEventListener('pointerleave', () => { read.textContent = hint; });
})();
