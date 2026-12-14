/* Subtitles on or off, with the button or the C key. The choice is remembered for the next video if preference storage is allowed. */
document.querySelectorAll('[data-subtitles]').forEach(button => {
    const KEY = 'cashlume.subtitles';
    const video = button.closest('.tutorial, .video-modal').querySelector('video');
    const track = video.textTracks[0];
    let on = true;
    try { on = localStorage.getItem(KEY) !== 'off'; } catch { /* on */ }
    const show = () => button.setAttribute('aria-pressed', String(track.mode === 'showing'));
    const set = value => {
        track.mode = value ? 'showing' : 'disabled';
        show();
    };
    const choose = value => {
        set(value);
        if (allowsCookies('preferences')) try { localStorage.setItem(KEY, value ? 'on' : 'off'); } catch { /* only for this video */ }
    };
    set(on);
    button.addEventListener('click', () => choose(track.mode !== 'showing'));
    video.addEventListener('keydown', event => {
        if (event.key.toLowerCase() === 'c' && !event.ctrlKey && !event.metaKey && !event.altKey) choose(track.mode !== 'showing');
    });
    video.textTracks.addEventListener('change', show); // the player's own menu can change it too
});
