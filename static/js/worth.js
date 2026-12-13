// Net worth: show only the boxes a type needs, and see what paying extra does to a loan.
(() => {
    const kind = $('kind'), form = $('holding-form');
    function fit() {
        const option = kind.selectedOptions[0], owed = option.hasAttribute('data-owed');
        form.querySelectorAll('[data-for="owed"]').forEach(node => { node.hidden = !owed; });
        form.querySelector('[data-for="card"]').hidden = option.value !== 'Credit card';
        $('value-label').textContent = owed ? 'Left to pay' : 'Value today';
    }
    kind.addEventListener('change', fit);
    form.addEventListener('restored', fit);
    fit();

    // The same steps as the server: interest is added each month, then the payment comes off.
    function payoff(balance, rate, emi) {
        let months = 0, interest = 0;
        while (balance > 0) {
            const charge = Math.round(balance * rate / 120000);
            if (emi <= charge || months >= 600) return null;
            balance += charge - emi; interest += charge; months++;
        }
        return { months, interest };
    }
    document.querySelectorAll('.loan[data-balance]').forEach(card => {
        const [balance, rate, emi] = ['balance', 'rate', 'emi'].map(key => Number(card.dataset[key]));
        const slider = card.querySelector('.slider'), result = card.querySelector('[data-result]');
        const first = result.textContent, base = payoff(balance, rate, emi);
        slider.addEventListener('input', () => {
            const extra = slider.value * 100, now = payoff(balance, rate, emi + extra);
            card.querySelector('[data-extra]').textContent = rupees(extra);
            if (!extra || !now) { result.textContent = first; return; }
            const end = new Date(); end.setDate(1); end.setMonth(end.getMonth() + now.months);
            const saved = base ? ` You'd finish ${base.months - now.months} month${base.months - now.months === 1 ? '' : 's'} sooner and save ${rupees(base.interest - now.interest)} in interest.` : '';
            result.textContent = `Clear by ${end.toLocaleString('en-IN', { month: 'long', year: 'numeric' })}.${saved}`;
        });
    });
})();
