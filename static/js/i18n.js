// Shows the site in another language. The page is written in English; lang-hi.js, lang-ta.js and so on map each
// phrase to its translation. In a phrase, {} stands for a number, an amount or a date, and {*} for any text.
// Translations take them in the same order, or by position as {1}, {2}. Anything not listed stays in English.
(() => {
    const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
    const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
    const month = `(?:${MONTHS.map(m => `${m}|${m.slice(0, 3)}`).join('|')}|Sept)`;
    const NUMBER = `(?:\\d{1,2} ${month}(?: \\d{4})?|${month} \\d{4}|[-+−]?₹?\\d[\\d,.]*(?: ?(?:lakh|crore|L|Cr|k))?%?)`;
    const locale = document.documentElement.lang;
    const dates = {};
    MONTHS.forEach((name, i) => {
        const day = new Date(2024, i, 1);
        dates[name] = day.toLocaleDateString(locale, { month: 'long' });
        dates[name.slice(0, 3)] = day.toLocaleDateString(locale, { month: 'short' });
    });
    DAYS.forEach((name, i) => {
        const day = new Date(2024, 8, 1 + i); // 1 September 2024 was a Sunday
        dates[name] = day.toLocaleDateString(locale, { weekday: 'long' });
        dates[name.slice(0, 3)] = day.toLocaleDateString(locale, { weekday: 'short' });
    });
    dates.Sept = dates.Sep;
    const DATE = new RegExp(`^[\\d\\s,:]*(?:(?:${Object.keys(dates).sort((a, b) => b.length - a.length).join('|')})(?:[\\d\\s,:₹]+|$))+(?:IST)?$`);

    const words = new Map(), patterns = [];
    for (const [english, other] of Object.entries(window.PHRASES)) {
        if (!/\{\*?\}/.test(english)) { words.set(english, other); continue; }
        const source = english.split(/(\{\*?\})/).map(part => part === '{}' ? `(${NUMBER})` : part === '{*}' ? '(.+?)'
            : part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('');
        patterns.push({ test: new RegExp(`^${source}$`), other, fixed: english.replace(/\{\*?\}/g, '').length - (english.includes('{*}') ? 1 : 0) });
    }
    patterns.sort((a, b) => b.fixed - a.fixed); // the most exact phrase wins

    function phrase(text) {
        if (!/[A-Za-z]{2}/.test(text)) return text;
        if (words.has(text)) return words.get(text);
        if (DATE.test(text)) return text.replace(/[A-Z][a-z]+/g, word => dates[word] || word);
        return null;
    }

    function translate(text) {
        const known = phrase(text);
        if (known !== null) return known;
        for (const mark of [' · ', ' — ']) if (text.includes(mark)) return text.split(mark).map(translate).join(mark);
        const list = text.split(', ');
        if (list.length > 1 && list.every(item => words.has(item))) return list.map(item => words.get(item)).join(', ');
        const sentences = text.split(/(?<=[.!?]) (?=[A-Z₹])/); // an answer put together from several phrases
        for (const { test, other } of patterns) {
            const found = test.exec(text);
            if (!found || sentences.length > 1 && found.slice(1).some(part => /[.!?] [A-Z₹]/.test(part))) continue;
            let next = 1;
            return other.replace(/\{(\d?)\}/g, (_, n) => { const part = found[n || next++]; return phrase(part) ?? part; });
        }
        return sentences.length > 1 ? sentences.map(translate).join(' ') : text;
    }

    const SKIP = '[translate="no"], script, style, textarea';
    const NAMES = ['placeholder', 'aria-label', 'title', 'data-confirm', 'alt'];

    function textNode(node) {
        const parent = node.parentElement;
        if (!parent || !/[A-Za-z]{2}/.test(node.data) || parent.closest(SKIP)) return;
        const clean = node.data.replace(/\s+/g, ' ').trim(), done = translate(clean);
        if (done === clean) return;
        // An option without a value sends its text, so keep the English one for the server.
        if (parent.localName === 'option' && !parent.hasAttribute('value')) parent.setAttribute('value', clean);
        node.data = node.data.match(/^\s*/)[0] + done + node.data.match(/\s*$/)[0];
    }
    function attribute(element, name) {
        const value = element.getAttribute(name);
        if (!value || element.closest('[translate="no"]')) return;
        const done = translate(value.replace(/\s+/g, ' ').trim());
        if (done !== value) element.setAttribute(name, done);
    }
    function walk(root) {
        if (root.nodeType === Node.TEXT_NODE) { textNode(root); return; }
        if (root.nodeType !== Node.ELEMENT_NODE) return;
        for (const element of [root, ...root.querySelectorAll('*')]) NAMES.forEach(name => { if (element.hasAttribute(name)) attribute(element, name); });
        const texts = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        while (texts.nextNode()) textNode(texts.currentNode);
    }

    new MutationObserver(changes => changes.forEach(change => {
        if (change.type === 'childList') change.addedNodes.forEach(walk);
        else if (change.type === 'characterData') textNode(change.target);
        else attribute(change.target, change.attributeName);
    })).observe(document.documentElement, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: NAMES });
    walk(document.documentElement);
    window.translatePhrase = translate;

    // Lists that are alphabetical in English are put in order again for this language.
    document.addEventListener('DOMContentLoaded', () => document.querySelectorAll('[data-sorted]').forEach(list =>
        list.append(...[...list.children].sort((a, b) => ('last' in a.dataset) - ('last' in b.dataset) || a.textContent.trim().localeCompare(b.textContent.trim(), locale)))));
})();
