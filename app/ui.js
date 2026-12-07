// MenaProp's own small interface parts, used instead of what Windows / the browser would draw:
//   uiConfirm(text) / uiPrompt(text, value) / alert(text)   a dialog in the app's look (they return promises)
//   tooltips for every [title]                              a dark pill instead of the yellow Windows tip
//   colour fields                                           a swatch with our own picker instead of the Windows one
//   range sliders                                           the track fills up to the knob (CSS reads --p)
// Loaded before app.js; the first-run rack loads it for the tooltips.
(function () {
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));

  // ---------------------------------------------------------------- dialogs
  let chain = Promise.resolve();                       // one dialog at a time, in the order they were asked
  function dialog(o) {
    const run = () => new Promise(done => {
      const el = document.createElement('div');
      el.className = 'dlg';
      const parts = String(o.text || '').split('\n\n');
      el.innerHTML = `<div class="dlgwin${o.kind ? ' ' + o.kind : ''}" role="dialog" aria-modal="true">
        <p class="dt">${esc(parts[0])}</p>${parts.length > 1 ? `<p class="dd2">${esc(parts.slice(1).join('\n\n'))}</p>` : ''}
        ${o.input ? `<input class="di" value="${esc(o.value || '')}" placeholder="${esc(o.hint || '')}" autocomplete="off" spellcheck="false">` : ''}
        <div class="db${o.alt ? ' three' : ''}">${o.cancel ? `<button type="button" class="hbtn" data-x="no">${esc(o.cancel)}</button>` : ''}${o.alt ? `<button type="button" class="hbtn" data-x="alt">${esc(o.alt)}</button>` : ''}<button type="button" class="cta" data-x="yes">${esc(o.ok || 'OK')}</button></div></div>`;
      document.body.appendChild(el);
      const inp = el.querySelector('.di');
      const end = yes => { el.classList.add('out'); document.removeEventListener('keydown', key, true); setTimeout(() => el.remove(), 160); done(o.input ? (yes ? inp.value : null) : yes); };
      const key = e => {
        if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); end(false); }
        else if (e.key === 'Enter' && (!e.target.closest || !e.target.closest('textarea'))) { e.preventDefault(); e.stopPropagation(); end(true); }
      };
      document.addEventListener('keydown', key, true);
      el.addEventListener('mousedown', e => { if (e.target === el && o.cancel) end(false); });
      el.addEventListener('click', e => { const b = e.target.closest('[data-x]'); if (b) end(b.dataset.x === 'alt' ? 'alt' : b.dataset.x === 'yes'); });
      (inp || el.querySelector('.cta')).focus(); if (inp) inp.select();
    });
    const p = chain.then(run, run);
    chain = p.catch(() => {});
    return p;
  }
  window.uiConfirm = (text, ok) => dialog({text, ok: ok || 'Continue', cancel: 'Cancel'});
  window.uiChoice = (text, ok, alt) => dialog({text, ok, alt, cancel: 'Cancel'});      // true (ok) | 'alt' | false
  window.uiPrompt = (text, value, hint, ok) => dialog({text, input: true, value, hint, ok: ok || 'Save', cancel: 'Cancel'});
  window.uiAlert = text => dialog({text, ok: 'OK', kind: 'warn'});
  window.alert = text => { window.uiAlert(text); };

  // ---------------------------------------------------------------- tooltips
  let tip = null, tipFor = null, timer = 0;
  const hideTip = () => { clearTimeout(timer); tipFor = null; if (tip) { tip.remove(); tip = null; } };
  document.addEventListener('mouseover', e => {
    const el = e.target.closest && e.target.closest('[title],[data-tip]');
    if (!el) return hideTip();
    if (el.hasAttribute('title')) { if (el.title) el.dataset.tip = el.title; else delete el.dataset.tip; el.removeAttribute('title'); }
    if (el === tipFor) return;
    hideTip();
    if (!el.dataset.tip) return;
    tipFor = el;
    timer = setTimeout(() => {
      if (!document.contains(el)) return;
      tip = document.createElement('div');
      tip.className = 'uitip'; tip.textContent = el.dataset.tip;
      document.body.appendChild(tip);
      const r = el.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight;
      const up = r.bottom + h + 12 > innerHeight;
      tip.style.left = Math.max(8, Math.min(r.left + r.width / 2 - w / 2, innerWidth - w - 8)) + 'px';
      tip.style.top = (up ? r.top - h - 8 : r.bottom + 8) + 'px';
    }, 450);
  });
  ['mousedown', 'keydown', 'wheel'].forEach(ev => document.addEventListener(ev, hideTip, true));
  document.addEventListener('mouseleave', hideTip);

  // ---------------------------------------------------------------- range sliders: fill up to the knob
  const fill = el => { const a = +el.min || 0, b = el.max === '' ? 100 : +el.max; el.style.setProperty('--p', ((el.value - a) / ((b - a) || 1) * 100) + '%'); };
  document.addEventListener('input', e => { if (e.target.matches && e.target.matches('input[type=range]')) fill(e.target); }, true);

  // ---------------------------------------------------------------- colour fields
  const hsv2hex = (h, s, v) => {
    const f = n => { const k = (n + h / 60) % 6; return Math.round(255 * (v - v * s * Math.max(0, Math.min(k, 4 - k, 1)))); };
    return '#' + [f(5), f(3), f(1)].map(x => x.toString(16).padStart(2, '0')).join('');
  };
  const hex2hsv = hex => {
    const m = /^#?([0-9a-f]{6})$/i.exec(hex || '') || [0, '808080'], n = parseInt(m[1], 16);
    const r = (n >> 16) / 255, g = (n >> 8 & 255) / 255, b = (n & 255) / 255, mx = Math.max(r, g, b), d = mx - Math.min(r, g, b);
    const h = !d ? 0 : mx === r ? ((g - b) / d + 6) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return [h * 60, mx ? d / mx : 0, mx];
  };
  let cp = null;
  const closeCp = () => { if (cp) { cp.pop.remove(); cp = null; } };
  function openCp(inp, btn) {
    if (cp && cp.inp === inp) return closeCp();
    closeCp();
    let [h, s, v] = hex2hsv(inp.value);
    const pop = document.createElement('div');
    pop.className = 'cpop';
    pop.innerHTML = '<div class="cpsv"><i></i></div><input type="range" class="cphue" min="0" max="360" step="1"><div class="cprow"><span class="cpsw"></span><input class="cphex" maxlength="7" spellcheck="false"></div>';
    document.body.appendChild(pop);
    const sv = pop.querySelector('.cpsv'), dot = sv.firstChild, hue = pop.querySelector('.cphue'), hex = pop.querySelector('.cphex'), sw = pop.querySelector('.cpsw');
    const r = btn.getBoundingClientRect();
    pop.style.left = Math.max(8, Math.min(r.left, innerWidth - 232)) + 'px';
    pop.style.top = (r.bottom + 236 > innerHeight ? r.top - 228 : r.bottom + 6) + 'px';
    const paint = (push, keepHex) => {
      const c = hsv2hex(h, s, v);
      sv.style.background = `linear-gradient(to top,#000,transparent),linear-gradient(to right,#fff,hsl(${h} 100% 50%))`;
      dot.style.left = s * 100 + '%'; dot.style.top = (1 - v) * 100 + '%';
      hue.value = h; sw.style.background = c; btn.style.setProperty('--col', c);
      if (!keepHex) hex.value = c;
      if (push && inp.value !== c) { inp.value = c; inp.dispatchEvent(new Event('input', {bubbles: true})); inp.dispatchEvent(new Event('change', {bubbles: true})); }
    };
    const drag = e => { const b = sv.getBoundingClientRect(); s = Math.max(0, Math.min(1, (e.clientX - b.left) / b.width)); v = 1 - Math.max(0, Math.min(1, (e.clientY - b.top) / b.height)); paint(true); };
    sv.addEventListener('pointerdown', e => { sv.setPointerCapture(e.pointerId); drag(e); sv.onpointermove = drag; });
    sv.addEventListener('pointerup', () => { sv.onpointermove = null; });
    hue.addEventListener('input', () => { h = +hue.value; paint(true); });
    hex.addEventListener('input', () => { const t = hex.value.trim(); if (/^#?[0-9a-f]{6}$/i.test(t)) { [h, s, v] = hex2hsv(t); paint(true, true); } });
    paint(false);
    cp = {inp, pop};
  }
  function enhanceColour(inp) {
    if (inp._sw) return;
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'swbtn'; b.style.setProperty('--col', inp.value);
    inp._sw = b; inp.classList.add('cpsrc');
    inp.insertAdjacentElement('afterend', b);
    b.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); openCp(inp, b); });
  }
  const scan = () => { document.querySelectorAll('input[type=color]').forEach(enhanceColour); document.querySelectorAll('input[type=range]').forEach(el => { if (!el.style.getPropertyValue('--p')) fill(el); }); };
  scan();
  new MutationObserver(scan).observe(document.body, {childList: true, subtree: true});
  document.addEventListener('mousedown', e => { if (cp && !e.target.closest('.cpop,.swbtn')) closeCp(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape') closeCp(); });
})();
