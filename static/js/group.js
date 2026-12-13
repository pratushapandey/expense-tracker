// Group page: each person's share as you type, evenly or by custom amounts.
(() => {
    const form = $('share-form'), { amount, how, paid_by: payer } = form.elements;
    const people = [...form.querySelectorAll('[data-with]')].map(box => ({
        id: box.dataset.with, box, each: form.querySelector(`[data-each="${box.dataset.with}"]`), share: form.querySelector(`[data-share="${box.dataset.with}"]`),
    }));

    function draw() {
        const total = readPaise(amount.value) || 0, custom = how.value === 'custom';
        const chosen = people.filter(person => person.box.checked);
        const each = chosen.length ? Math.floor(total / chosen.length) : 0;
        const extra = chosen.find(person => person.id === payer.value) || chosen[0];
        people.forEach(person => {
            person.share.parentElement.hidden = !custom;
            person.box.disabled = custom;
            person.each.hidden = custom;
            person.each.textContent = person.box.checked ? rupees(each + (person === extra ? total - each * chosen.length : 0)) : '–';
        });
        const left = total - people.reduce((sum, person) => sum + (readPaise(person.share.value) || 0), 0);
        $('share-note').textContent = !custom ? (chosen.length ? `Split between ${chosen.length}.` : 'Choose who shares this.')
            : !left ? (total ? '✓ The shares add up.' : 'Enter the amount first.') : left > 0 ? `${rupees(left)} still to share out.` : `${rupees(-left)} too much.`;
        $('share-category').hidden = !$('share-log').checked;
    }
    ['input', 'change'].forEach(type => form.addEventListener(type, draw));
    draw();

    $('copy').addEventListener('click', async () => {
        $('invite').select();
        try { await navigator.clipboard.writeText($('invite').value); $('copy').textContent = 'Copied'; } catch { $('copy').textContent = 'Press copy'; }
    });
})();
