// On a signed-in device: when a new sign-in is waiting, ask which number the other device shows.
(() => {
    const box = document.getElementById('tap-ask'), choices = document.getElementById('tap-choices');
    const no = document.getElementById('tap-no'), close = document.getElementById('tap-close'), result = document.getElementById('tap-result');
    let asking = null;

    async function answer(number) {
        const body = new FormData();
        body.append('csrf_token', box.dataset.csrf);
        body.append('id', asking);
        body.append('number', number);
        [...choices.children, no].forEach(button => { button.disabled = true; });
        try { result.textContent = (await (await fetch('/sign-in/answer', { method: 'POST', body })).json()).message; }
        catch { result.textContent = 'Something went wrong. Refresh the page and try again.'; }
        choices.hidden = no.hidden = true;
        close.hidden = false;
        close.focus();
    }
    function ask({ id, device, choices: numbers }) {
        asking = id;
        document.getElementById('tap-device').textContent = device;
        result.textContent = '';
        choices.replaceChildren(...numbers.map(number => {
            const button = document.createElement('button');
            button.type = 'button';
            button.textContent = number;
            button.addEventListener('click', () => answer(number));
            return button;
        }));
        choices.hidden = no.hidden = no.disabled = false;
        close.hidden = true;
        if (!box.open) box.showModal();
    }
    no.addEventListener('click', () => answer(''));
    close.addEventListener('click', () => box.close());

    async function look() {
        if (document.hidden) return;
        try {
            const waiting = await (await fetch('/sign-in/waiting')).json();
            if (waiting.id && waiting.id !== asking) ask(waiting);
            else if (!waiting.id && box.open && close.hidden) box.close(); // it ended before an answer
        } catch { /* offline or signed out: try again next time */ }
    }
    setInterval(look, 4000);
    document.addEventListener('visibilitychange', look);
    look();
})();
