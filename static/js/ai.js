// Shared by the assistant page and the chat button: talking to the server, and showing answers. Answers are always
// added as text, never as HTML, so nothing in them can run.
const STATES = { done: 'Done', rejected: 'You said no', expired: 'Expired', failed: 'Not done', running: 'Working on it' };

function make(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

async function api(path, method = 'GET', data) {
    const options = { method, headers: {} };
    if (method !== 'GET') options.headers['X-CSRF-Token'] = document.querySelector('[name=csrf_token]').value;
    if (data instanceof FormData) options.body = data;
    else if (data) { options.body = JSON.stringify(data); options.headers['Content-Type'] = 'application/json'; }
    let response, result;
    try {
        response = await fetch('/api/v1/ai' + path, options);
        result = await response.json();
    } catch {
        throw new Error("We couldn't reach Cashlume. Check your connection and try again.");
    }
    if (!response.ok) throw new Error(result.error || 'Something went wrong. Try again.');
    return result;
}

// One change. card.decide is there while it still needs an answer.
function approval(item) {
    const card = make('div', 'ai-approval');
    card.append(make('small', '', 'Needs your approval'), make('strong', '', item.summary));
    const foot = make('div', 'ai-buttons'), note = make('p');
    note.setAttribute('role', 'status');
    card.append(foot, note);
    const settle = done => {
        foot.remove();
        delete card.decide;
        card.classList.add('is-' + done.state);
        card.firstChild.textContent = STATES[done.state] || 'Needs your approval';
        note.textContent = done.result || (done.state === 'expired' ? 'This waited too long. Ask again if you still want it.' : '');
    };
    if (item.state !== 'waiting') { settle(item); return card; }
    card.decide = async path => {
        foot.querySelectorAll('button').forEach(one => one.disabled = true);
        try { const done = await api(`/approvals/${item.id}/${path}`, 'POST'); settle(done); return done.state === 'done'; } catch (error) {
            note.textContent = error.message;
            foot.remove();
            delete card.decide;
            return false;
        }
    };
    for (const [label, path, style] of [['Approve', 'approve', 'button'], ['No, leave it', 'reject', 'button button-light']]) {
        const button = make('button', style, label);
        button.type = 'button';
        button.addEventListener('click', () => card.decide(path));
        foot.append(button);
    }
    return card;
}

// Several changes from one request. The person sees every one first, then picks: all at once, or one at a time.
// "Do it all" presses Approve on exactly the changes shown here, in order. The server still checks each one by itself.
function approvals(items) {
    const cards = items.map(approval), open = cards.filter(card => card.decide);
    if (open.length < 2) return cards;
    const wrap = make('div', 'ai-plan is-choosing'), ask = make('div', 'ai-choose'), foot = make('div', 'ai-buttons'), note = make('p');
    const all = make('button', 'button', `Do all ${open.length} for me`), each = make('button', 'button button-light', "I'll approve each one");
    all.type = each.type = 'button';
    note.setAttribute('role', 'status');
    foot.append(all, each);
    ask.append(make('strong', '', 'How should this be done?'), foot, note);
    wrap.append(...cards, ask);
    all.addEventListener('click', async () => {
        all.disabled = each.disabled = true;
        let done = 0;
        for (const card of open) {
            note.textContent = 'Working on it';
            if (await card.decide('approve')) done++;
        }
        foot.remove();
        ask.firstChild.remove();
        note.textContent = done === open.length ? 'All done.' : `${done} of ${open.length} done. The others say what went wrong.`;
    });
    each.addEventListener('click', () => {
        wrap.classList.remove('is-choosing');
        ask.remove();
        open[0].querySelector('button')?.focus();
    });
    return [wrap];
}

const KINDS = { record: 'From your records', estimate: 'Estimate', prediction: 'Prediction', suggestion: 'Suggestion' };

function table({ head, rows }) {
    const wrap = make('div', 'ai-table'), node = make('table'), top = make('tr'), body = make('tbody');
    const money = head.map((_, i) => rows.every(row => /^[-+]?₹/.test(row[i])));
    head.forEach((name, i) => { const cell = make('th', money[i] ? 'is-money' : '', name); cell.scope = 'col'; top.append(cell); });
    rows.forEach(row => {
        const line = make('tr');
        row.forEach((text, i) => line.append(make('td', money[i] ? 'is-money' : '', text)));
        body.append(line);
    });
    const header = make('thead');
    header.append(top);
    node.append(header, body);
    wrap.append(node);
    wrap.tabIndex = 0;
    return wrap;
}
function bars(items) {
    const list = make('ul', 'ai-bars'), most = Math.max(...items.map(item => item.amount));
    items.forEach(item => {
        const line = make('li'), bar = make('i');
        bar.style.setProperty('--size', item.amount / most * 100 + '%');
        line.append(make('span', '', item.label), bar, make('b', '', rupees(item.amount)));
        list.append(line);
    });
    return list;
}

// The assistant passes a goal on to Money AI Team's own chat. It travels in this tab's storage, so it's never in an address.
function handOver(goal) {
    const foot = make('div', 'ai-buttons'), go = make('button', 'button', 'Plan it with Money AI Team');
    go.type = 'button';
    go.addEventListener('click', () => {
        try { sessionStorage.setItem('cashlume.goal', goal); } catch { /* they can type it there */ }
        location.href = '/money-ai-team';
    });
    foot.append(go);
    return foot;
}
// Quick answers to a question. They're sent in English, because the patterns are English.
function quick(choices) {
    const foot = make('div', 'ai-buttons ai-quick');
    choices.forEach(choice => {
        const button = make('button', 'button button-light', choice);
        button.type = 'button';
        button.addEventListener('click', () => document.dispatchEvent(new CustomEvent('quick-answer', { detail: choice })));
        foot.append(button);
    });
    return foot;
}
// A message for the person to send themselves.
function copyButton(text) {
    const foot = make('div', 'ai-buttons'), button = make('button', 'button button-light', 'Copy message');
    button.type = 'button';
    button.addEventListener('click', async () => {
        try { await navigator.clipboard.writeText(text); button.textContent = 'Copied'; } catch { button.textContent = "Couldn't copy. Select the text instead."; }
    });
    foot.append(button);
    return foot;
}
// A list of conversations, each with Delete. open(id) shows one.
function threadList(list, found, open, again) {
    const said = text => window.translatePhrase ? translatePhrase(text) : text;
    list.replaceChildren(...found.map(item => {
        const line = make('li'), title = make('button', '', item.title), remove = make('button', 'text-link', said('Delete'));
        title.type = remove.type = 'button';
        title.addEventListener('click', () => open(item.id));
        remove.setAttribute('aria-label', said('Delete') + ': ' + item.title);
        remove.addEventListener('click', async () => {
            if (!confirm(said('Delete this conversation?'))) return;
            await api('/threads/' + item.id, 'DELETE').catch(() => {});
            again(item.id);
        });
        line.append(title, remove);
        return line;
    }));
    if (!found.length) list.append(make('li', '', said('Nothing yet.')));
}

const ICONS = {
    up: 'M7 11v9H4v-9zM7 12l4-8c1.5 0 2.5 1 2.5 2.5V10h5a2 2 0 0 1 2 2.300l-1 6a2 2 0 0 1-2 1.700H7',
    down: 'M7 13V4H4v9zM7 12l4 8c1.5 0 2.5-1 2.5-2.5V14h5a2 2 0 0 0 2-2.300l-1-6a2 2 0 0 0-2-1.700H7',
    listen: 'M4 9.5v5h3.5L12 18.5v-13L7.5 9.5zM15.5 9a4 4 0 0 1 0 6M18 6.5a8 8 0 0 1 0 11',
};
function iconButton(kind, label) {
    const button = make('button'), svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), path = document.createElementNS(svg.namespaceURI, 'path');
    button.type = 'button';
    button.setAttribute('aria-label', label);
    button.title = label;
    svg.setAttribute('viewBox', '0 0 24 24');
    path.setAttribute('d', ICONS[kind]);
    svg.append(path);
    button.append(svg);
    return button;
}

// Reads an answer aloud with a voice that's on this device. Voices that work by sending the text away are never used.
const SCRIPTS = [[/[\u0900-\u097f]/, 'hi'], [/[\u0980-\u09ff]/, 'bn'], [/[\u0b80-\u0bff]/, 'ta'], [/[\u0c00-\u0c7f]/, 'te'], [/[\u0a80-\u0aff]/, 'gu'], [/[\u0c80-\u0cff]/, 'kn'], [/[\u0d00-\u0d7f]/, 'ml'], [/[\u0a00-\u0a7f]/, 'pa']];
function voiceFor(text) {
    const found = SCRIPTS.find(([letters]) => letters.test(text))?.[1], page = document.documentElement.lang || 'en', code = found === 'hi' && page === 'mr' ? 'mr' : found || page;
    const local = speechSynthesis.getVoices().filter(voice => voice.localService && voice.lang.toLowerCase().startsWith(code));
    return local.find(voice => /IN$/i.test(voice.lang)) || local[0];
}
function readAloud(bubble, button) {
    if (speechSynthesis.speaking) { speechSynthesis.cancel(); if (button.classList.contains('is-on')) return; }
    const text = [...bubble.querySelectorAll('p, td')].filter(node => !node.closest('.ai-after')).map(node => node.textContent).join('. ').replaceAll('..', '.').slice(0, 1500), voice = voiceFor(text);
    const note = bubble.querySelector('.ai-after p');
    if (!voice) { note.textContent = 'This device has no voice for this language.'; return; }
    const speech = new SpeechSynthesisUtterance(text);
    speech.voice = voice;
    speech.lang = voice.lang;
    speech.onend = speech.onerror = () => button.classList.remove('is-on');
    button.classList.add('is-on');
    speechSynthesis.speak(speech);
}

// Under every answer: Listen, and whether it helped. The words of a chat are shared only if they press Share.
function listenTo(bubble) {
    const listen = iconButton('listen', 'Listen');
    listen.addEventListener('click', () => readAloud(bubble, listen));
    return listen;
}
// For an answer given before sign-in. There's nothing to rate, because it isn't saved.
function onlyListen(bubble) {
    const foot = make('div', 'ai-after'), note = make('p');
    note.setAttribute('role', 'status');
    foot.append(listenTo(bubble), note);
    return foot;
}
function afterwards(message, bubble) {
    const foot = make('div', 'ai-after'), up = iconButton('up', 'This helped'), down = iconButton('down', "This didn't help"), note = make('p');
    note.setAttribute('role', 'status');
    if ('speechSynthesis' in window) foot.append(listenTo(bubble));
    foot.append(up, down, note);
    const mark = good => { up.setAttribute('aria-pressed', good === true); down.setAttribute('aria-pressed', good === false); };
    mark(message.rated);
    const send = data => api(`/messages/${message.id}/rating`, 'POST', data);
    const more = (...nodes) => { foot.querySelector('.ai-why')?.remove(); if (nodes.length) { const box = make('div', 'ai-why'); box.append(...nodes); foot.append(box); } };
    const option = (label, press) => { const button = make('button', 'button button-light', label); button.type = 'button'; button.addEventListener('click', press); return button; };
    const save = async (data, said) => {
        try { await send(data); mark(data.good); note.textContent = said; } catch (error) { note.textContent = error.message; }
    };
    up.addEventListener('click', () => { more(); save({ good: true }, 'Thanks.'); });
    down.addEventListener('click', async () => {
        await save({ good: false }, 'Thanks. What went wrong?');
        const reasons = [['facts', 'The facts are wrong'], ['misread', 'It misunderstood me'], ['unhelpful', "It didn't help"]];
        more(...reasons.map(([reason, label]) => option(label, async () => {
            await save({ good: false, reason }, 'Share this question and answer, so it can be fixed? It may show amounts.');
            more(option('Share', () => { more(); save({ good: false, reason, share: true }, 'Shared. Thank you.'); }), option('No thanks', () => { more(); note.textContent = 'Thanks.'; }));
        })));
    });
    return foot;
}

// The microphone. Sound is recorded here, turned into a plain 16 kHz WAV and read by a model on our own server, which doesn't keep it.
// The words go into the box, so they can be checked before they're sent.
function microphone(button, field, tell) {
    const LONGEST = 30;
    let recorder = null, timer = null, turn = 0;
    const rest = () => { clearTimeout(timer); button.classList.remove('is-on'); button.setAttribute('aria-pressed', 'false'); button.setAttribute('aria-label', 'Speak'); };
    async function wav(blob) {
        const context = new AudioContext(), sound = await context.decodeAudioData(await blob.arrayBuffer());
        context.close();
        const offline = new OfflineAudioContext(1, Math.max(1, Math.ceil(Math.min(sound.duration, LONGEST) * 16000)), 16000), source = offline.createBufferSource();
        source.buffer = sound;
        source.connect(offline.destination);
        source.start();
        const heard = (await offline.startRendering()).getChannelData(0), view = new DataView(new ArrayBuffer(44 + heard.length * 2));
        const word = (at, text) => [...text].forEach((letter, i) => view.setUint8(at + i, letter.charCodeAt(0)));
        word(0, 'RIFF'); view.setUint32(4, 36 + heard.length * 2, true); word(8, 'WAVEfmt '); view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
        view.setUint32(24, 16000, true); view.setUint32(28, 32000, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true); word(36, 'data'); view.setUint32(40, heard.length * 2, true);
        heard.forEach((value, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, value)) * 32767, true));
        return new Blob([view], { type: 'audio/wav' });
    }
    button.addEventListener('click', async () => {
        if (recorder) { recorder.stop(); return; }
        window.speechSynthesis?.cancel(); // or it would hear itself
        const mine = ++turn;
        let stream;
        button.disabled = true; // the browser may take a few seconds, and may ask first
        try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch { tell('To speak, allow the microphone for this site in your browser.'); return; } finally { button.disabled = false; }
        if (mine !== turn) { stream.getTracks().forEach(track => track.stop()); return; } // the chat was closed while the browser was asking
        const pieces = [];
        recorder = new MediaRecorder(stream);
        recorder.addEventListener('dataavailable', event => pieces.push(event.data));
        recorder.addEventListener('stop', async () => {
            stream.getTracks().forEach(track => track.stop());
            const kind = recorder.mimeType;
            recorder = null;
            rest();
            if (mine !== turn) return; // closed, so the recording is thrown away
            button.disabled = true;
            tell('Writing down what you said…');
            try {
                const data = new FormData();
                data.set('sound', await wav(new Blob(pieces, { type: kind })), 'sound.wav');
                const { text } = await api('/speech', 'POST', data);
                if (mine !== turn) return;
                field.value = [field.value.trim(), text].filter(Boolean).join(' ').slice(0, 1000);
                tell('Check it, then send it.');
                field.focus();
            } catch (error) { if (mine === turn) tell(error.message); } finally { button.disabled = false; }
        });
        recorder.start();
        button.classList.add('is-on');
        button.setAttribute('aria-pressed', 'true');
        button.setAttribute('aria-label', 'Stop');
        tell('Listening. Press again when you finish.');
        timer = setTimeout(() => recorder?.stop(), LONGEST * 1000);
    });
    return () => { turn++; recorder?.stop(); tell(''); };
}
addEventListener('pagehide', () => window.speechSynthesis?.cancel()); // reading aloud would carry on over the next page

function reply(message) {
    const bubble = make('div', 'is-it');
    const worded = message.by === 'model' || message.by === 'general' || !message.findings.length;
    if (worded) {
        const text = make('p', '', message.text);
        if (message.by === 'model' || message.by === 'general') text.translate = false;
        bubble.append(text);
        if (message.by === 'general') bubble.append(make('small', 'ai-kind', 'General information, not from your records'));
    }
    let kind = null;  // the label is shown once for neighbours of the same kind
    message.findings.forEach(item => {
        if (worded && !item.table && !item.bars) return;
        const part = make('div', 'ai-finding');
        if (KINDS[item.kind] && item.kind !== kind) part.append(make('small', 'ai-kind is-' + item.kind, KINDS[item.kind]));
        kind = item.kind;
        const words = make('p', '', item.text);
        if (item.worded) words.translate = false; // a model wrote it in their language already
        if (item.quote) { part.classList.add('ai-quote'); part.append(make('small', '', item.quote)); }
        part.append(words);
        if (item.copy) { part.classList.add('ai-draft'); words.translate = false; part.append(copyButton(item.text)); }
        if (item.goal) part.append(handOver(item.goal));
        if (item.bars && item.bars.length > 1) part.append(bars(item.bars));
        if (item.table && item.table.rows.length) part.append(table(item.table));
        if (item.choices?.length) part.append(quick(item.choices));
        bubble.append(part);
    });
    bubble.append(...approvals(message.approvals));
    if (message.id) bubble.append(afterwards(message, bubble));
    return bubble;
}

// Wait for a task to finish. tell() hears each step, and returning false stops the wait.
async function settled(task, tell) {
    for (let round = 0; ; round++) {
        const now = await api('/tasks/' + task);
        if (!tell(now)) return null;
        if (now.state !== 'running') return now;
        await new Promise(done => setTimeout(done, round < 10 ? 400 : 1500));
    }
}

// Changes that a job prepared, on the Autopilot page.
if (document.getElementById('waiting')) {
    const waiting = document.getElementById('waiting');
    waiting.append(...JSON.parse(waiting.dataset.items).map(approval));
}
