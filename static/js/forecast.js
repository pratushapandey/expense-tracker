// 30-day forecast: the same sums as the server, redone as the balance, daily spending or ticked payments change.
(() => {
    const { balance: saved, daily: usual, events, labels } = JSON.parse($('forecast').dataset.outlook);
    const input = $('balance-form').elements.balance, slider = $('ahead-daily'), plot = $('ahead-plot'), tip = $('ahead-tip');
    const svg = plot.querySelector('svg');
    const ranges = [...document.querySelectorAll('[data-days]')];
    const boxes = [...document.querySelectorAll('[data-event]')];
    let days = 30, line = [], moved = false, at = null, typed = false;

    const readBalance = text => (/^0+(\.0{1,2})?$/.test(text.trim()) ? 0 : readPaise(text));
    const counted = day => events.filter((event, i) => event.day === day && boxes[i].checked);
    const escape = text => Object.assign(document.createElement('i'), { textContent: text }).innerHTML;
    const short = paise => {
        const value = Math.abs(paise) / 100, sign = paise < 0 ? '-' : '';
        return sign + '₹' + (value >= 1e5 ? +(value / 1e5).toFixed(1) + 'L' : value >= 1000 ? +(value / 1000).toFixed(1) + 'k' : value);
    };

    function update() {
        const start = typed ? readBalance(input.value) : saved;
        const ready = start !== null;
        $('ahead-chart').hidden = $('ahead-table').hidden = !ready;
        if (!ready) {
            $('ahead-title').textContent = 'Will your money last the month?';
            $('ahead-text').textContent = "Enter today's balance to see where it's heading.";
            return;
        }
        // The slider works in steps of ₹10, so keep the exact average until it is moved.
        const daily = moved ? Number(slider.value) * 100 : usual;
        line = [start];
        for (let day = 1; day <= 30; day++) line.push(line[day - 1] - daily + counted(day).reduce((sum, event) => sum + event.amount, 0));

        ranges.forEach(button => {
            const amount = line[button.dataset.days];
            button.querySelector('b').textContent = rupees(amount);
            button.classList.toggle('is-short', amount < 0);
            button.setAttribute('aria-pressed', String(Number(button.dataset.days) === days));
        });
        $('ahead-daily-text').textContent = rupees(daily);
        $('ahead-reset').hidden = !moved;

        const gone = line.findIndex(amount => amount < 0);
        const low = line.indexOf(Math.min(...line));
        $('ahead-title').textContent = gone >= 0 ? `⚠ Money may run short on ${labels[gone]}` : 'Your money should last 30 days';
        $('ahead-text').textContent = gone >= 0
            ? `You could be ${rupees(-line[low])} short by ${labels[low]}. Try spending less a day, or untick a payment you can move.`
            : `The lowest point is ${rupees(line[low])} on ${labels[low]}.`;
        $('ahead-rows').innerHTML = line.map((amount, day) => `<tr><td>${labels[day]}</td><td>${day
            ? counted(day).map(event => escape(event.name)).join(', ') || '–' : 'Today'}</td><td>${rupees(amount)}</td></tr>`).join('');
        draw();
    }

    let place = null;
    function draw() {
        const width = plot.clientWidth, height = 280, left = 52, right = 14, top = 14, bottom = 30;
        if (!width) return;
        const shown = line.slice(0, days + 1);
        const peak = Math.max(...shown, 0), floor = Math.min(...shown, 0);
        // Round the gridlines to 1, 2 or 5 times a power of ten.
        const rough = (peak - floor || 10000) / 4, power = 10 ** Math.floor(Math.log10(rough));
        const gap = [1, 2, 5, 10].find(n => n * power >= rough) * power;
        const high = Math.max(gap, Math.ceil(peak / gap) * gap), least = Math.floor(floor / gap) * gap;
        const x = day => left + day / days * (width - left - right);
        const y = amount => top + (high - amount) / (high - least) * (height - top - bottom);
        place = { x, y };

        let grid = '';
        for (let tick = least; tick <= high + gap / 2; tick += gap) {
            grid += `<line x1="${left}" x2="${width - right}" y1="${y(tick)}" y2="${y(tick)}" class="${Math.abs(tick) < gap / 2 ? 'is-zero' : ''}"/><text x="${left - 8}" y="${y(tick) + 4}" text-anchor="end">${short(Math.round(tick))}</text>`;
        }
        const every = days === 7 ? (width < 480 ? 2 : 1) : days / (width < 480 ? 3 : 5);
        for (let day = 0; day <= days; day += every) {
            grid += `<text x="${x(day)}" y="${height - 8}" text-anchor="${day === 0 ? 'start' : day === days ? 'end' : 'middle'}">${day ? labels[day] : 'Today'}</text>`;
        }
        const path = shown.map((amount, day) => `${day ? 'L' : 'M'}${x(day).toFixed(1)} ${y(amount).toFixed(1)}`).join('');
        const area = `${path}L${x(days)} ${y(0)}L${x(0)} ${y(0)}Z`;
        const dots = shown.map((amount, day) => (day && counted(day).length
            ? `<circle cx="${x(day)}" cy="${y(amount)}" r="5" class="${amount < 0 ? 'is-short' : ''}"/>` : '')).join('');
        svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
        svg.innerHTML = `<defs><clipPath id="above"><rect width="${width}" height="${y(0)}"/></clipPath><clipPath id="below"><rect y="${y(0)}" width="${width}" height="${height}"/></clipPath></defs>
            <g class="grid">${grid}</g>
            <g clip-path="url(#above)"><path class="area" d="${area}"/><path class="line" d="${path}"/></g>
            <g clip-path="url(#below)" class="is-short"><path class="area" d="${area}"/><path class="line" d="${path}"/></g>
            ${dots}<g id="cross" visibility="hidden"><line y1="${top}" y2="${height - bottom}"/><circle r="6"/></g>`;
        const low = shown.indexOf(Math.min(...shown));
        plot.setAttribute('aria-label', `Expected balance over ${days} days: from ${rupees(shown[0])} to ${rupees(shown[days])}, lowest ${rupees(shown[low])} on ${labels[low]}. Use the arrow keys to read each day.`);
        if (at !== null) point(Math.min(at, days));
    }

    function point(day) {
        at = day;
        const cross = svg.querySelector('#cross');
        if (day === null) { tip.hidden = true; cross?.setAttribute('visibility', 'hidden'); return; }
        const [bar, dot] = cross.children;
        cross.setAttribute('visibility', 'visible');
        bar.setAttribute('x1', place.x(day)); bar.setAttribute('x2', place.x(day));
        dot.setAttribute('cx', place.x(day)); dot.setAttribute('cy', place.y(line[day]));
        tip.innerHTML = `<span>${day ? labels[day] : 'Today'}</span><b>${rupees(line[day])}</b>`
            + counted(day).map(event => `<small>${escape(event.name)} ${event.amount > 0 ? '+' : ''}${rupees(event.amount)}</small>`).join('');
        tip.hidden = false;
        const half = tip.offsetWidth / 2;
        tip.style.left = Math.max(half, Math.min(plot.clientWidth - half, place.x(day))) + 'px';
    }

    plot.addEventListener('pointermove', event => {
        const box = plot.getBoundingClientRect(), from = place.x(0), to = place.x(days);
        point(Math.max(0, Math.min(days, Math.round((event.clientX - box.left - from) / (to - from) * days))));
    });
    plot.addEventListener('pointerleave', () => point(null));
    plot.addEventListener('blur', () => point(null));
    plot.addEventListener('keydown', event => {
        const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
        if (!move) return;
        event.preventDefault();
        point(Math.max(0, Math.min(days, (at ?? (move > 0 ? -1 : days + 1)) + move)));
    });
    ranges.forEach(button => button.addEventListener('click', () => { days = Number(button.dataset.days); at = null; tip.hidden = true; update(); }));
    boxes.forEach(box => box.addEventListener('change', update));
    slider.addEventListener('input', () => { moved = true; update(); });
    $('ahead-reset').addEventListener('click', () => { moved = false; slider.value = usual / 100; paintSlider(slider); update(); });
    ['input', 'restored'].forEach(type => $('balance-form').addEventListener(type, () => { typed = Boolean(input.value.trim()) || saved === null; update(); }));
    new ResizeObserver(() => { if (line.length) draw(); }).observe(plot);
    update();
})();
