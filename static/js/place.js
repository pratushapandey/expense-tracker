// The location question before a payment, shared by Pay with UPI and Bank transfer.
// askForPlace(payment) shows it, then reveals #pay-step. An allowed location ends up in payment.place.
const askForPlace = (() => {
    const $ = id => document.getElementById(id);
    let current = null;

    // Asked on every payment, always with a way past it. Only a rough area (about 1 km) leaves the browser.
    const WHY = 'We compare the area with your earlier payments and warn you if this one looks out of place. Only a rough area is saved.';

    function showPlaceStep(title, about, canTry) {
        $('place-step').hidden = false;
        $('pay-step').hidden = true;
        $('place-title').textContent = title;
        $('place-about').textContent = about;
        $('place-on').hidden = !canTry;
    }

    function showPayStep(message, level) {
        $('place-step').hidden = true;
        $('pay-step').hidden = false;
        $('checkout-place').textContent = message || '';
        $('checkout-place').dataset.level = level || '';
        $('checkout-place').hidden = !message;
    }

    async function askForPlace(payment) {
        const asked = current = payment;
        if (!navigator.geolocation || !isSecureContext) { showPayStep(); return; }
        showPlaceStep('Turn on location for this payment', WHY, true);
        let state = 'prompt';
        try { state = (await navigator.permissions.query({ name: 'geolocation' })).state; } catch { /* older browsers just ask */ }
        if (asked === current && state === 'granted') findPlace();
    }

    function findPlace() {
        const asked = current;
        const still = () => asked === current && $('checkout').open && !$('place-step').hidden; // they may have skipped or closed it
        showPlaceStep('Checking your location…', 'If your browser asks, choose Allow.', false);
        navigator.geolocation.getCurrentPosition(async ({ coords }) => {
            if (!still()) return;
            const place = { lat: coords.latitude.toFixed(2), lng: coords.longitude.toFixed(2) };
            const data = new FormData();
            data.set('csrf_token', $('log-form').elements.csrf_token.value);
            data.set('lat', place.lat);
            data.set('lng', place.lng);
            let result = {};
            try { result = await (await fetch($('place-step').dataset.url, { method: 'POST', body: data })).json(); } catch { /* the check is a bonus */ }
            if (!still()) return;
            asked.place = place;
            showPayStep(result.message, result.level);
        }, error => {
            if (!still()) return;
            if (error.code === error.PERMISSION_DENIED) showPlaceStep('Location is blocked', 'To turn it on, allow location for this site in your browser settings, then try again. You can also pay without it.', true);
            else showPlaceStep("We couldn't find your location", "Check that location is on for this device, or pay without it.", true);
        }, { timeout: 10000, maximumAge: 300000 });
    }
    $('place-on').addEventListener('click', findPlace);
    $('place-skip').addEventListener('click', () => showPayStep());
    return askForPlace;
})();
