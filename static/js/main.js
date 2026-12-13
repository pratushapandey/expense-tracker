// Features menu in the navbar: close it on an outside click, Escape or when focus moves on.
(() => {
    const menu = document.getElementById('features-menu');
    const close = () => { menu.open = false; };

    document.addEventListener('click', event => { if (!menu.contains(event.target)) close(); });
    menu.addEventListener('focusout', event => {
        if (event.relatedTarget && !menu.contains(event.relatedTarget)) close();
    });
    document.addEventListener('keydown', event => {
        if (event.key !== 'Escape' || !menu.open) return;
        close();
        menu.querySelector('summary').focus();
    });
    // A menu link can lead to a spot on the page that is already open.
    menu.querySelector('ul').addEventListener('click', event => { if (event.target.closest('a')) close(); });
})();

// Guests can fill in any form. Submitting one asks them to sign in, and what they typed is
// kept in this tab so the form is filled in again when they come back.
const PENDING = 'cashlume.pending-form';

function askToSignIn(form) {
    if (!document.body.hasAttribute('data-guest')) return false;
    const fields = [...form.elements]
        .filter(f => (f.name || f.id) && f.name !== 'csrf_token' && f.type !== 'password' && f.type !== 'file' && (f.type !== 'radio' || f.checked))
        .filter(f => f.type === 'hidden' || f.type === 'radio' || f.value !== f.defaultValue) // only what they changed
        .map(f => [f.name || f.id, f.value]);
    try { sessionStorage.setItem(PENDING, JSON.stringify({ id: form.id, fields })); } catch { /* they'll retype it */ }
    location.href = '/login?feature=' + form.dataset.needsLogin;
    return true;
}

// Forms marked novalidate check their own fields first, then call askToSignIn themselves.
document.addEventListener('submit', event => {
    const form = event.target;
    if (!form.dataset.needsLogin || form.noValidate || !askToSignIn(form)) return;
    event.preventDefault();
    event.stopPropagation();
}, true);

document.addEventListener('DOMContentLoaded', () => {
    if (document.body.hasAttribute('data-guest')) return;
    let pending = null;
    try { pending = JSON.parse(sessionStorage.getItem(PENDING)); } catch { /* nothing to restore */ }
    const form = pending && document.getElementById(pending.id);
    if (!form) return;
    sessionStorage.removeItem(PENDING);
    for (const [key, value] of pending.fields) {
        const field = form.elements[key];
        if (field) field.value = value; // for radio buttons this picks the matching one
    }
    const folded = form.closest('details');
    if (folded) folded.open = true;
    form.dispatchEvent(new Event('restored'));
    form.querySelector('button:not([type="button"])').focus();
});

// Cookie choice. The sign-in cookie is always needed; Google's account suggestions are optional.
const COOKIE_KEY = 'cashlume.cookies';

function cookieChoice() {
    try { return localStorage.getItem(COOKIE_KEY); } catch { return null; }
}

(() => {
    const card = document.getElementById('cookie-card');
    const toggle = document.getElementById('cookie-google'); // only on the Cookies page
    card.hidden = Boolean(cookieChoice()) || Boolean(toggle);

    const choose = choice => {
        try { localStorage.setItem(COOKIE_KEY, choice); } catch { /* ask again next time */ }
        card.hidden = true;
    };
    card.addEventListener('click', event => {
        const { cookies } = event.target.dataset;
        if (!cookies) return;
        choose(cookies);
        if (cookies === 'all' && typeof startGoogle === 'function' && !document.getElementById('google-button')) startGoogle();
    });
    if (toggle) {
        toggle.checked = cookieChoice() === 'all';
        toggle.addEventListener('change', () => {
            choose(toggle.checked ? 'all' : 'necessary');
            if (!toggle.checked) document.cookie = 'g_state=; Max-Age=0; path=/';
            document.getElementById('cookie-saved').textContent = 'Saved.';
        });
    }
})();
