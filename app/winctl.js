// The page's own window buttons (minimise, maximise, close) and edge / corner resize zones, for the frameless app window.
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
  // resize from all four edges and corners: one request at a time so calls never pile up
  let drag = null, busy = false, want = null, seq = 0;
  const end = () => { seq++; drag = null; };
  ['n', 's', 'e', 'w', 'nw', 'ne', 'sw', 'se'].forEach(edge => {
    const el = document.createElement('i');
    el.className = 'winrz' + (edge === 'se' ? ' wingrip' : '');
    el.dataset.edge = edge;
    document.body.appendChild(el);
    el.addEventListener('pointerdown', async e => {
      if (e.button !== 0 || !api() || document.body.classList.contains('maxed')) return;
      e.preventDefault(); el.setPointerCapture(e.pointerId);
      const id = ++seq;
      const [x, y, w, h] = api().win_bounds ? await api().win_bounds() : [0, 0, ...(await api().win_rect())];
      if (id !== seq) return;                                     // pointer already released while reading bounds
      const k = w / window.innerWidth || 1;                       // window units per page pixel (display scaling)
      drag = {edge, mx: e.screenX, my: e.screenY, x, y, w, h, k};
    });
    el.addEventListener('pointermove', async e => {
      if (!drag) return;
      const dx = Math.round((e.screenX - drag.mx) * drag.k);      // round once so opposite edge stays exact
      const dy = Math.round((e.screenY - drag.my) * drag.k);
      let {x, y, w, h, edge: ed} = drag;
      if (ed.includes('e')) w += dx;
      if (ed.includes('w')) { x += dx; w -= dx; }
      if (ed.includes('s')) h += dy;
      if (ed.includes('n')) { y += dy; h -= dy; }
      want = [x, y, w, h, ed];
      if (busy) return;
      busy = true;
      while (want) {
        const [nx, ny, nw, nh, ne] = want; want = null;
        try {
          if (api().win_set_bounds) await api().win_set_bounds(nx, ny, nw, nh, ne);
          else await api().win_resize(nw, nh);
        } catch (err) { /* next move retries */ }
      }
      busy = false;
    });
    el.addEventListener('pointerup', end);
    el.addEventListener('pointercancel', end);
  });
})();
