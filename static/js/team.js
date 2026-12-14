// Money AI Team's own chat, separate from the assistant's in bot.js, and below it memory and the activity list.
(() => {
    if (!$('memory')) return; // they haven't agreed yet
    const said = text => window.translatePhrase ? translatePhrase(text) : text;
    const fill = (list, lines) => $(list).replaceChildren(...(lines.length ? lines : [make('li', '', 'Nothing yet.')]));
    const whenOpened = (id, load, list) => $(id).addEventListener('toggle', event => {
        if (event.target.open) load().catch(error => $(list).replaceChildren(make('li', '', error.message)));
    });
    function link(text, press) {
        const button = make('button', 'text-link', text);
        button.type = 'button';
        button.addEventListener('click', press);
        return button;
    }

    // ---- The conversation ----

    const form = $('team-form'), box = form.elements.goal, chat = $('team-chat'), talk = $('team-talk'), ideas = $('team-ideas');
    const HELPERS = { finance: 'Spending guide', budget: 'Budget planner', forecast: 'Forecaster', reporting: 'Report writer', document: 'Document reader', automation: 'Organiser' };
    const KEY = 'cashlume.team';
    let thread = null, busy = false, opened = 0;
    const keep = id => { thread = id; try { if (id) sessionStorage.setItem(KEY, id); else sessionStorage.removeItem(KEY); } catch { /* not kept */ } };

    function show(node, block = 'end') {
        chat.append(node);
        talk.scrollTop = block === 'end' ? talk.scrollHeight : Math.max(0, node.offsetTop - talk.offsetTop - 12);
        return node;
    }
    function mine(text) {
        const line = make('p', 'is-me', text);
        line.translate = false;
        return line;
    }
    function path(steps) {
        const list = make('ol', 'ai-path');
        list.append(...[...new Set(steps)].filter(step => HELPERS[step]).map(step => make('li', '', HELPERS[step])));
        return list;
    }
    function dropQuick() { chat.querySelectorAll('.ai-quick').forEach(one => one.remove()); } // answers to an older question

    async function follow(begin, here) {
        busy = true;
        $('team-send').disabled = true;
        ideas.hidden = true;
        const state = show(make('p', 'is-it ai-working', 'Thinking'));
        let steps = [];
        try {
            const { task, thread: id } = await begin();
            if (here !== opened) return;
            if (id) keep(id);
            const done = await settled(task, now => { state.textContent = now.step || 'Thinking'; steps = now.steps; return here === opened; });
            if (!done) return;
            if (done.state === 'failed') throw new Error(done.error);
            const { messages } = await api('/threads/' + thread);
            if (here !== opened) return;
            const answer = reply(messages[messages.length - 1]);
            if (messages[messages.length - 1].approvals.length) answer.prepend(path(steps));
            state.remove();
            show(answer, 'start');
        } catch (error) {
            if (here === opened) show(make('p', 'is-it is-problem', error.message));
        } finally {
            state.remove();
            if (here === opened) { busy = false; $('team-send').disabled = false; }
            if ($('team-past').open) plans().catch(() => {}); // a new chat shows up straight away
        }
    }
    function send(text) {
        if (busy || !text.trim()) { box.focus(); return; }
        dropQuick();
        show(mine(text));
        follow(() => api('/chat', 'POST', { message: text, thread_id: thread, agent: 'team' }), opened);
        box.focus({ preventScroll: true });
    }
    function clear() {
        opened++;
        busy = false;
        $('team-send').disabled = false;
        keep(null);
        chat.replaceChildren();
        ideas.hidden = false;
    }
    async function open(id) {
        clear();
        const here = opened;
        let found;
        try { found = await api('/threads/' + id); } catch { return; } // deleted, or someone else signed in
        if (here !== opened || found.kind !== 'team') return;
        keep(id);
        ideas.hidden = found.messages.length > 0;
        found.messages.forEach((message, i) => {
            show(message.role === 'assistant' ? reply(message) : mine(message.text));
            if (i < found.messages.length - 1) dropQuick();
        });
        if (found.task?.state === 'running') follow(async () => ({ task: found.task.id }), here);
    }
    form.addEventListener('submit', event => {
        event.preventDefault();
        const text = box.value;
        if (!busy) box.value = '';
        send(text);
    });
    if ($('team-mic') && navigator.mediaDevices && window.MediaRecorder) { // browsers allow it only on https or this computer
        const heard = $('team-heard');
        $('team-mic').hidden = false;
        microphone($('team-mic'), box, text => { heard.textContent = text; heard.hidden = !text; });
        form.addEventListener('submit', () => { heard.hidden = true; });
    }
    document.addEventListener('quick-answer', event => { if (!$('bot')?.contains(document.activeElement)) send(event.detail); });
    // Ideas are sent in English, because the patterns are English, whatever language the button shows.
    document.querySelectorAll('[data-goal]').forEach(button => button.addEventListener('click', () => send(button.dataset.goal)));
    $('team-new').addEventListener('click', () => { clear(); box.focus(); });
    const plans = async () => threadList($('plans'), (await api('/threads?kind=team')).threads, open, id => { if (id === thread) clear(); plans(); });
    $('team-past').addEventListener('toggle', event => { if (event.target.open) plans().catch(error => $('plans').replaceChildren(make('li', '', error.message))); });
    if (innerWidth > 900) $('team-past').open = true;

    let goal = null, last = null;
    try { goal = sessionStorage.getItem('cashlume.goal'); last = Number(sessionStorage.getItem(KEY)) || null; sessionStorage.removeItem('cashlume.goal'); } catch { /* start afresh */ }
    if (goal) send(goal); else if (last) open(last);

    // ---- What it keeps ----

    async function memories() {
        const { memories: found } = await api('/memories');
        fill('memories', found.map(item => {
            const line = make('li'), text = make('span', '', item.text);
            text.translate = false;
            line.append(text, link('Forget', () => api('/memories/' + item.id, 'DELETE').catch(() => {}).then(memories)));
            return line;
        }));
    }
    async function activity() {
        const { events, tools } = await api('/audit');
        const lines = [...events.map(item => [item.when, item.what + (item.detail ? ': ' + item.detail.replaceAll('_', ' ') : ''), item.kind]),
            ...tools.map(item => [item.when, `${item.tool.replaceAll('_', ' ')} (${item.agent}): ${item.outcome}`, 'tool'])];
        fill('events', lines.map(([when, text, kind]) => {
            const line = make('li', 'is-' + kind);
            line.append(make('span', '', text), make('small', '', when));
            return line;
        }));
    }
    whenOpened('memory', memories, 'memories');
    whenOpened('activity', activity, 'events');

    $('memory-form').addEventListener('submit', async event => {
        event.preventDefault();
        const field = event.target.elements.text;
        $('memory-error').textContent = '';
        try {
            await api('/memories', 'POST', { text: field.value });
            field.value = '';
            await memories();
        } catch (error) { $('memory-error').textContent = error.message; }
    });
    api('/status').then(state => {
        $('mode').textContent = state.mode === 'rules' ? 'No AI model is running, so answers use fixed wording.'
            : state.outside ? 'Claude helps only when fixed wording can\'t answer, to keep costs low.' : 'The AI model runs on this server, so nothing leaves it.';
    }).catch(() => {});
})();
