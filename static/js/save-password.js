// Offers to save the password in the browser's own password manager, once the password is known to be right.
// Where the browser has no way to be asked (Firefox, Safari), the form is sent as usual and the browser offers by itself.
(() => {
    const form = document.querySelector('[data-save-password]');
    if (!form || !window.PasswordCredential || !navigator.credentials) return;

    form.addEventListener('submit', async event => {
        event.preventDefault();
        const button = form.querySelector('[type=submit]');
        if (button.disabled) return;
        button.disabled = true;
        const { email, password, name } = form.elements;
        let reply;
        try { reply = await fetch(form.action, { method: 'POST', body: new FormData(form), headers: { 'X-Sign-In': '1' } }); }
        catch { button.disabled = false; return form.submit(); } // the browser shows its own "offline" page
        if (reply.headers.get('Content-Type')?.includes('json')) {
            const { next } = await reply.json();
            try { await navigator.credentials.store(new PasswordCredential({ id: email.value, password: password.value, name: name?.value || email.value })); }
            catch { /* saving is optional */ }
            location.href = next;
            return;
        }
        const problem = new DOMParser().parseFromString(await reply.text(), 'text/html').querySelector('.auth-error')?.textContent.trim();
        button.disabled = false;
        if (!problem) { location.reload(); return; }
        let box = form.parentElement.querySelector('.auth-error');
        if (!box) {
            box = document.createElement('div');
            box.className = 'auth-error';
            box.setAttribute('role', 'alert');
            form.parentElement.prepend(box);
        }
        box.textContent = problem;
        box.scrollIntoView({ block: 'center' });
        password.select();
    });
})();
