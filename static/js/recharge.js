// Mobile recharge: the link follows the chosen operator, and "Recharge again" fills the form in.
(() => {
    const form = $('recharge-form');
    const fit = () => { $('operator-link').href = form.querySelector('[name=operator]:checked').dataset.link; };
    form.addEventListener('change', fit);
    form.addEventListener('restored', fit);
    fit();
    document.querySelectorAll('[data-again]').forEach(button => button.addEventListener('click', () => {
        for (const [key, value] of Object.entries(JSON.parse(button.dataset.again))) form.elements[key].value = value;
        fit();
        form.scrollIntoView({ behavior: calm ? 'auto' : 'smooth' });
    }));
})();
