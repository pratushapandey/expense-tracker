// Settings: ask for the password only when the email address changes.
(() => {
    const email = $('email'), box = $('confirm-email');
    const fit = () => {
        const changed = email.value.trim().toLowerCase() !== email.dataset.now.toLowerCase();
        box.hidden = !changed;
        box.querySelector('input').required = changed;
    };
    email.addEventListener('input', fit);
    fit();
})();
