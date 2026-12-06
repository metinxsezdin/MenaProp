// MenaProp first run: the patch bay. One rack where the tools the pipeline needs are set up; nothing is run here.
// Each pipeline stage is a module, each tool an outlet on the shelf; a tool that is ready on this computer is patched
// (a cable from its outlet to its socket). A tool that is not: drag its plug into the socket, or press its button;
// both start the same action (sign in, connect, locate). The checks and actions live in the server (app/machine.py,
// /api/setup). The same file draws the rack before power-on inside MenaProp-Setup.exe (window.MP_SETUP).
const $ = id => document.getElementById(id);
const SETUP = !!window.MP_SETUP;
const P = {
  box: '<path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/>',
  play: '<polygon points="6 3 20 12 6 21 6 3"/>',
  power: '<path d="M12 2v10"/><path d="M18.4 6.6a9 9 0 1 1-12.77.04"/>',
  circle: '<circle cx="12" cy="12" r="10"/>',
  dot: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="1"/>',
  dashed: '<circle cx="12" cy="12" r="10" stroke-dasharray="3.2 3.1"/>',
  check: '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
  sparkles: '<path d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z"/><path d="M20 3v4"/><path d="M22 5h-4"/>',
  key: '<path d="M2.586 17.414A2 2 0 0 0 2 18.828V21a1 1 0 0 0 1 1h3a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h1a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h.172a2 2 0 0 0 1.414-.586l.814-.814a6.5 6.5 0 1 0-4-4z"/><circle cx="16.5" cy="7.5" r=".5" fill="currentColor"/>',
  zap: '<path d="M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5.5 0 0 1 .86.46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5.5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z"/>',
  shapes: '<path d="M8.3 10a.7.7 0 0 1-.626-1.079L11.4 3a.7.7 0 0 1 1.198-.043L16.3 8.9a.7.7 0 0 1-.572 1.1Z"/><rect x="3" y="14" width="7" height="7" rx="1"/><circle cx="17.5" cy="17.5" r="3.5"/>',
  network: '<rect x="16" y="16" width="6" height="6" rx="1"/><rect x="2" y="16" width="6" height="6" rx="1"/><rect x="9" y="2" width="6" height="6" rx="1"/><path d="M5 16v-3a1 1 0 0 1 1-1h12a1 1 0 0 1 1 1v3"/><path d="M12 12V8"/>',
  brush: '<path d="m9.06 11.9 8.07-8.06a2.85 2.85 0 1 1 4.03 4.03l-8.06 8.08"/><path d="M7.07 14.94c-1.66 0-3 1.35-3 3.02 0 1.33-2.5 1.52-2 2.02 1.08 1.1 2.49 2.02 4 2.02 2.2 0 4-1.8 4-4.04a3.01 3.01 0 0 0-3-3.02z"/>',
  gamepad: '<path d="M6 11h4"/><path d="M8 9v4"/><path d="M15 12h.01"/><path d="M18 10h.01"/><path d="M17.32 5H6.68a4 4 0 0 0-3.978 3.59c-.006.052-.01.101-.017.152C2.604 9.416 2 14.456 2 16a3 3 0 0 0 3 3c1 0 1.5-.5 2-1l1.414-1.414A2 2 0 0 1 9.828 16h4.344a2 2 0 0 1 1.414.586L17 18c.5.5 1 1 2 1a3 3 0 0 0 3-3c0-1.545-.604-6.584-.685-7.258-.007-.05-.011-.1-.017-.151A4 4 0 0 0 17.32 5z"/>',
  branch: '<path d="M6 3v12"/><circle cx="18" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M18 9a9 9 0 0 1-9 9"/>',
  imgplus: '<path d="M16 5h6"/><path d="M19 2v6"/><path d="M21 11.5V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h7.5"/><path d="m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21"/><circle cx="9" cy="9" r="2"/>',
  imgup: '<path d="M10.3 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v10l-3.1-3.1a2 2 0 0 0-2.814.014L6 21"/><path d="m14 19.5 3-3 3 3"/><path d="M17 22v-5.5"/><circle cx="9" cy="9" r="2"/>',
};
const ic = k => `<svg class="i" viewBox="0 0 24 24">${P[k]}</svg>`;
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));

const MODS = [['INPUT', 'Concept', 'One image in'], ['PLAN', 'Plan', 'Reads the sketch, plans steps'], ['MODEL', 'Model', 'Four views, then 3D'],
              ['MESH', 'Mesh', 'Retopology and UVs'], ['TEXTURE', 'Texture', 'Materials and paint'], ['OUTPUT', 'Output', 'Renders and sends']];
// id, shelf name, socket name, colour, icon, checklist row, module, optional
const TOOLS = [['higgsfield', 'Higgsfield', 'Higgsfield', '#8C84B8', 'sparkles', 'higgsfield', 0, true],
               ['claude', 'Claude', 'Claude', '#D9785A', 'key', 'claude', 1, false],
               ['tripo', 'Tripo', 'Tripo', '#6E8FB5', 'zap', 'generator', 2, false],
               ['blender', 'Blender', 'Blender', '#D29A5C', 'shapes', 'blender', 3, false],
               ['designer', 'Substance Designer', 'Designer', '#B5726A', 'network', 'designer', 4, false],
               ['painter', 'Substance Painter', 'Painter', '#9A6A8E', 'brush', 'painter', 4, false],
               ['magick', 'ImageMagick', 'Magick', '#7C8A55', 'zap', 'magick', 4, false],
               ['unity', 'Unity', 'Unity', '#6F7A86', 'gamepad', 'unity', 5, true],
               ['prism', 'Prism', 'Prism', '#5E9488', 'branch', 'prism', 5, true]]
  .map(([id, name, short, color, icon, row, mod, opt], i) => ({id, name, short, color, icon, row, mod, opt, i}));
const modX = m => 70 + 226 * m;
TOOLS.forEach(t => {
  const mates = TOOLS.filter(o => o.mod === t.mod);
  t.sx = modX(t.mod) + (mates.length === 1 ? 67 : mates.length === 2 ? 32 + 70 * mates.indexOf(t) : 13 + 54 * mates.indexOf(t)) + 18;      // socket centre
  t.logo = 'logos/' + t.id + (['prism', 'higgsfield', 'tripo', 'magick'].includes(t.id) ? '.png' : '.svg');      // the tools' own marks (app/logos)
  t.ox = 60 + 148 * t.i + 72;                                                              // outlet jack centre
});
const NOT = {claude: 'Not signed in', tripo: 'Not connected'};
const cablePath = t => `M${t.ox} 620c0-100 ${t.sx - t.ox}-180 ${t.sx - t.ox}-302`;

let S = null, busy = false, err = '', drag = null, ask = null, sig = '', scale = 1;
const pending = {}, seen = new Set();
let fourViews = false;
try { fourViews = localStorage.getItem('mp_fourviews') === '1'; } catch (e) { /* no storage */ }

async function api(body) {
  const r = await fetch('/api/setup', {method: body ? 'POST' : 'GET', headers: {'X-Token': TOKEN, 'Content-Type': 'application/json'},
                                       body: body ? JSON.stringify(body) : undefined});
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || 'The app did not answer.');
  return d;
}
function fit() {
  scale = Math.min(innerWidth / 1440, innerHeight / 900);          // the rack is the window: it fills it
  $('bay').style.transform = `scale(${scale})`;
}
addEventListener('resize', fit);

// ---------------------------------------------------------------- reading the state
const rows = () => Object.fromEntries([...(S.required || []), ...(S.optional || [])].map(r => [r.id, r]));
function toolState(t, R) {
  if (SETUP) return {ok: false, name: t.name, status: 'Off', acts: [], detail: '', wait: false};
  const r = R[t.row] || {state: 'off', actions: [], detail: ''};
  const ok = r.state === 'ready';
  if (ok) delete pending[t.id];
  if (pending[t.id] && Date.now() - pending[t.id] > 180000) delete pending[t.id];
  let name = t.name;
  if (t.id === 'tripo' && ok && !/Tripo/.test(r.detail)) name = 'Hunyuan 3D';
  if (r.state === 'installing')                   // ImageMagick being downloaded and installed (its detail says how far)
    return {ok, name, status: 'Installing…', acts: [], detail: r.detail, wait: true};
  const status = ok ? 'Patched' : r.state === 'checking' ? 'Checking…' : pending[t.id] ? 'Patching…'
    : t.opt ? (r.actions.some(a => a.id === 'prism-pick') ? 'No project yet' : 'Later') : (NOT[t.id] || (/^Found/.test(r.detail) ? 'Start it once' : 'Not found'));
  const acts = r.actions.filter(a => !a.id.startsWith('later:') && a.id !== 'recheck');
  if (!ok && /^Found/.test(r.detail)) acts.push({id: 'recheck', label: 'Check again', primary: true});
  return {ok, name, status, acts, detail: r.detail, wait: !ok && !!pending[t.id]};
}
const phase = lit => SETUP ? 'off' : lit ? 'done' : 'setup';

// ---------------------------------------------------------------- drawing
function draw() {
  if (!S) return;
  const R = rows();
  const T = TOOLS.map(t => ({t, s: toolState(t, R)}));
  const empty = [...new Set(T.filter(x => !x.t.opt && !x.s.ok).map(x => MODS[x.t.mod][1]))];
  const checking = !!S.checking, ph = phase(!empty.length);

  // header
  let h = 'Patch your pipeline', sub = "Drag each tool from the shelf into the stage that needs it. Required sockets glow until they're filled.";
  let note = checking ? 'Checking this computer…' : `${empty.length} socket${empty.length > 1 ? 's' : ''} empty · ${empty.join(', ')}`, cls = '';
  let btn = 'Create your first object', icon = 'imgplus', on = false;
  if (ph === 'done') {
    h = 'Your rack is ready'; sub = 'Every required tool is patched. The hollow jacks are optional: plug them in now or any time later.';
    note = 'Next: plug in your own concept'; cls = 'ok'; on = !busy;
  }
  if (SETUP) ({h, sub, note, cls, btn, icon, on} = window.MP_SETUP.header());
  const all = (S.required || []).concat(S.optional || []);
  const im = all.find(r => r.state === 'installing' || r.busy) || all.find(r => r.error);   // an Install / Update: how far, or why it stopped
  if (!SETUP && im) { note = (im.state === 'installing' || im.busy || /^Prism/.test(im.detail) ? '' : im.name + ': ') + im.detail; cls = im.error ? 'bad' : ''; }
  if (err) { note = err; cls = 'bad'; }
  $('h').textContent = h; $('sub').textContent = sub; $('sub').title = sub;
  $('note').textContent = note; $('note').className = 'note ' + cls; $('note').title = note;
  $('runText').textContent = btn; $('runIcon').innerHTML = ic(icon); $('run').disabled = !on;
  $('skip').hidden = SETUP || ph === 'done';
  if (!SETUP) $('powerText').textContent = 'v' + S.version;

  // the field is rebuilt only when something changed, never under a drag or while typing
  const now = JSON.stringify([T.map(x => [x.s.ok, x.s.status, x.s.name, x.s.acts, x.s.wait]), ph, ask, fourViews, busy]);
  if (now === sig || drag || (ask && document.activeElement && document.activeElement.id === 'askIn')) return;
  sig = now;
  const first = !draw.done;                       // only the first build plays the entrance; later rebuilds just appear
  draw.done = true;
  const E = d => first ? ` e" style="--d:${d}ms;` : '" style="';
  let html = '', wires = '';
  MODS.forEach(([kick, name, desc], m) => {
    const x = modX(m), need = T.some(o => o.t.mod === m && !o.t.opt && !o.s.ok);
    const ms = SETUP ? ['', 'circle', 'Off'] : need ? ['need', 'dashed', 'Needs a tool']
      : ph === 'done' ? ['done', 'check', 'Ready'] : ['', 'circle', 'Ready'];
    const extra = m === 2 ? `<div class="byp"><span>Four views</span><button class="sw${fourViews ? ' on' : ''}" id="fv" title="Draw four views first when you make an object (better depth, one extra paid image job)"><i></i></button></div>` : '';
    html += `<div class="mod${E(60 + m * 70)}left:${x}px"><div class="k mono">0${m + 1} · ${kick}</div><div class="n">${name}</div><div class="d">${desc}</div>${extra}
      <div class="ms ${ms[0]}" data-m="${m}">${ic(ms[1])}<span>${ms[2]}</span></div></div>`;
    if (m > 0) html += `<i class="jack" style="left:${x - 7}px"></i>`;
    if (m < 5) {
      const lit = ph === 'done';
      html += `<i class="jack" style="left:${x + 163}px"></i>`;
      wires += `<path class="sig${lit ? ' lit' : ''}" d="M${x + 170} 90c18 34 38 34 56 0"/>` + (lit ? `<circle class="pulse lit" r="4.5"><animateMotion dur="1.8s" begin="${m * 0.3}s" repeatCount="indefinite" calcMode="spline" keyTimes="0;1" keySplines=".4 0 .6 1" path="M${x + 170} 90c18 34 38 34 56 0"/></circle>` : '');
    }
  });
  html += '<div class="shelf' + (first ? ' e" style="--d:380ms' : '') + '"><div class="sh"><b>TOOL SHELF</b>' + (SETUP ? '' : '<button class="link" data-act="recheck">Check again</button>') + '<span>solid jack = required   ·   hollow jack = optional, can wait</span></div></div>';
  for (const {t, s} of T) {
    const fresh = s.ok && !seen.has(t.id), od = 480 + t.i * 60;
    const hint = s.ok ? '' : t.opt ? '<small>optional</small>' : `<small class="c">${SETUP ? '' : s.wait ? 'patching' : 'required'}</small>`;
    html += `<i class="sock${s.ok ? ' in' : ''}${t.opt ? ' opt' : ' req'}${fresh && !first ? ' pop' : ''}${first ? ' e' : ''}" id="sock_${t.id}" style="left:${t.sx - 18}px;--c:${t.color};--d:${od + 200}ms"></i>
      <div class="slab${s.ok ? ' in' : ''}" style="left:${t.sx - 45}px">${t.short}${hint}</div>
      <div class="out${s.ok ? ' ok' : ''}${t.opt ? ' opt' : ''}${first ? ' e' : ''}" style="left:${t.ox - 72}px;--c:${t.color};--d:${od}ms" title="${esc(s.detail)}">
        <div class="tile"><img src="${t.logo}" alt="" draggable="false"></div><div class="nm">${esc(s.name)}</div><div class="st">${s.status}</div>
        <div class="acts">${s.acts.map(a => `<button class="act${a.primary && !t.opt ? ' pri' : ''}" data-act="${esc(a.id)}" data-tool="${t.id}"${busy ? ' disabled' : ''}>${esc(a.label)}</button>`).join('')}</div></div>
      <i class="plug${t.opt ? ' opt' : ''}${!s.ok && s.acts.length ? ' free' : ''}${first ? ' e' : ''}" data-plug="${t.id}" style="left:${t.ox - 8}px;--c:${t.color};--d:${od}ms"></i>`;
    if (s.ok || s.wait) {
      wires += `<path class="cable${s.wait ? ' wait' : seen.has(t.id) ? '' : ' new'}" stroke="${t.color}" style="animation-delay:${first && !s.wait ? od + 260 : 0}ms" d="${cablePath(t)}"/>`;
      if (s.ok) seen.add(t.id);
    } else seen.delete(t.id);
  }
  if (ask) html += `<div class="ask"><span>${esc(ask.label)}</span><input id="askIn" placeholder="${esc(ask.hint)}" autocomplete="off" spellcheck="false"${ask.secret ? ' type="password"' : ''}>
    <button class="act" id="askOk">Save</button><button class="act pri" id="askNo">Cancel</button></div>`;
  $('field').innerHTML = `<svg id="wires" viewBox="0 0 1440 816">${wires}<path id="dragCable" class="cable" style="display:none"/></svg>` + html;
  if (ask && $('askIn')) $('askIn').focus();
}
// ---------------------------------------------------------------- actions
async function act(body) {
  if (busy || SETUP) return false;
  busy = true; err = ''; draw();
  let ok = true;
  try { S = await api(body); } catch (e) { err = e.message; ok = false; }
  busy = false; draw();
  if (ok && S.link) linkBox(S.link);
  return ok;
}
// a sign-in page the app opened in the browser: its link to copy, when no browser came up
function linkBox(l) {
  let el = document.getElementById('linkBox');
  if (!el) { el = document.createElement('div'); el.id = 'linkBox'; el.className = 'obox'; document.body.appendChild(el); }
  el.innerHTML = `<b>${l.tool === 'higgsfield' ? 'Higgsfield' : 'Sign-in'}: the page opened in your browser</b>
    <small>Did it not open? Copy the link and open it in a browser on this computer (it comes back to this app).</small>
    <div class="orow"><input readonly value="${esc(l.url)}"><button class="act pri" data-copy>Copy</button><button class="act" data-oclose>×</button></div>`;
  el.onclick = async e => {
    if (e.target.closest('[data-oclose]')) { el.remove(); return; }
    if (e.target.closest('[data-copy]')) {
      const inp = el.querySelector('input');
      try { await navigator.clipboard.writeText(inp.value); } catch (x) { inp.select(); document.execCommand('copy'); }
      e.target.textContent = 'Copied';
    }
  };
}
// "Pick project…" for Prism: the projects Prism opened lately and the ones on the drives, or a folder of your own
async function prismPick() {
  let el = document.getElementById('prismBox');
  if (!el) { el = document.createElement('div'); el.id = 'prismBox'; el.className = 'obox'; document.body.appendChild(el); }
  el.innerHTML = '<b>Prism project</b><small>Looking at Prism\'s recent projects and your drives…</small>';
  let list = [];
  try { list = (await api({id: 'prism-projects'})).prism_choices || []; } catch (e) { el.innerHTML = `<b>Prism project</b><small>${esc(e.message)}</small>`; }
  el.innerHTML = `<b>Prism project</b><small>${list.length ? 'The team\'s project (usually on the shared drive):' : 'None was found. Pick its folder (the one with 00_Pipeline in it).'}</small>
    <div class="olist">${list.map((p, i) => `<button data-pp="${i}" title="${esc(p.path)}"><b>${esc(p.name)}</b><small>${esc(p.where)}</small></button>`).join('')}</div>
    <div class="orow"><input id="ppPath" placeholder="or a folder: G:\\My Drive\\Project" spellcheck="false"><button class="act" data-ppbrowse>Browse…</button><button class="act pri" data-ppuse>Use</button><button class="act" data-oclose>×</button></div><small class="oerr"></small>`;
  const use = async v => {
    if (!v) return;
    try { S = await api({id: 'prism-set', value: v}); el.remove(); sig = ''; draw(); }
    catch (e) { el.querySelector('.oerr').textContent = e.message; }
  };
  el.onclick = async e => {
    if (e.target.closest('[data-oclose]')) { el.remove(); return; }
    const b = e.target.closest('[data-pp]'); if (b) return use(list[+b.dataset.pp].path);
    if (e.target.closest('[data-ppbrowse]')) { const p = await picker('pick_folder'); if (p) el.querySelector('#ppPath').value = p; return; }
    if (e.target.closest('[data-ppuse]')) return use(el.querySelector('#ppPath').value.trim());
  };
}
async function picker(kind) {                     // Windows' own file / folder picker when the app window offers it
  try {
    const a = window.pywebview && window.pywebview.api;
    if (a && a[kind]) return await a[kind]();
  } catch (e) { /* typing the path still works */ }
  return undefined;
}
async function runAction(id, toolId) {
  const tool = TOOLS.find(t => t.id === toolId);
  if (id === 'prism-pick') return prismPick();
  if (id === 'hunyuan-key') { ask ={act: id, tool: toolId, label: 'Hunyuan key', hint: 'Tencent Cloud Token Hub key', secret: true}; return draw(); }
  if (id === 'unity-pick' || id.startsWith('locate:')) {
    const p = await picker(id === 'unity-pick' ? 'pick_folder' : 'pick_file');
    if (p === undefined) {
      ask = id === 'unity-pick' ? {act: id, tool: toolId, label: 'Unity project folder', hint: 'C:\\...\\MyUnityProject'}
        : {act: id, tool: toolId, label: `Where is ${tool ? tool.name : 'it'}?`, hint: 'C:\\Program Files\\...\\program.exe'};
      return draw();
    }
    if (p) await act({id, value: p});
    return;
  }
  const ok = await act({id});
  if (ok && tool && ['claude-login', 'tripo-connect', 'higgsfield'].includes(id)) { pending[tool.id] = Date.now(); sig = ''; draw(); }
}
document.addEventListener('click', async e => {
  const b = e.target.closest('button');
  if (!b || SETUP) return;
  if (b.id === 'fv') { fourViews = !fourViews; try { localStorage.setItem('mp_fourviews', fourViews ? '1' : '0'); } catch (x) { /* */ } return draw(); }
  if (b.id === 'askNo') { ask = null; return draw(); }
  if (b.id === 'askOk') { const a = ask, v = $('askIn').value; ask = null; return act({id: a.act, value: v}); }
  if (b.dataset.act) return runAction(b.dataset.act, b.dataset.tool);
});
document.addEventListener('keydown', e => { if (ask && e.key === 'Enter' && $('askOk')) $('askOk').click(); if (ask && e.key === 'Escape') { ask = null; draw(); } });
async function finish() {
  if (await act({id: 'done'})) location.href = '/?t=' + encodeURIComponent(TOKEN) + '#new';
}
$('run').onclick = () => {
  if (SETUP) return window.MP_SETUP.run();
  return finish();
};
$('skip').onclick = () => {
  location.href = '/?app=1&t=' + encodeURIComponent(TOKEN);        // the rack comes back on the next start
};

// ---------------------------------------------------------------- dragging a plug into its socket
function fieldXY(e) { const r = $('field').getBoundingClientRect(); return [(e.clientX - r.left) / scale, (e.clientY - r.top) / scale]; }
document.addEventListener('pointerdown', e => {
  const p = e.target.closest('.plug.free');
  if (!p || busy || SETUP) return;
  const t = TOOLS.find(o => o.id === p.dataset.plug), s = toolState(t, rows());
  const a = s.acts.find(x => x.primary) || s.acts[0];
  if (!a) return;
  e.preventDefault();
  drag = {t, a};
  $('sock_' + t.id).classList.add('hot');
  const c = $('dragCable'); c.setAttribute('stroke', t.color); c.style.display = '';
  $('field').insertAdjacentHTML('beforeend', `<i class="dragplug" id="dragPlug" style="--c:${t.color}"></i><div class="tip" id="dragTip">Drop into ${MODS[t.mod][1]} → ${esc(a.label.replace('…', ''))}</div>`);
  move(e);
});
function move(e) {
  if (!drag) return;
  const [x, y] = fieldXY(e), t = drag.t;
  $('dragCable').setAttribute('d', `M${t.ox} 620C${t.ox} ${Math.min(520, y + 120)} ${x} ${y + 110} ${x} ${y}`);
  $('dragPlug').style.cssText += `;left:${x - 11}px;top:${y - 11}px`;
  $('dragTip').style.cssText = `left:${x + 22}px;top:${y + 14}px`;
  drag.over = Math.hypot(x - t.sx, y - 300) < 46;
}
document.addEventListener('pointermove', move);
document.addEventListener('pointerup', e => {
  if (!drag) return;
  const d = drag; drag = null; sig = '';
  draw();
  if (d.over) runAction(d.a.id, d.t.id);
});

// ---------------------------------------------------------------- loop
async function tick() {
  if (busy || drag) return;
  if (SETUP) { S = window.MP_SETUP.state; return draw(); }
  try { S = await api(); } catch (e) { return; }
  draw();
}
fit(); tick(); if (!SETUP) setInterval(tick, 1500);
window.MP_REDRAW = () => { sig = ''; draw(); };
window.MP_ENTER = () => { draw.done = false; seen.clear(); sig = ''; draw(); };      // play the entrance again (after Setup's intro)
