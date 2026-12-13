// Import: show the chosen file, then collect the ticked payments from the review list.
(() => {
    const picker = $('import-form'), review = $('review');
    if (picker) {
        const file = picker.elements.file;
        file.addEventListener('change', () => {
            const chosen = file.files[0], large = chosen && chosen.size > 5 * 1024 * 1024;
            $('drop-name').textContent = large ? "That's over 5 MB. Export fewer months." : chosen ? chosen.name : 'Choose a statement';
            if (large) file.value = '';
        });
        ['dragover', 'dragleave', 'drop'].forEach(type => $('drop').addEventListener(type, event => {
            event.preventDefault();
            $('drop').classList.toggle('is-over', type === 'dragover');
            if (type === 'drop' && event.dataTransfer.files.length) { file.files = event.dataTransfer.files; file.dispatchEvent(new Event('change')); }
        }));
    }
    if (!review) return;
    const rows = [...review.querySelectorAll('li')];
    const ticked = () => rows.filter(row => row.querySelector('[type=checkbox]').checked);
    function draw() {
        const picked = ticked(), sum = kind => picked.filter(row => row.dataset.kind === kind).reduce((total, row) => total + Number(row.dataset.amount), 0);
        $('review-total').textContent = `${picked.length} chosen: ${rupees(sum('out'))} out, ${rupees(sum('in'))} in`;
        review.querySelector('.button').disabled = !picked.length;
    }
    review.addEventListener('change', draw);
    review.addEventListener('submit', () => {
        review.elements.picked.value = JSON.stringify(ticked().map(row => ({
            date: row.dataset.date, amount: Number(row.dataset.amount), kind: row.dataset.kind,
            name: row.querySelector('[data-name]').value.trim(), group: row.querySelector('select').value,
        })));
    });
    draw();
})();
