// Helpers shared by the feature pages.
const $ = id => document.getElementById(id);

function rupees(paise) {
    const value = Math.abs(paise) / 100;
    return (paise < 0 ? '-' : '') + '₹' + value.toLocaleString('en-IN', { minimumFractionDigits: value % 1 ? 2 : 0, maximumFractionDigits: 2 });
}

// The same rule as the server: "1,250.50" becomes 125050, anything invalid becomes null.
function readPaise(text) {
    const clean = text.replace(/,/g, '').trim();
    if (!/^\d{1,9}(\.\d{1,2})?$/.test(clean)) return null;
    const paise = Math.round(Number(clean) * 100);
    return paise > 0 && paise <= 1e9 ? paise : null;
}

// Says why an amount was refused: too large isn't the same as not above zero.
const amountProblem = (text, otherwise) => {
    const clean = text.replace(/,/g, '').trim();
    return /^\d+(\.\d*)?$/.test(clean) && Number(clean) > 1e7 ? 'The most you can enter is ₹1,00,00,000 (one crore).' : otherwise;
};

// An even daily share, rounded down to whole rupees like the server does.
const perDay = (paise, days) => Math.floor(Math.max(0, paise) / days / 100) * 100;

const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;

function countUp(node, paise) {
    if (calm) { node.textContent = rupees(paise); return; }
    const start = performance.now();
    const step = now => {
        const t = Math.min(1, (now - start) / 900);
        node.textContent = t < 1 ? rupees(Math.round(paise * (1 - (1 - t) ** 4) / 100) * 100) : rupees(paise);
        if (t < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
}
document.querySelectorAll('[data-count]').forEach(node => countUp(node, Number(node.dataset.count)));

// Fill the coloured part of a slider.
function paintSlider(slider) {
    const { min, max, value } = slider;
    slider.style.setProperty('--fill', (max > min ? (value - min) / (max - min) * 100 : 0) + '%');
}
document.querySelectorAll('.slider').forEach(slider => {
    paintSlider(slider);
    slider.addEventListener('input', () => paintSlider(slider));
});

// Text boxes with data-paired="slider-id" move with their slider, and the other way round.
document.querySelectorAll('[data-paired]').forEach(input => {
    const slider = $(input.dataset.paired);
    const follow = () => {
        const paise = readPaise(input.value);
        if (paise && paise / 100 > slider.max) slider.max = Math.ceil(paise / 100);
        slider.value = paise ? paise / 100 : slider.min;
        paintSlider(slider);
    };
    if (input.value) follow();
    input.addEventListener('input', follow);
    slider.addEventListener('input', () => {
        input.value = Number(slider.value) ? slider.value : '';
        input.form.dispatchEvent(new Event('change'));
    });
    input.form.addEventListener('restored', follow);
});

document.querySelectorAll('[data-confirm]').forEach(form => form.addEventListener('submit', event => {
    if (!confirm(form.dataset.confirm)) event.preventDefault();
}));

// Shrinking the photo first makes it quick to send, and drops the place and time stored inside it.
async function shrink(file) {
    const image = await createImageBitmap(file), scale = Math.min(1, 1000 / Math.max(image.width, image.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(image.width * scale);
    canvas.height = Math.round(image.height * scale);
    canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
    return new Promise(done => canvas.toBlob(done, 'image/jpeg', 0.85));
}
