// The chat button on every page. Before sign-in, or before someone agrees, it only explains how Cashlume works.
// After that it also answers from their records, and the conversation is saved on the server.
(() => {
    const bot = $('bot');
    if (!bot) return;
    const button = $('bot-button'), panel = $('bot-panel'), chat = $('bot-chat'), ideas = $('bot-ideas'), form = $('bot-form'), box = form.elements.question;
    const KEY = 'cashlume.chat', guest = document.body.hasAttribute('data-guest'), ready = 'ready' in bot.dataset;
    let saved = {}, busy = false, loaded = false, opened = 0, stopListening = () => {};
    // Kept in this tab only, so a conversation carries on from one page to the next.
    try { saved = JSON.parse(sessionStorage.getItem(KEY)) || {}; } catch { /* start afresh */ }
    const save = change => { Object.assign(saved, change); try { sessionStorage.setItem(KEY, JSON.stringify(saved)); } catch { /* not kept */ } };
    save(ready ? { said: [] } : { thread: null });
    bot.hidden = false;

    // ---- Messages ----

    function show(node) {
        chat.append(node);
        node.scrollIntoView({ block: 'nearest' });
        return node;
    }
    function mine(text) {
        const bubble = make('p', 'is-me', text);
        bubble.translate = false;
        return bubble;
    }
    const problem = text => show(make('p', 'is-it is-problem', text));

    function explained({ text, login }) {
        const bubble = make('div', 'is-it');
        bubble.append(make('p', '', text));
        if (login && guest) {
            const links = make('div', 'ai-links');
            for (const [label, path, style] of [['Log in', '/login', 'button'], ['Create free account', '/register', 'button button-light']]) {
                const link = make('a', style, label);
                link.href = path + '?feature=assistant';
                links.append(link);
            }
            bubble.append(links);
        }
        if ('speechSynthesis' in window) bubble.append(onlyListen(bubble));
        return bubble;
    }

    function showAgree() {
        const agree = bot.querySelector('.bot-agree');
        agree.open = true;
        agree.scrollIntoView({ block: 'start' });
    }

    // ---- Asking ----

    async function explain(question) {
        const answer = await api('/guide', 'POST', { message: question });
        const said = [...(saved.said || []), { question, ...answer }].slice(-10);
        save({ said, later: answer.login ? question : saved.later }); // asked again for them once they're in
        show(explained(answer)).scrollIntoView({ block: 'nearest' });
        if (answer.login && !guest) showAgree();
    }
    async function follow(begin, state, here) {
        const { task, thread } = await begin();
        if (here !== opened) return;
        if (thread) save({ thread });
        const now = await settled(task, now => { state.textContent = now.step || 'Thinking'; return here === opened; });
        if (!now) return; // they moved to another conversation
        if (now.state === 'failed') throw new Error(now.error);
        const { messages } = await api('/threads/' + saved.thread);
        if (here === opened) show(reply(messages[messages.length - 1])).scrollIntoView({ block: 'start' });
    }
    async function work(job) {
        busy = true;
        ideas.hidden = true;
        $('bot-send').disabled = true;
        const here = opened, state = show(make('p', 'is-it ai-working', 'Thinking'));
        try { await job(state, here); } catch (error) { if (here === opened) problem(error.message); } finally {
            state.remove();
            busy = false;
            $('bot-send').disabled = false;
            if (ready) $('bot-new').hidden = false;
        }
    }
    function ask(question) {
        if (busy) return false;
        show(mine(question));
        work((state, here) => ready ? follow(() => api('/chat', 'POST', { message: question, thread_id: saved.thread || null }), state, here) : explain(question));
        return true;
    }
    form.addEventListener('submit', event => {
        event.preventDefault();
        const question = box.value.trim();
        if (question && ask(question)) box.value = ''; else box.focus();
    });

    // ---- Opening ----

    function clear() {
        opened++;
        loaded = true;
        save({ thread: null });
        chat.replaceChildren();
        ideas.hidden = false;
    }
    async function load() {
        if (loaded) return;
        loaded = true;
        if (!ready) {
            (saved.said || []).forEach(item => { show(mine(item.question)); show(explained(item)); });
            ideas.hidden = Boolean(saved.said?.length);
            return;
        }
        notices().catch(() => {});
        if (!saved.thread) return;
        const here = opened;
        let found;
        try { found = await api('/threads/' + saved.thread); } catch { save({ thread: null }); return; } // deleted, or someone else signed in
        if (busy || here !== opened) return;
        ideas.hidden = found.messages.length > 0;
        $('bot-new').hidden = !found.messages.length;
        found.messages.forEach(message => show(message.role === 'assistant' ? reply(message) : mine(message.text)));
        if (found.task?.state === 'running') work((state, now) => follow(async () => ({ task: found.task.id }), state, now));
    }
    function quiet() { // nothing is heard or recorded once the chat is closed
        window.speechSynthesis?.cancel();
        stopListening();
    }
    function toggle(open, focus = true) {
        if (!open) quiet();
        panel.hidden = !open;
        button.setAttribute('aria-expanded', open);
        button.setAttribute('aria-label', open ? 'Close chat' : 'Open chat');
        save({ open });
        if (focus) (open ? box : button).focus();
        return open ? load() : null;
    }
    button.addEventListener('click', () => toggle(panel.hidden));
    $('bot-close').addEventListener('click', () => toggle(false));
    panel.addEventListener('keydown', event => { if (event.key === 'Escape') toggle(false); });

    async function notices() {
        const { notifications } = await api('/notifications'), fresh = notifications.filter(item => !item.seen);
        if (!fresh.length) return;
        const ok = make('button', 'button button-light', 'Got it'), items = make('ul');
        ok.type = 'button';
        ok.addEventListener('click', () => { $('notices').hidden = true; button.querySelector('i')?.remove(); api('/notifications/seen', 'POST').catch(() => {}); });
        items.append(...fresh.map(item => make('li', '', item.text)));
        $('notices').replaceChildren(make('h3', '', 'Worth knowing'), items, ok);
        $('notices').hidden = false;
    }

    // Other parts of the site can open the chat with a question. Questions go in English, because the patterns are English.
    async function start(question) {
        await toggle(true);
        if (!ask(question)) box.value = question;
    }
    document.addEventListener('click', event => {
        const pressed = event.target.closest('button[data-ask], [data-open-chat]');
        if (!pressed) return;
        if (pressed.dataset.ask) { start(pressed.dataset.ask); return; }
        toggle(true);
        if (!ready && !guest) showAgree();
    });
    document.addEventListener('submit', event => {
        if (!('chat' in event.target.dataset)) return;
        event.preventDefault();
        const field = event.target.elements.ask, question = field.value.trim();
        if (!question) { field.focus(); return; }
        field.value = '';
        start(question);
    });

    if ($('bot-mic') && navigator.mediaDevices && window.MediaRecorder) { // browsers allow it only on https or this computer
        const heard = $('bot-heard');
        $('bot-mic').hidden = false;
        stopListening = microphone($('bot-mic'), box, text => { heard.textContent = !ready && text.startsWith('Listening') ? text + " The recording isn't saved." : text; heard.hidden = !text; });
        form.addEventListener('submit', () => { heard.hidden = true; });
    }
    document.addEventListener('quick-answer', event => { if (ready && !panel.hidden && bot.contains(document.activeElement)) ask(event.detail); });

    if (ready) {
        $('bot-new').addEventListener('click', () => {
            if (saved.thread) api('/threads/' + saved.thread, 'DELETE').catch(() => {}); // no past chats are kept
            quiet();
            clear();
            $('bot-new').hidden = true;
            box.focus();
        });
        $('file').addEventListener('change', async event => {
            const [file] = event.target.files;
            event.target.value = '';
            if (!file || busy) return;
            const photo = file.type.startsWith('image/'), data = new FormData();
            if (!photo && file.size > 5.5 * 1024 * 1024) { problem('That file is too large. Choose one under 5 MB.'); return; }
            try { if (photo) data.set('file', await shrink(file), 'receipt.jpg'); else data.set('file', file); } catch { problem("We couldn't open that photo. Try a JPG or PNG."); return; }
            if (saved.thread) data.set('thread_id', saved.thread);
            show(mine(file.name));
            work((state, here) => follow(() => api('/documents', 'POST', data), state, here));
        });
    }

    const asked = location.hash === '#chat'; // they came here from signing in or agreeing
    if (asked) history.replaceState(null, '', location.pathname + location.search);
    if (asked || saved.open && innerWidth > 760) toggle(true, asked); // on a phone the panel would cover the page they opened
    if (asked && !ready && !guest) showAgree();
    if (ready && saved.later) { box.value = saved.later; save({ later: null }); } // what they asked before signing in
})();
