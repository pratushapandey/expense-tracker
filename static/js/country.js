// Country and mobile number: the calling code and example follow the country, and typing a number
// with its own code, such as +44..., picks the country. Names are shown in the chosen language.
(() => {
    const country = document.getElementById('country'), phone = document.getElementById('phone');
    const chosen = () => country.selectedOptions[0].dataset;
    const fit = () => {
        document.getElementById('dial').textContent = chosen().dial;
        phone.placeholder = chosen().example;
    };

    const lang = document.documentElement.lang;
    if (lang !== 'en' && Intl.DisplayNames) {
        const names = new Intl.DisplayNames([lang], { type: 'region' }), now = country.value;
        const options = [...country.options];
        options.forEach(option => { option.textContent = `${names.of(option.value)} (${option.dataset.dial})`; });
        country.append(...options.sort((a, b) => a.textContent.localeCompare(b.textContent, lang)));
        country.value = now;
    }

    const MAIN = { '+1': 'US', '+7': 'RU', '+39': 'IT', '+44': 'GB', '+47': 'NO', '+61': 'AU', '+212': 'MA', '+262': 'RE', '+290': 'SH', '+358': 'FI', '+590': 'GP', '+599': 'CW' };
    phone.addEventListener('change', () => {
        const typed = phone.value.replace(/[^+\d]/g, '');
        if (!typed.startsWith('+')) return;
        const match = [...country.options].filter(option => typed.startsWith(option.dataset.dial))
            .sort((a, b) => b.dataset.dial.length - a.dataset.dial.length)[0];
        if (!match) return;
        if (chosen().dial !== match.dataset.dial) country.value = MAIN[match.dataset.dial] || match.value;
        phone.value = typed.slice(match.dataset.dial.length);
        fit();
    });
    country.addEventListener('change', fit);
    fit();
})();
