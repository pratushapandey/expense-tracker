// Signing in with a tap on another device: ask every two seconds whether it has been tapped, then carry on.
(() => {
    const box = document.getElementById('tap-wait');
    if (box.dataset.state !== 'waiting' && box.dataset.state !== 'yes') return;
    const timer = setInterval(async () => {
        let state;
        try { ({ state } = await (await fetch('/login/code/tapped')).json()); } catch { return; } // try again next time
        if (state === 'waiting') return;
        clearInterval(timer);
        if (state === 'yes') document.getElementById('tap-form').submit();
        else location.reload();
    }, 2000);
})();
