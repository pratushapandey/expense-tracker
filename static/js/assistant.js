// Money assistant: the conversation lives only in this page and is gone when it closes.
(() => {
    const form = $('ask-form');
    if (!form) return;
    const box = form.elements.question, button = form.querySelector('.button'), turns = [];

    function say(who, text) {
        const bubble = document.createElement('p');
        bubble.className = 'is-' + who;
        bubble.textContent = text;
        $('chat').append(bubble);
        bubble.scrollIntoView({ block: 'nearest', behavior: calm ? 'auto' : 'smooth' });
        return bubble;
    }
    form.addEventListener('submit', async event => {
        event.preventDefault();
        const question = box.value.trim();
        if (!question) { box.focus(); return; }
        if (askToSignIn(form) || button.disabled) return;
        const data = new FormData(form);
        data.set('history', JSON.stringify(turns.slice(-5)));
        say('me', question);
        const reply = say('it', 'Looking through your numbers…');
        box.value = '';
        button.disabled = true;
        try {
            const result = await (await fetch(form.action, { method: 'POST', body: data })).json();
            reply.textContent = result.answer || result.error;
            if (result.answer) turns.push({ user: question, assistant: result.answer });
        } catch {
            reply.textContent = "We couldn't get an answer. Refresh the page and try again.";
        }
        button.disabled = false;
        box.focus();
    });
    $('ideas').addEventListener('click', event => {
        if (event.target.localName !== 'button') return;
        box.value = event.target.textContent;
        form.requestSubmit();
    });
})();
