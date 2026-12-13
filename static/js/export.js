// Download: the sheet previews exactly what the file will hold.
(() => {
    const rows = JSON.parse($('export-data').textContent).reverse(); // oldest first, like the file
    const form = $('export-form');
    const PREVIEW = 8;

    function draw() {
        const { from, to, category } = form.elements;
        const shown = rows.filter(r => r.date >= from.value && r.date <= to.value && (!category.value || r.category === category.value));
        $('sheet-rows').replaceChildren(...shown.slice(0, PREVIEW).map(r => {
            const line = document.createElement('tr');
            for (const text of [r.date, r.category, (r.amount / 100).toFixed(2), r.note]) line.insertCell().textContent = text;
            return line;
        }));
        $('sheet-more').textContent = !shown.length ? 'Nothing in these dates' : shown.length > PREVIEW ? `and ${shown.length - PREVIEW} more` : 'Total';
        $('sheet-total').textContent = shown.length ? rupees(shown.reduce((sum, r) => sum + r.amount, 0)) : '';
        $('export-count').textContent = document.body.hasAttribute('data-guest') ? 'my expenses' : `${shown.length} expense${shown.length === 1 ? '' : 's'}`;
    }
    ['input', 'restored'].forEach(type => form.addEventListener(type, draw));
    draw();
})();
