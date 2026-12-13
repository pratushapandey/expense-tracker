// All transactions: every filter works together, as you type.
(() => {
    const rows = [...document.querySelectorAll('#found li')].map(node => ({
        node, ...node.dataset, amount: Number(node.dataset.amount), tags: node.dataset.tags.split(' '),
        text: (node.querySelector('div').textContent + ' ' + node.querySelector('strong').textContent + ' ' + Number(node.dataset.amount) / 100).toLowerCase(),
    }));
    const groups = [...document.querySelectorAll('.month-group')];
    const kinds = [...document.querySelectorAll('[data-kind][aria-pressed]')];
    const tags = [...document.querySelectorAll('[data-tag]')];
    const pressed = button => button.getAttribute('aria-pressed') === 'true';

    function draw() {
        const words = $('find').value.toLowerCase().split(/\s+/).filter(Boolean);
        const kind = kinds.find(pressed).dataset.kind;
        const wanted = tags.filter(pressed).map(t => t.dataset.tag);
        const from = $('find-from').value, to = $('find-to').value, least = readPaise($('find-min').value) || 0;
        const total = { in: 0, out: 0 };
        let count = 0;
        rows.forEach(row => {
            const show = (!kind || row.kind === kind) && (!from || row.date >= from) && (!to || row.date <= to)
                && row.amount >= least && wanted.every(t => row.tags.includes(t)) && words.every(w => row.text.includes(w));
            row.node.hidden = !show;
            if (show) { count++; total[row.kind] += row.amount; }
        });
        groups.forEach(group => { group.hidden = !group.querySelector('li:not([hidden])'); });
        $('found-none').hidden = count > 0;
        $('found-count').textContent = `${count} transaction${count === 1 ? '' : 's'}`;
        $('found-out').textContent = total.out ? `${rupees(total.out)} out` : '';
        $('found-in').textContent = total.in ? `${rupees(total.in)} in` : '';
    }

    kinds.forEach(button => button.addEventListener('click', () => {
        kinds.forEach(other => other.setAttribute('aria-pressed', String(other === button)));
        draw();
    }));
    tags.forEach(button => button.addEventListener('click', () => { button.setAttribute('aria-pressed', String(!pressed(button))); draw(); }));
    ['find', 'find-from', 'find-to', 'find-min'].forEach(id => $(id).addEventListener('input', draw));
    draw();
})();
