// Landing page: sample dashboard, savings slider and scroll reveals.
(() => {
    const rupees = n => '₹' + Math.round(n).toLocaleString('en-IN');
    const $ = id => document.getElementById(id);
    const el = (tag, className, text) => {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    };
    const sum = list => list.reduce((a, b) => a + b, 0);

    /* ---------------- Sample dashboard ---------------- */

    // Order and colours are fixed, so a category always looks the same.
    const CATEGORIES = [
        { name: 'Bills', color: '#6446be', budget: 9000 },
        { name: 'Food', color: '#e8743b', budget: 12000 },
        { name: 'Shopping', color: '#3b8ee8', budget: 8000 },
        { name: 'Travel', color: '#2f9e63', budget: 6000 },
    ];

    // Each row is [label, full label, [bills, food, shopping, travel]].
    // The week is the last row of the month, and the month is the last row of the year.
    const RANGES = {
        week: {
            days: 7, budgetScale: 0.25, period: 'this week',
            rows: [
                ['Mon', 'Monday', [0, 320, 0, 120]],
                ['Tue', 'Tuesday', [0, 260, 0, 140]],
                ['Wed', 'Wednesday', [899, 410, 0, 110]],
                ['Thu', 'Thursday', [0, 280, 650, 130]],
                ['Fri', 'Friday', [0, 540, 0, 220]],
                ['Sat', 'Saturday', [0, 860, 1450, 380]],
                ['Sun', 'Sunday', [0, 690, 0, 160]],
            ],
        },
        month: {
            days: 28, budgetScale: 1, period: 'this month',
            rows: [
                ['Week 1', 'Week 1', [6200, 2950, 800, 1100]],
                ['Week 2', 'Week 2', [1499, 2780, 1650, 980]],
                ['Week 3', 'Week 3', [0, 3120, 2400, 1840]],
                ['Week 4', 'Week 4', [899, 3360, 2100, 1260]],
            ],
        },
        year: {
            days: 365, budgetScale: 12, period: 'this year',
            rows: [
                ['Mar', 'March', [8450, 10900, 5200, 3900]],
                ['Apr', 'April', [8450, 11200, 4100, 5600]],
                ['May', 'May', [9100, 10400, 6300, 9800]],
                ['Jun', 'June', [9350, 11600, 3900, 4200]],
                ['Jul', 'July', [8900, 11900, 5600, 3800]],
                ['Aug', 'August', [8700, 12300, 7400, 4600]],
                ['Sep', 'September', [8500, 11100, 4800, 4100]],
                ['Oct', 'October', [8600, 13400, 12900, 6200]],
                ['Nov', 'November', [8600, 12800, 9200, 5900]],
                ['Dec', 'December', [8400, 11700, 7800, 7300]],
                ['Jan', 'January', [8500, 10800, 4300, 3700]],
                ['Feb', 'February', [8598, 12210, 6950, 5180]],
            ],
        },
    };

    // Smallest round step that covers the maximum in four gridlines.
    function axisStep(max) {
        const rough = max / 4;
        const power = 10 ** Math.floor(Math.log10(rough));
        return [1, 1.5, 2, 2.5, 3, 5, 10].map(m => m * power).find(s => s >= rough);
    }

    function drawTrend(rows) {
        const chart = $('trend');
        const totals = rows.map(r => sum(r[2]));
        const peak = totals.indexOf(Math.max(...totals));
        const step = axisStep(totals[peak]);
        const top = step * Math.ceil(totals[peak] / step);

        const plot = el('div', 'chart-plot');
        for (let v = 0; v <= top; v += step) {
            const line = el('div', 'chart-line');
            line.style.bottom = (v / top) * 100 + '%';
            line.append(el('span', '', v >= 1000 ? '₹' + v / 1000 + 'k' : '₹' + v));
            plot.append(line);
        }

        const tip = el('div', 'chart-tip');
        tip.hidden = true;
        const bars = el('div', 'chart-bars');

        rows.forEach(([label, full, values], i) => {
            const column = el('div', 'chart-col');
            column.tabIndex = 0;
            column.setAttribute('role', 'img');
            column.setAttribute('aria-label', `${full}: ${rupees(totals[i])}. ` +
                CATEGORIES.map((c, k) => `${c.name} ${rupees(values[k])}`).join(', '));

            const bar = el('div', 'chart-fill');
            bar.style.height = (totals[i] / top) * 100 + '%';
            if (i === peak) bar.append(el('b', '', rupees(totals[i])));
            CATEGORIES.forEach((c, k) => {
                if (!values[k]) return;
                const part = el('span');
                part.style.flexGrow = values[k];
                part.style.background = c.color;
                bar.append(part);
            });
            column.append(bar, el('span', 'chart-label', label));

            const show = () => {
                tip.replaceChildren(el('strong', '', rupees(totals[i])), el('em', '', full));
                CATEGORIES.forEach((c, k) => {
                    if (!values[k]) return;
                    const row = el('div');
                    const key = el('i');
                    key.style.background = c.color;
                    row.append(key, el('b', '', rupees(values[k])), el('span', '', c.name));
                    tip.append(row);
                });
                tip.hidden = false;
                const center = column.offsetLeft + column.offsetWidth / 2 + bars.offsetLeft;
                const half = tip.offsetWidth / 2;
                tip.style.left = Math.min(Math.max(center, half), plot.offsetWidth - half) + 'px';
            };
            const hide = () => { tip.hidden = true; };
            column.addEventListener('pointerenter', show);
            column.addEventListener('pointerleave', hide);
            column.addEventListener('focus', show);
            column.addEventListener('blur', hide);
            bars.append(column);
        });

        plot.append(bars, tip);
        chart.replaceChildren(plot);
    }

    function drawSplit(byCategory, total) {
        $('split').replaceChildren(...CATEGORIES.map((c, k) => {
            const part = el('span');
            part.style.flexGrow = byCategory[k];
            part.style.background = c.color;
            return part;
        }));
        $('split-list').replaceChildren(...CATEGORIES.map((c, k) => {
            const row = el('li');
            const key = el('i');
            key.style.background = c.color;
            row.append(key, el('span', '', c.name), el('b', '', rupees(byCategory[k])),
                el('small', '', Math.round((byCategory[k] / total) * 100) + '%'));
            return row;
        }));
    }

    function drawMeters(byCategory, scale) {
        $('meters').replaceChildren(...CATEGORIES.map((c, k) => {
            const budget = c.budget * scale;
            const left = budget - byCategory[k];
            const row = el('li', left < 0 ? 'over' : '');
            const track = el('div', 'meter');
            const fill = el('span');
            fill.style.width = Math.min(100, (byCategory[k] / budget) * 100) + '%';
            track.append(fill);
            row.append(el('span', '', c.name),
                el('b', '', left < 0 ? `⚠ ${rupees(-left)} over` : `${rupees(left)} left`),
                track, el('small', '', `${rupees(byCategory[k])} of ${rupees(budget)}`));
            return row;
        }));
    }

    function drawTable(rows, byCategory, total) {
        const line = (cells, tag) => {
            const tr = el('tr');
            cells.forEach((text, i) => {
                const cell = el(i === 0 ? 'th' : tag, '', text);
                if (i === 0) cell.scope = tag === 'th' ? 'col' : 'row';
                tr.append(cell);
            });
            return tr;
        };
        const head = el('thead');
        head.append(line(['Period', ...CATEGORIES.map(c => c.name), 'Total'], 'th'));
        const body = el('tbody');
        rows.forEach(([, full, values]) => body.append(line([full, ...values.map(rupees), rupees(sum(values))], 'td')));
        const foot = el('tfoot');
        foot.append(line(['Total', ...byCategory.map(rupees), rupees(total)], 'td'));
        $('dash-table').replaceChildren(head, body, foot);
    }

    function showRange(name) {
        const { rows, days, budgetScale, period } = RANGES[name];
        const byCategory = CATEGORIES.map((_, k) => sum(rows.map(r => r[2][k])));
        const total = sum(byCategory);
        const left = sum(CATEGORIES.map(c => c.budget)) * budgetScale - total;
        const stat = key => document.querySelector(`[data-stat="${key}"]`);

        stat('total').textContent = rupees(total);
        stat('average').textContent = rupees(total / days);
        stat('top').textContent = CATEGORIES[byCategory.indexOf(Math.max(...byCategory))].name;
        stat('left-label').textContent = (left < 0 ? 'Over budget ' : 'Left to spend ') + period;
        stat('left').textContent = rupees(Math.abs(left));

        drawTrend(rows);
        drawSplit(byCategory, total);
        drawMeters(byCategory, budgetScale);
        drawTable(rows, byCategory, total);
        document.querySelectorAll('[data-range]').forEach(b =>
            b.setAttribute('aria-pressed', String(b.dataset.range === name)));
    }

    document.querySelectorAll('[data-range]').forEach(b =>
        b.addEventListener('click', () => showRange(b.dataset.range)));
    showRange('month');

    /* ---------------- Savings slider ---------------- */

    const slider = $('save-range');
    const monthBars = Array.from({ length: 12 }, () => $('save-bars').appendChild(el('span')));

    function showSavings() {
        const perDay = Number(slider.value);
        const share = perDay / slider.max;
        $('save-day').textContent = rupees(perDay);
        $('save-year').textContent = rupees(perDay * 365);
        slider.style.setProperty('--fill', ((perDay - slider.min) / (slider.max - slider.min)) * 100 + '%');
        monthBars.forEach((bar, i) => { bar.style.height = Math.max(3, share * ((i + 1) / 12) * 100) + '%'; });
    }
    slider.addEventListener('input', showSavings);
    showSavings();

    /* ---------------- "See how it works" video ---------------- */

    const modal = $('video-modal');
    const video = $('video-player');
    let pressedOutside = false;

    $('video-open').addEventListener('click', () => {
        modal.showModal();
        video.play().catch(() => {}); // if autoplay is blocked, the controls still work
    });
    $('video-close').addEventListener('click', () => modal.close());

    // The box fills the dialog, so the dialog itself is only hit on the backdrop.
    // Checking the press too means dragging the seek bar off the edge won't close it.
    modal.addEventListener('pointerdown', e => { pressedOutside = e.target === modal; });
    modal.addEventListener('click', e => {
        if (e.target === modal && pressedOutside) modal.close();
    });

    const speeds = [...document.querySelectorAll('[data-speed]')];
    speeds.forEach(b => b.addEventListener('click', () => {
        video.defaultPlaybackRate = video.playbackRate = Number(b.dataset.speed);
    }));
    // Also keeps the buttons right if the speed is changed from the player's own menu.
    video.addEventListener('ratechange', () => speeds.forEach(b =>
        b.setAttribute('aria-pressed', String(Number(b.dataset.speed) === video.playbackRate))));

    // Runs however the modal was closed, including with the Escape key.
    modal.addEventListener('close', () => {
        video.pause();
        video.currentTime = 0;
    });

    /* ---------------- Scroll reveals ---------------- */

    if ('IntersectionObserver' in window && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
        const observer = new IntersectionObserver(entries => entries.forEach(entry => {
            if (!entry.isIntersecting) return;
            entry.target.classList.remove('is-waiting');
            observer.unobserve(entry.target);
        }), { threshold: 0.1 });
        document.querySelectorAll('[data-reveal]').forEach(node => {
            node.classList.add('is-waiting');
            observer.observe(node);
        });
    }
})();
