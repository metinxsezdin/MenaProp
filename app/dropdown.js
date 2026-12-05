// The app's own drop-downs. Every <select> on the page keeps working as before (same value, same change events) but
// is shown as a pill with a soft list under it instead of the Windows list. Works for selects the page adds later
// and for lists that are refilled (the Prism project list): the list is read from the select each time it opens.
(function () {
  const CHEV = '<svg class="i" viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg>';
  const CHECK = '<svg class="i" viewBox="0 0 24 24"><path d="M20 6 9 17l-5-5"/></svg>';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
  const BS = String.fromCharCode(92);
  let open = null;                                   // {sel, btn, pop}
  const label = sel => { const o = sel.options[sel.selectedIndex]; return o ? o.textContent : ''; };
  function close() { if (!open) return; open.pop.remove(); open.btn.classList.remove('open'); open = null; }
  function sync(sel) {
    const b = sel._dd;
    if (!b) return;
    const t = label(sel);
    if (b.firstChild.textContent !== t) b.firstChild.textContent = t;
    b.hidden = sel.hidden; b.disabled = sel.disabled;
  }
  function show(sel) {
    const btn = sel._dd;
    if (open && open.sel === sel) return close();
    close();
    const opts = [...sel.options], names = opts.map(o => o.textContent);
    const pop = document.createElement('div');
    pop.className = 'ddpop';
    pop.innerHTML = opts.map((o, i) => {
      // two entries with the same name (two Prism projects called alike): say where each one is
      const twin = names.indexOf(o.textContent) !== names.lastIndexOf(o.textContent) && (o.value.includes('/') || o.value.includes(BS));
      const where = twin ? o.value.split(BS).join('/').split('/').slice(0, -2).slice(-3).join(' / ') : '';
      return `<button type="button" data-i="${i}" class="${i === sel.selectedIndex ? 'on' : ''}"${o.disabled ? ' disabled' : ''}>`
        + `<span>${esc(o.textContent)}${where ? `<small>${esc(where)}</small>` : ''}</span>${i === sel.selectedIndex ? CHECK : ''}</button>`;
    }).join('') || '<div class="ddnone">Nothing to pick</div>';
    document.body.appendChild(pop);
    const r = btn.getBoundingClientRect(), anchor = (btn.closest('.plib') || btn).getBoundingClientRect();
    const w = Math.max(anchor.width, 160);
    pop.style.minWidth = w + 'px';
    const h = pop.offsetHeight, below = innerHeight - r.bottom - 12, up = below < Math.min(h, 180) && r.top > below;
    pop.style.maxHeight = Math.max(120, (up ? r.top : innerHeight - r.bottom) - 16) + 'px';
    pop.style.left = Math.max(8, Math.min(anchor.left, innerWidth - pop.offsetWidth - 8)) + 'px';
    if (up) { pop.style.bottom = (innerHeight - anchor.top + 6) + 'px'; pop.classList.add('up'); } else pop.style.top = (anchor.bottom + 6) + 'px';
    btn.classList.add('open');
    open = {sel, btn, pop};
    const cur = pop.querySelector('.on'); if (cur) cur.scrollIntoView({block: 'nearest'});
    pop.addEventListener('click', e => {
      const b = e.target.closest('[data-i]');
      if (!b || b.disabled) return;
      const i = +b.dataset.i;
      close();
      if (i === sel.selectedIndex) return;
      sel.selectedIndex = i; sync(sel);
      sel.dispatchEvent(new Event('input', {bubbles: true}));
      sel.dispatchEvent(new Event('change', {bubbles: true}));
    });
  }
  function enhance(sel) {
    if (sel._dd || sel.hasAttribute('data-native')) return;
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'dd'; b.title = sel.title || '';
    b.innerHTML = '<span></span>' + CHEV;
    sel.classList.add('ddsrc'); sel._dd = b;
    sel.insertAdjacentElement('afterend', b);
    b.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); show(sel); });
    b.addEventListener('keydown', e => {                       // arrows change the value without opening, like a select
      if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
      e.preventDefault();
      let i = sel.selectedIndex;
      do { i += e.key === 'ArrowDown' ? 1 : -1; } while (sel.options[i] && sel.options[i].disabled);
      if (!sel.options[i]) return;
      sel.selectedIndex = i; sync(sel);
      sel.dispatchEvent(new Event('input', {bubbles: true})); sel.dispatchEvent(new Event('change', {bubbles: true}));
    });
    sel.addEventListener('change', () => sync(sel));
    sync(sel);
  }
  const scan = () => document.querySelectorAll('select').forEach(enhance);
  scan();
  new MutationObserver(scan).observe(document.body, {childList: true, subtree: true});
  setInterval(() => document.querySelectorAll('select.ddsrc').forEach(sync), 400);      // values the page sets itself
  document.addEventListener('click', e => { if (open && !e.target.closest('.ddpop')) close(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape') close(); });
  addEventListener('resize', close);
  document.addEventListener('scroll', e => { if (open && !open.pop.contains(e.target)) close(); }, true);
})();
