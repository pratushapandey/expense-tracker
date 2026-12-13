// UPI payments: scan or type a UPI ID, hand the payment to the person's own UPI app,
// then log it as an expense. Cashlume never moves money or sees a UPI PIN.
(() => {
    const $ = id => document.getElementById(id);
    const rupees = n => '₹' + Number(n).toLocaleString('en-IN',
        { minimumFractionDigits: n % 1 ? 2 : 0, maximumFractionDigits: 2 });
    const UPI_ID = /^[a-z0-9._-]{2,256}@[a-z][a-z0-9.-]{1,63}$/i;
    const MAX_AMOUNT = 100000;

    /* ---------------- UPI links ---------------- */

    function readUpiLink(text) {
        let url;
        try { url = new URL(text.trim()); } catch { return null; }
        if (url.protocol !== 'upi:' || !/^\/{0,2}pay\/?$/i.test(url.host + url.pathname)) return null;
        const params = {};
        for (const [key, value] of url.searchParams) params[key.toLowerCase()] = value;
        return UPI_ID.test(params.pa || '') ? params : null;
    }

    // Some UPI apps do not decode "+" or "%40", so spaces become %20 and @ stays as it is.
    function writeUpiLink(params) {
        return 'upi://pay?' + Object.entries(params).filter(([, v]) => v)
            .map(([k, v]) => k + '=' + encodeURIComponent(v).replace(/%40/g, '@')).join('&');
    }

    function readAmount(input) {
        const value = input.value.trim().replace(/,/g, '');
        if (!/^\d+(\.\d{1,2})?$/.test(value)) return null;
        const amount = Number(value);
        return amount > 0 && amount <= MAX_AMOUNT ? amount : null;
    }

    function showError(id, message) {
        $(id).textContent = message || '';
        $(id).hidden = !message;
    }

    /* ---------------- Tabs ---------------- */

    const tabs = [...document.querySelectorAll('[data-tab]')];

    function openTab(name) {
        tabs.forEach(t => t.setAttribute('aria-pressed', String(t.dataset.tab === name)));
        document.querySelectorAll('[data-panel]').forEach(p => { p.hidden = p.dataset.panel !== name; });
        if (name !== 'scan') stopCamera();
    }
    tabs.forEach(t => t.addEventListener('click', () => {
        if (t.dataset.tab === 'pay') forgetScan();
        openTab(t.dataset.tab);
    }));

    function forgetScan() {
        scanned = null;
        $('pay-scan').value = '';
        $('pay-amount').readOnly = false;
    }

    /* ---------------- Scanner ---------------- */

    const camera = $('camera');
    let stream = null;
    let scanned = null; // everything in the scanned QR, so merchant details are kept
    let detector = null;
    let cameraRequest = 0;

    async function getDetector() {
        if (detector) return detector;
        if (!('BarcodeDetector' in window)) return null;
        const formats = await BarcodeDetector.getSupportedFormats();
        if (!formats.includes('qr_code')) return null;
        detector = new BarcodeDetector({ formats: ['qr_code'] });
        return detector;
    }

    function stopCamera() {
        cameraRequest++;
        if (stream) stream.getTracks().forEach(t => t.stop());
        stream = null;
        camera.srcObject = null;
        $('scanner').classList.remove('is-on');
        $('camera-toggle').textContent = 'Start camera';
    }

    function useCode(text) {
        const params = readUpiLink(text);
        if (!params) {
            showError('scan-error', "That QR code isn't a UPI payment code.");
            return false;
        }
        showError('scan-error');
        scanned = params;
        $('pay-scan').value = text; // survives signing in, unlike the variable
        $('pay-id').value = params.pa;
        $('pay-name').value = params.pn || '';
        $('pay-note').value = params.tn || '';
        $('pay-amount').value = Number(params.am) > 0 ? params.am : '';
        // A QR that sets its own amount is a bill, so it should not be edited.
        $('pay-amount').readOnly = Number(params.am) > 0;
        openTab('pay');
        $(Number(params.am) > 0 ? 'pay-submit' : 'pay-amount').focus();
        return true;
    }

    async function startCamera() {
        showError('scan-error');
        const request = ++cameraRequest;
        if (!await getDetector()) {
            showError('scan-error', "This browser can't scan QR codes. Use Chrome on Android, or enter the UPI ID instead.");
            return;
        }
        if (!navigator.mediaDevices) {
            showError('scan-error', 'The camera only works on a secure (https) page. Upload a QR image instead.');
            return;
        }
        let opened;
        try {
            opened = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
        } catch (error) {
            showError('scan-error', error.name === 'NotAllowedError'
                ? 'Camera access is blocked. Allow it in your browser settings, or upload a QR image.'
                : "We couldn't start a camera. Upload a QR image or enter the UPI ID.");
            return;
        }
        if (request !== cameraRequest) { // the person left this tab while deciding
            opened.getTracks().forEach(t => t.stop());
            return;
        }
        stream = opened;
        camera.srcObject = stream;
        await camera.play().catch(() => {});
        $('scanner').classList.add('is-on');
        $('camera-toggle').textContent = 'Stop camera';

        while (request === cameraRequest) {
            try {
                const [code] = await detector.detect(camera);
                if (request !== cameraRequest) return;
                if (code && useCode(code.rawValue)) return;
            } catch { /* the first frames may not be ready yet */ }
            await new Promise(done => setTimeout(done, 200));
        }
    }

    $('camera-toggle').addEventListener('click', () => (stream ? stopCamera() : startCamera()));
    document.addEventListener('visibilitychange', () => { if (document.hidden) stopCamera(); });

    $('qr-file').addEventListener('change', async event => {
        const [file] = event.target.files;
        event.target.value = '';
        if (!file) return;
        stopCamera();
        if (!await getDetector()) {
            showError('scan-error', "This browser can't read QR codes. Enter the UPI ID instead.");
            return;
        }
        try {
            const [code] = await detector.detect(await createImageBitmap(file));
            if (code) useCode(code.rawValue);
            else showError('scan-error', 'No QR code found in that image. Try a clearer or closer picture.');
        } catch {
            showError('scan-error', "We couldn't open that image. Try a PNG or JPG.");
        }
    });

    /* ---------------- Pay ---------------- */

    const form = $('pay-form');

    // Before money leaves, say what this payment does to the person's budget.
    async function showVerdict(amount) {
        const verdict = $('checkout-verdict');
        verdict.hidden = true;
        const asked = current;
        try {
            const answer = await (await fetch('/check?amount=' + amount.toFixed(2))).json();
            if (asked !== current) return; // a newer payment is on screen
            verdict.textContent = answer.message;
            verdict.dataset.level = answer.level;
            verdict.hidden = false;
        } catch { /* the check is a bonus, so never block the payment */ }
    }

    let current = null;

    // Typing a different UPI ID means the scanned details no longer apply.
    $('pay-id').addEventListener('input', forgetScan);

    form.addEventListener('submit', event => {
        event.preventDefault();
        const id = $('pay-id').value.trim();
        const amount = readAmount($('pay-amount'));
        if (!UPI_ID.test(id)) { showError('pay-error', 'Enter a valid UPI ID, such as name@bank.'); $('pay-id').focus(); return; }
        if (!amount) { showError('pay-error', 'Enter an amount between ₹0.01 and ₹1,00,000.'); $('pay-amount').focus(); return; }
        showError('pay-error');

        if (askToSignIn(form)) return;

        current = {
            id,
            name: $('pay-name').value.trim() || id,
            amount,
            note: $('pay-note').value.trim(),
            category: new FormData(form).get('category'),
        };
        const link = writeUpiLink({
            ...scanned,
            pa: id,
            pn: $('pay-name').value.trim(),
            am: amount.toFixed(2),
            cu: 'INR',
            tn: current.note,
        });
        try { QR.draw($('checkout-qr'), link); } catch {
            showError('pay-error', 'Those details are too long for a QR code. Try a shorter note.');
            return;
        }
        $('checkout-app').href = link;
        $('checkout-amount').textContent = rupees(amount);
        $('checkout-name').textContent = current.name;
        $('checkout-id').textContent = id;
        $('checkout').showModal();
        showVerdict(amount);
        askForPlace(current);
    });

    $('checkout-cancel').addEventListener('click', () => $('checkout').close());
    $('checkout-done').addEventListener('click', () => {
        const log = $('log-form').elements;
        log.amount.value = current.amount.toFixed(2);
        log.category.value = current.category;
        log.note.value = [current.name, current.note].filter(Boolean).join(', ').slice(0, 80);
        log.account.value = $('pay-account')?.value || '';
        log.lat.value = current.place?.lat ?? '';
        log.lng.value = current.place?.lng ?? '';
        $('log-form').submit();
    });

    // Back from signing in: show the form that was filled in, with any scanned QR details.
    form.addEventListener('restored', () => {
        scanned = readUpiLink($('pay-scan').value);
        $('pay-amount').readOnly = Number(scanned?.am) > 0;
        openTab('pay');
    });
    $('receive-form').addEventListener('restored', () => openTab('receive'));

    /* ---------------- Receive ---------------- */

    $('receive-form').addEventListener('submit', event => {
        event.preventDefault();
        const id = $('receive-id').value.trim();
        const hasAmount = $('receive-amount').value.trim() !== '';
        const amount = readAmount($('receive-amount'));
        $('receive-result').hidden = true;
        if (!UPI_ID.test(id)) { showError('receive-error', 'Enter a valid UPI ID, such as name@bank.'); return; }
        if (hasAmount && !amount) { showError('receive-error', 'Enter an amount up to ₹1,00,000, or leave it empty.'); return; }
        showError('receive-error');
        if (askToSignIn(event.target)) return;
        const name = $('receive-name').value.trim();
        QR.draw($('receive-qr'), writeUpiLink({ pa: id, pn: name, am: amount ? amount.toFixed(2) : '', cu: 'INR' }));
        $('receive-caption').textContent = `Pay ${amount ? rupees(amount) + ' to ' : ''}${name || id}`;
        $('receive-download').href = $('receive-qr').toDataURL('image/png');
        $('receive-result').hidden = false;
    });
})();
