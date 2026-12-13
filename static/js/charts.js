// Spending charts, drawn from the list of expenses on the page. Picking a category or a bar filters everything.
(() => {
    const bars = $('bars');
    if (!bars) return;
    const labels = JSON.parse(bars.dataset.labels);
    const rows = [...$('expense-rows').children].map(node => ({
        node, bar: Number(node.dataset.bar), category: node.dataset.category,
        amount: Number(node.dataset.amount), color: node.dataset.color,
    }));
    const sum = list => list.reduce((total, row) => total + row.amount, 0);
    const categories = [...new Set(rows.map(row => row.category))]
        .map(name => ({ name, color: rows.find(r => r.category === name).color, total: sum(rows.filter(r => r.category === name)) }))
        .sort((a, b) => b.total - a.total);
    let category = null, bar = null;

    const element = (tag, props = {}, ...children) => {
        const node = Object.assign(document.createElement(tag), props);
        node.append(...children);
        return node;
    };

    const barNodes = labels.map((label, index) => {
        const node = element('button', { type: 'button' }, element('span'), element('em'));
        node.addEventListener('click', () => { bar = bar === index ? null : index; draw(); });
        bars.append(node);
        return node;
    });

    let offset = 0;
    const whole = sum(rows);
    $('donut').innerHTML = categories.map(c => {
        const size = c.total / whole * 100, gap = categories.length > 1 ? Math.min(1, size / 2) : 0;
        const arc = `<circle cx="60" cy="60" r="48" pathLength="100" stroke="${c.color}" stroke-dasharray="${size - gap} ${100 - size + gap}" stroke-dashoffset="${-offset}"/>`;
        offset += size;
        return arc;
    }).join('');
    const arcs = [...$('donut').children];

    const legend = categories.map(c => {
        const dot = element('i');
        dot.style.background = c.color;
        const button = element('button', { type: 'button' }, dot, element('span', { textContent: c.name }), element('b', { textContent: rupees(c.total) }));
        $('legend').append(element('li', {}, button));
        return button;
    });
    const pick = index => { category = category === categories[index].name ? null : categories[index].name; draw(); };
    legend.forEach((button, i) => button.addEventListener('click', () => pick(i)));
    arcs.forEach((arc, i) => arc.addEventListener('click', () => pick(i)));

    function draw() {
        const inCategory = rows.filter(row => !category || row.category === category);
        const shown = inCategory.filter(row => bar === null || row.bar === bar);
        const totals = labels.map((_, i) => sum(inCategory.filter(row => row.bar === i)));
        const peak = Math.max(...totals, 1);

        barNodes.forEach((node, i) => {
            const [stack, tip] = node.children;
            stack.style.height = totals[i] / peak * 100 + '%';
            stack.replaceChildren(...categories.filter(c => !category || c.name === category).map(c => {
                const part = element('i');
                part.style.cssText = `flex-grow:${sum(inCategory.filter(r => r.bar === i && r.category === c.name))};background:${c.color}`;
                return part;
            }).filter(part => part.style.flexGrow !== '0'));
            tip.textContent = `${labels[i]}  ${rupees(totals[i])}`;
            node.setAttribute('aria-label', `${labels[i]}: ${rupees(totals[i])}`);
            node.setAttribute('aria-pressed', String(bar === i));
        });
        bars.classList.toggle('has-pick', bar !== null);

        $('chart-label').textContent = [category || 'Total spent', bar === null ? '' : labels[bar]].filter(Boolean).join(', ');
        $('chart-total').textContent = rupees(sum(shown));
        $('chart-clear').hidden = !category && bar === null;

        const focus = categories.find(c => c.name === category) || categories[0];
        $('donut-share').textContent = Math.round(focus.total / whole * 100) + '%';
        $('donut-name').textContent = focus.name;
        categories.forEach((c, i) => {
            const dim = Boolean(category) && c.name !== category;
            arcs[i].classList.toggle('is-dim', dim);
            legend[i].setAttribute('aria-pressed', String(c.name === category));
        });

        const biggest = shown.reduce((top, row) => (!top || row.amount > top.amount ? row : top), null);
        $('fact-average').textContent = rupees(Math.round(sum(inCategory) / Number($('charts').dataset.days) / 100) * 100);
        $('fact-biggest').textContent = biggest ? rupees(biggest.amount) : '–';
        $('fact-count').textContent = shown.length;
        rows.forEach(row => { row.node.hidden = !shown.includes(row); });
    }

    $('chart-clear').addEventListener('click', () => { category = bar = null; draw(); });
    draw();
})();
