// The page's own window buttons (minimise, maximise, close) and resize corner, for the frameless app window.
// They appear only inside the app window (window.pywebview); in a plain browser the page has none.
// Dragging: elements with class "pywebview-drag-region" move the window (only the bar itself, not the buttons in it).
(function () {
  const I = d => `<svg class="i" viewBox="0 0 24 24">${d}</svg>`;
  const host = document.getElementById('winctl');
  if (!host) return;
  host.innerHTML = `<button data-w="min" title="Minimise">${I('<path d="M5 12h14"/>')}</button>`
    + `<button data-w="max" title="Maximise / restore">${I('<rect x="5" y="5" width="14" height="14" rx="2"/>')}</button>`
    + `<button data-w="close" class="x" title="Close">${I('<path d="M18 6 6 18"/><path d="m6 6 12 12"/>')}</button>`;
  // the bar that holds the buttons moves the window, except where something in it is clickable
  const bar = host.closest('header');
  [bar, ...bar.querySelectorAll('*')].forEach(el => { if (!el.closest('button,input,select,a,label,.bellpop,.winctl')) el.classList.add('pywebview-drag-region'); });
  const grip = document.createElement('i');
  grip.className = 'wingrip'; document.body.appendChild(grip);
  const api = () => window.pywebview && window.pywebview.api;
  const on = () => { if (api() && api().win_close) document.body.classList.add('win'); };
  window.addEventListener('pywebviewready', on); on();
  const toggleMax = async () => { const m = await api().win_toggle_max(); document.body.classList.toggle('maxed', !!m); };
  host.addEventListener('click', e => {
    const b = e.target.closest('[data-w]');
    if (!b || !api()) return;
    if (b.dataset.w === 'min') api().win_minimize();
    else if (b.dataset.w === 'close') api().win_close();
    else toggleMax();
  });
  document.addEventListener('dblclick', e => { if (api() && e.target.classList && e.target.classList.contains('pywebview-drag-region')) toggleMax(); });
  // resize corner: the window follows the pointer; one request at a time so they never pile up
  let drag = null, busy = false, want = null;
  grip.addEventListener('pointerdown', async e => {
    if (!api()) return;
    e.preventDefault(); grip.setPointerCapture(e.pointerId);
    const [w, h] = await api().win_rect();
    const k = w / window.innerWidth || 1;                       // window units per page pixel (display scaling)
    drag = {x: e.screenX, y: e.screenY, w, h, k};
  });
  grip.addEventListener('pointermove', async e => {
    if (!drag) return;
    want = [drag.w + (e.screenX - drag.x) * drag.k, drag.h + (e.screenY - drag.y) * drag.k];
    if (busy) return;
    busy = true;
    while (want) { const [w, h] = want; want = null; try { await api().win_resize(Math.round(w), Math.round(h)); } catch (x) { /* next move retries */ } }
    busy = false;
  });
  const end = () => { drag = null; };
  grip.addEventListener('pointerup', end); grip.addEventListener('pointercancel', end);
})();
