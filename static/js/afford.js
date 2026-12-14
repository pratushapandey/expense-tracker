// Can I afford it? The whole page takes on the mood of the answer.
(() => {
    const page = $('afford-page');
    const input = $('afford-amount');
    const ready = 'left' in page.dataset;
    const guest = document.body.hasAttribute('data-guest');
    const left = Number(page.dataset.left), today = Number(page.dataset.today);
    const WORDS = { yes: 'Yes', careful: 'Careful', no: 'Not this month' };
    let request = 0;

    function show(level, message) {
        page.dataset.level = level;
        $('answer-word').textContent = WORDS[level] || '';
        $('answer-text').textContent = message.replace(/^(Yes|Not this month)\. /, ''); // already said in big letters
    }

    async function check() {
        const paise = readPaise(input.value);
        const asked = ++request;
        $('before-after')?.classList.toggle('is-on', Boolean(paise));
        if (!paise) { show('info', input.value ? amountProblem(input.value, 'Enter an amount above zero.') : 'Type a price or tap one. The page gives you the answer.'); return; }
        if (guest) { show('info', 'Press "Check it" to test this against your own budget.'); return; }
        if (ready) {
            const part = (after, before) => (before > 0 ? Math.max(0, after / before) * 100 : 0) + '%';
            $('today-bar').style.width = part(today - paise, today);
            $('month-bar').style.width = part(left - paise, left);
            $('today-after').textContent = today - paise >= 0 ? rupees(today - paise) : `${rupees(paise - Math.max(0, today))} over`;
            $('month-after').textContent = left - paise >= 0 ? rupees(left - paise) : `${rupees(paise - Math.max(0, left))} over`;
            $('log-it').href = '/expenses/add?amount=' + paise / 100;
        }
        try {
            const answer = await (await fetch('/check?amount=' + paise / 100)).json();
            if (asked === request) show(answer.level, answer.message);
        } catch {
            if (asked === request) show('info', "We couldn't check that. Try again.");
        }
    }

    let timer;
    input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(check, 180); });
    document.querySelectorAll('[data-price]').forEach(button => button.addEventListener('click', () => {
        input.value = Number(button.dataset.price).toLocaleString('en-IN');
        check();
    }));
    $('afford').addEventListener('submit', event => { event.preventDefault(); check(); });
    $('afford').addEventListener('restored', check);
    if (input.value) check();
})();
