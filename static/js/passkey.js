// Passkeys: add one on the Security page, or use one to sign in. The browser asks for the fingerprint, face or PIN.
(() => {
    const toBytes = text => Uint8Array.from(atob(text.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
    const toText = buffer => btoa(String.fromCharCode(...new Uint8Array(buffer))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    const form = document.getElementById('passkey-form'), button = document.getElementById('passkey-login');
    const problem = document.getElementById('passkey-error');
    const usable = window.PublicKeyCredential && !/^[\d.]+$|^\[/.test(location.hostname);
    const qr = document.getElementById('totp-qr');
    if (qr) QR.draw(qr, qr.dataset.link);

    const say = text => { problem.textContent = text; problem.hidden = !text; };
    async function send(url, fields) {
        const body = new FormData();
        Object.entries(fields).forEach(entry => body.append(...entry));
        const reply = await fetch(url, { method: 'POST', body });
        const data = await reply.json().catch(() => ({ error: 'Something went wrong. Refresh the page and try again.' }));
        if (!reply.ok || data.error) throw new Error(data.error || 'Something went wrong. Refresh the page and try again.');
        return data;
    }
    const pack = credential => {
        const response = {};
        for (const key of ['clientDataJSON', 'attestationObject', 'authenticatorData', 'signature', 'userHandle']) {
            if (credential.response[key]) response[key] = toText(credential.response[key]);
        }
        return JSON.stringify({ id: credential.id, rawId: toText(credential.rawId), type: credential.type, response, clientExtensionResults: {} });
    };
    async function attempt(work) {
        say('');
        try { location.href = (await work()).next; } catch (error) {
            say(error.name === 'NotAllowedError' ? 'That was cancelled or took too long.' : error.name === 'InvalidStateError' ? 'This device already has a passkey for you.' : error.message);
        }
    }

    if (form) {
        if (!usable) {
            form.querySelector('button').disabled = true;
            say(window.PublicKeyCredential ? `Passkeys don't work on ${location.hostname}. Open http://localhost:${location.port || 80} instead.` : "This browser doesn't support passkeys.");
        }
        form.addEventListener('submit', event => {
            event.preventDefault();
            const csrf_token = form.elements.csrf_token.value;
            attempt(async () => {
                const options = await send('/security/passkey/options', { csrf_token, confirm: form.elements.confirm.value });
                options.challenge = toBytes(options.challenge);
                options.user.id = toBytes(options.user.id);
                (options.excludeCredentials || []).forEach(item => { item.id = toBytes(item.id); });
                const credential = await navigator.credentials.create({ publicKey: options });
                const done = await send('/security/passkey/add', { csrf_token, credential: pack(credential) });
                // Only the part after # differs from this page, so reload to show the new passkey.
                setTimeout(() => location.reload());
                return done;
            });
        });
    }
    if (button && usable) {
        button.hidden = false;
        button.addEventListener('click', () => attempt(async () => {
            const csrf_token = document.querySelector('[name=csrf_token]').value;
            const options = await send('/login/passkey/options', { csrf_token });
            options.challenge = toBytes(options.challenge);
            const credential = await navigator.credentials.get({ publicKey: options });
            return send('/login/passkey' + location.search, { csrf_token, credential: pack(credential) });
        }));
    }
})();
