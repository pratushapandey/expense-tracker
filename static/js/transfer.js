// Bank transfer: check the details here in the browser, hand them to the person's bank app, then log it.
(() => {
    const form = $('transfer-form'), log = $('log-form').elements;
    const BANKS = { AUBL: 'AU Small Finance Bank', BARB: 'Bank of Baroda', BKID: 'Bank of India', CBIN: 'Central Bank of India', CNRB: 'Canara Bank', FDRL: 'Federal Bank', HDFC: 'HDFC Bank', IBKL: 'IDBI Bank', ICIC: 'ICICI Bank', IDFB: 'IDFC FIRST Bank', IDIB: 'Indian Bank', INDB: 'IndusInd Bank', IOBA: 'Indian Overseas Bank', KKBK: 'Kotak Mahindra Bank', PUNB: 'Punjab National Bank', RATN: 'RBL Bank', SBIN: 'State Bank of India', UBIN: 'Union Bank of India', UCBA: 'UCO Bank', UTIB: 'Axis Bank', YESB: 'YES Bank' };
    let current = null;
    const ifsc = () => $('to-ifsc').value.trim().toUpperCase();

    $('to-ifsc').addEventListener('input', () => { $('to-bank').textContent = BANKS[ifsc().slice(0, 4)] || ''; });

    form.addEventListener('submit', event => {
        event.preventDefault();
        const name = $('to-name').value.trim(), account = $('to-account').value.replace(/\s/g, ''), amount = readPaise($('to-amount').value);
        const [error, box] = !name ? ["Enter the account holder's name.", 'to-name']
            : !/^\d{9,18}$/.test(account) ? ['An account number has 9 to 18 digits.', 'to-account']
            : account !== $('to-again').value.replace(/\s/g, '') ? ["The two account numbers don't match.", 'to-again']
            : !/^[A-Z]{4}0[A-Z0-9]{6}$/.test(ifsc()) ? ['An IFSC has 11 characters, such as HDFC0001234.', 'to-ifsc']
            : !amount ? [amountProblem($('to-amount').value, 'Enter an amount above zero, such as 250 or 99.50.'), 'to-amount'] : [];
        $('transfer-error').textContent = error || '';
        $('transfer-error').hidden = !error;
        if (error) { $(box).focus(); return; }
        if (askToSignIn(form)) return;
        current = { name, amount };
        $('checkout-name').textContent = name;
        $('checkout-amount').textContent = rupees(amount);
        $('copy-list').replaceChildren(...[['Name', name], ['Account number', account], ['IFSC', ifsc()], ['Amount', String(amount / 100)]].map(([label, value]) => {
            const row = document.createElement('li'), text = document.createElement('span'), small = document.createElement('small'), strong = document.createElement('b'), button = document.createElement('button');
            small.textContent = label; strong.textContent = value; strong.translate = false;
            text.append(small, strong);
            button.type = 'button'; button.textContent = 'Copy';
            button.addEventListener('click', async () => {
                try { await navigator.clipboard.writeText(value); button.textContent = 'Copied'; } catch { getSelection().selectAllChildren(strong); }
            });
            row.append(text, button);
            return row;
        }));
        $('checkout').showModal();
        askForPlace(current);
    });
    $('checkout-cancel').addEventListener('click', () => $('checkout').close());
    $('checkout-done').addEventListener('click', () => {
        log.amount.value = (current.amount / 100).toFixed(2);
        log.category.value = $('to-category').value;
        log.note.value = current.name;
        log.account.value = $('to-from')?.value || '';
        log.lat.value = current.place?.lat ?? '';
        log.lng.value = current.place?.lng ?? '';
        $('log-form').submit();
    });
})();
