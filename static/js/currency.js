// Currency converter: convert as you type, and fill in the expense form to match.
(() => {
    const foreign = $('foreign'), code = $('code'), form = $('currency-form');
    if (!foreign) return;
    function draw() {
        const clean = foreign.value.replace(/,/g, '').trim(), rate = Number(code.selectedOptions[0].dataset.rate);
        const amount = /^\d{1,9}(\.\d{1,2})?$/.test(clean) ? Number(clean) : 0, paise = Math.round(amount * rate * 100);
        $('rupees-out').textContent = rupees(paise);
        $('rate-line').textContent = `1 ${code.value} = ₹${rate.toLocaleString('en-IN', { maximumFractionDigits: rate < 1 ? 4 : 2 })}`;
        form.elements.amount.value = paise ? (paise / 100).toFixed(2) : '';
        form.elements.note.value = amount ? `${code.value} ${clean}` : '';
    }
    foreign.addEventListener('input', draw);
    code.addEventListener('change', draw);
    draw();
})();
