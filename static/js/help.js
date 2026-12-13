// Help centre: filter the questions as you type.
(() => {
    const questions = [...document.querySelectorAll('.help-topic details')].map(node => ({ node }));
    const topics = [...document.querySelectorAll('.help-topic')];

    $('help-search').addEventListener('input', event => {
        const words = event.target.value.toLowerCase().split(/\s+/).filter(Boolean);
        questions.forEach(q => { q.node.hidden = !words.every(word => q.node.textContent.toLowerCase().includes(word)); });
        topics.forEach(topic => { topic.hidden = !topic.querySelector('details:not([hidden])'); });
        $('help-none').hidden = topics.some(topic => !topic.hidden);
    });
})();
