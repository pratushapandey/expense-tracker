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

// Cookie choice. The sign-in cookie is always needed. Everything optional asks allowsCookies() first, which says
// no until the person agrees. The answer is kept for a year, then asked again. Raise COOKIE_VERSION to ask
// everyone again, which is needed if a new kind of optional cookie is added.
const COOKIE_KEY = 'cashlume.cookies', COOKIE_VERSION = 2, COOKIE_DAYS = 365;

function cookieChoice() {
    try {
        const saved = JSON.parse(localStorage.getItem(COOKIE_KEY));
        return saved?.version === COOKIE_VERSION && Date.now() - saved.at < COOKIE_DAYS * 86400000 ? saved : null;
    } catch { return null; }
}
const allowsCookies = kind => Boolean(cookieChoice()?.[kind]);

(() => {
    const card = document.getElementById('cookie-card'), form = document.getElementById('cookie-form');
    const more = document.getElementById('cookie-more'), status = document.getElementById('cookie-status'); // status: only on the Cookies page
    let opener = null;

    const expand = open => {
        form.hidden = !open;
        more.hidden = open;
        more.setAttribute('aria-expanded', open);
    };
    const show = () => {
        if (!status) return;
        const now = cookieChoice();
        status.textContent = !now ? "You haven't chosen yet, so only the necessary cookie is used."
            : now.preferences && now.google ? 'You accepted all cookies.'
            : now.preferences ? 'You allowed necessary and preference cookies.'
            : now.google ? 'You allowed necessary cookies and Google suggestions.' : 'You allowed only the necessary cookie.';
    };

    function choose(preferences, google) {
        const before = allowsCookies('google');
        try { localStorage.setItem(COOKIE_KEY, JSON.stringify({ version: COOKIE_VERSION, at: Date.now(), preferences, google })); } catch { /* ask again next time */ }
        if (!preferences) try { localStorage.removeItem('cashlume.upi-id'); } catch { /* nothing was saved */ }
        if (!google) {
            document.cookie = 'g_state=; Max-Age=0; path=/';
            window.google?.accounts?.id?.cancel();
        } else if (!before && typeof startGoogle === 'function') startGoogle();
        card.hidden = true;
        opener?.focus();
        show();
    }

    card.addEventListener('click', event => {
        const { cookies } = event.target.dataset;
        if (cookies) choose(cookies === 'all', cookies === 'all');
    });
    more.addEventListener('click', () => { expand(true); form.elements.preferences.focus(); });
    form.addEventListener('submit', event => {
        event.preventDefault();
        choose(form.elements.preferences.checked, form.elements.google.checked);
    });
    document.querySelectorAll('[data-cookie-settings]').forEach(button => button.addEventListener('click', () => {
        opener = button;
        form.elements.preferences.checked = allowsCookies('preferences');
        form.elements.google.checked = allowsCookies('google');
        expand(true);
        card.hidden = false;
        card.focus();
    }));
    card.addEventListener('keydown', event => { // closing without choosing only makes sense once there is a choice
        if (event.key === 'Escape' && cookieChoice()) { card.hidden = true; opener?.focus(); }
    });

    card.hidden = Boolean(cookieChoice());
    show();
})();
