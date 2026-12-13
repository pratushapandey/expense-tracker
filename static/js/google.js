// Sign in with Google. Google's own script has to be used here: it is what finds the accounts on this device.
// It loads on the sign-in pages, where its button is, and elsewhere only if the person agreed to it.
let googleStarted = false;
function startGoogle() {
    const slot = document.getElementById('google-button');
    const suggest = allowsCookies('google');
    if (googleStarted || (!slot && !suggest)) return;
    googleStarted = true;

    const script = document.createElement('script');
    script.src = 'https://accounts.google.com/gsi/client';
    script.onload = () => {
        const { google: clientId, nonce } = document.body.dataset;
        google.accounts.id.initialize({
            client_id: clientId,
            nonce,
            callback: ({ credential }) => {
                const form = document.getElementById('google-form');
                form.elements.credential.value = credential;
                form.submit();
            },
        });
        if (slot) google.accounts.id.renderButton(slot, { theme: 'outline', size: 'large', text: 'continue_with', width: Math.min(400, slot.clientWidth) });
        if (allowsCookies('google')) google.accounts.id.prompt(); // the "Continue as ..." card
    };
    script.onerror = () => { if (slot) slot.textContent = "Google sign-in couldn't load. Use your email instead."; };
    document.head.append(script);
}
startGoogle();
