const REMOTE = !!window.MP_REMOTE;      // a companion device (app/remote.py): follow and approve only
// MenaProp app logic (served as /app.js). TOKEN comes from the small inline script in index.html.
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const md = s => esc(s).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
// files only change when a run finishes: version the URLs by that, so images don't reload on every log line
const fileUrl = (j, rel) => `/files/${j.id}/${rel.split('/').map(encodeURIComponent).join('/')}?t=${TOKEN}&v=${j.finished || 0}`;
async function api(path, body) {
  const r = await fetch(path, {method: body ? 'POST' : 'GET', headers: {'X-Token': TOKEN, 'Content-Type': 'application/json'},
                               body: body ? JSON.stringify(body) : undefined});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || ('HTTP ' + r.status));
  return d;
}
let MASTER = {chat: [], busy: false, thinking: null};
let VIEWV = null, CMPV = null, ATT = null, HIST = {key: null, data: null, for: null};     // History tab: an old version in the 3D view, the list
let JOBS = [], sel = localStorage.getItem('mp.sel') || null, keys = {}, drafts = {}, stick = true, loaded = false;
const running = j => j.status === 'tripo' || j.status === 'pipeline';
const current = () => JOBS.find(j => j.id === sel);
// the conversation (tab) of each object the user looks at; drafts are kept per conversation
const CTH = (() => { try { return JSON.parse(localStorage.getItem('mp.cth')) || {}; } catch (e) { return {}; } })();
const activeTh = j => j && (j.threads || []).some(t => t.id === CTH[j.id]) ? CTH[j.id] : 'main';
const draftKey = id => { const j = JOBS.find(x => x.id === id); return j ? id + '|' + activeTh(j) : id; };
// what shows in a conversation (server.py msg_in_thread): its own messages, and in every one the cards and the app's own
const msgInThread = (m, th) => m.role === 'confirm' || (m.role === 'user' || m.role === 'assistant' ? (m.th || 'main') === th : !m.th || m.th === th);
function select(id) {
  if (sel && sel !== 'new') drafts[draftKey(sel)] = $('ta').value;
  sel = id; localStorage.setItem('mp.sel', id || '');
  keys = {}; stick = true; $('prismBox').innerHTML = '';
  const app = document.querySelector('.app'); app.classList.remove('swap'); void app.offsetWidth; app.classList.add('swap');      // the page eases in
  $('ta').value = drafts[draftKey(id)] || ''; autosize();
  if (ATT) attSet(null);     // a picture waiting to be sent belongs to the object it was added to
  $('attBtn').hidden = id === 'master';
  if (REMOTE) {
    $('view').classList.remove('open');
    if (id && id !== 'new') setRemoteTab('chat');
  }
  render();
  if (!REMOTE && id && id !== 'new') setTimeout(() => $('ta').focus(), 30);
}

// ---------------- left: objects
function backupText(j) {             // the working files' backup on the project drive (server backup_public)
  const b = j.backup; if (!b || b.state === 'none') return '';
  if (b.state === 'running') return ' · backing up to the drive…';
  if (b.state === 'error') return ' · backup to the drive failed';
  return b.state === 'ok' ? ` · backed up ${ago(b.t)}` : ` · backup from ${ago(b.t)}, a newer one soon`;
}
function statusText(j) {
  if (j.chat_thinking) return 'Claude ' + j.chat_thinking + '…';
  if (j.kind === 'character' && (j.character || {}).busy) return j.character.busy;
  if ((j.chat || []).some(m => m.role === 'confirm' && m.state === 'pending')) return 'Waiting for your approval';
  return {waiting: 'Waiting for approval', queued: 'Queued', tripo: j.step || 'Tripo', pipeline: j.step || 'Running', done: 'Ready · ' + ago(j.finished),
          failed: 'Error', canceled: 'Cancelled'}[j.status] || j.status;
}
function dotClass(j) {
  if ((j.chat || []).some(m => m.role === 'confirm' && m.state === 'pending')) return 'ask';
  return running(j) || j.chat_thinking ? 'run' : j.status;
}
function ago(ms) {
  if (!ms) return '';
  const s = Math.round((Date.now() - ms) / 1000);
  if (s < 60) return 'just now'; if (s < 3600) return Math.round(s / 60) + ' min ago';
  if (s < 86400) return Math.round(s / 3600) + ' h ago'; return new Date(ms).toLocaleDateString('en-GB');
}
// ---------------- left: the Prism project as the library (asset folders > assets), with this app's objects on their assets
let PLIB = {project: null, tree: null, loading: false, error: null, rev: -1}, PPROJ = null, UNITY = {project: '', ok: false, imports: {}};
let API_KEY_SET = false;           // an Anthropic API key is saved in Settings (the key itself never reaches the page)
let LOCAL_LLM = false;             // the local model is downloaded and on (Settings): small jobs use it
let CTX_WARN = 120000;             // a conversation over this many tokens shows its size in colour (server chat.CTX_WARN)
const store = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) || d; } catch (e) { return d; } };
const closedFolders = new Set(store('mp.closed', [])), pins = new Set(store('mp.pins', []));
let recent = store('mp.recent', []), lFilter = 'all', lGrid = localStorage.getItem('mp.grid') === '1';
const msel = new Set();                      // objects picked with Ctrl+click
let ARCH = new Set();                        // archived asset paths (Prism's omit list)
const jobAsset = j => (j.prism_defaults && j.prism_defaults.asset_path) || 'Props/' + j.name;
const prismAsset = path => ((PLIB.tree || {}).assets || []).find(a => a.path === path);
async function loadLibrary(force, project) {
  try { PLIB = await api('/api/prism/library', {force: !!force, project: project || null}); keys.list = null; render(); }
  catch (e) { PLIB = Object.assign({}, PLIB, {error: e.message}); }
}
async function loadPrismList() {
  try { PPROJ = await api('/api/prism-projects', {}); } catch (e) { PPROJ = {available: false, projects: []}; }
  const s = $('pLib'), want = PLIB.project || PPROJ.selected;
  $('plib').hidden = !PPROJ.available && !PPROJ.prism_found;
  s.innerHTML = (want ? '' : '<option value="">Pick a Prism project</option>')
    + PPROJ.projects.map(p => `<option value="${esc(p.config)}" ${p.config === want ? 'selected' : ''} ${p.reachable ? '' : 'disabled'} title="${esc(p.config)}">${esc(p.name)} · ${esc(p.where || '')}${p.reachable ? '' : ' (offline)'}</option>`).join('');
  keys.list = null; renderList();
  if (PPROJ.scanning && (loadPrismList.tries = (loadPrismList.tries || 0) + 1) < 6) setTimeout(loadPrismList, 3000);   // the drives: in the background
}
$('pLib').onchange = () => { if ($('pLib').value) loadLibrary(true, $('pLib').value); };
$('pLibRefresh').onclick = () => loadLibrary(true);

// ---- one entry per asset path: what Prism has (a) and this app's objects on it (jobs)
function prismDate(s) {                      // "05.12.26 18:40:54" -> ms
  const m = /^(\d\d)\.(\d\d)\.(\d\d),?\s+(\d\d):(\d\d)/.exec(s || '');
  return m ? new Date(2000 + +m[3], +m[2] - 1, +m[1], +m[4], +m[5]).getTime() : 0;
}
function entries() {
  const map = new Map();
  for (const a of (PLIB.tree || {}).assets || []) map.set(a.path, {path: a.path, name: a.name, a, jobs: []});
  for (const j of JOBS) {
    const k = jobAsset(j);
    if (!map.has(k)) map.set(k, {path: k, name: k.split('/').pop(), a: null, jobs: []});
    map.get(k).jobs.push(j);
  }
  return [...map.values()].map(e => {
    const j = e.jobs[0], prods = e.a ? e.a.products : [];
    const prod = j ? prods.find(x => x.name === (j.prism_defaults || {}).product) : prods.filter(x => x.latest).sort((x, y) => prismDate(y.date) - prismDate(x.date))[0];
    const hist = j && j.prism && j.prism.history || [], lastPub = hist.length ? hist[hist.length - 1].t : 0;
    const uni = prod ? UNITY.imports[e.path + '|' + prod.name] : null;
    return Object.assign(e, {
      prod, latest: prod && prod.latest || '', review: prod && prod.latest ? prod.review || 'open' : '', sel: j ? j.id : 'asset:' + e.path,
      final: e.jobs.some(x => x.final),
      approval: e.jobs.some(x => (x.chat || []).some(m => m.role === 'confirm' && m.state === 'pending')),
      error: e.jobs.some(x => x.status === 'failed'),
      unpublished: !!j && !(prod && prod.latest),                      // only in this app, not in Prism yet
      drift: !!j && !!lastPub && (j.finished || 0) > lastPub + 3000,   // changed here after it was sent to Prism
      recent: (j && Date.now() - (j.updated || 0) < 864e5) || (prod && Date.now() - prismDate(prod.date) < 864e5),
      unity: uni ? uni.version : '', unityOld: !!(uni && prod && prod.latest && uni.version !== prod.latest && uni.version !== 'master'),
      img: j ? ((j.files || {}).input ? fileUrl(j, j.files.input) : (j.files || {}).preview ? fileUrl(j, j.files.preview) : null)
             : (e.a && e.a.preview ? `/prism/preview?p=${encodeURIComponent(e.path)}&t=${TOKEN}&v=${PLIB.rev}` : null),
      archived: ARCH.has(e.path),
      sub: (ARCH.has(e.path) ? 'Archived · ' : '') + (j ? statusText(j) : prods.length ? prods.length + (prods.length > 1 ? ' products' : ' product') : 'No exports yet'),
      dot: j ? dotClass(j) : ''});
  });
}
const FILTERS = [['all', 'All', () => true], ['approval', 'Approval', e => e.approval], ['unpublished', 'Unpublished', e => e.unpublished],
                 ['open', 'To review', e => e.review === 'open'], ['changes', 'Changes wanted', e => e.review === 'changes'],
                 ['approved', 'Approved', e => e.review === 'approved'], ['drift', 'Changed', e => e.drift], ['final', 'Finals', e => e.final], ['error', 'Error', e => e.error], ['recent', 'Today', e => e.recent], ['archived', 'Archived', e => e.archived]];
// the cloud symbol (server public()['cloud']): in the cloud (the project drive: the team sees it and its working files are
// backed up there), or only on this computer: a click puts it in the cloud
const CLOUD_ON = '<svg class="i" viewBox="0 0 24 24"><path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z" fill="currentColor"/></svg>';
const CLOUD_UP = '<svg class="i" viewBox="0 0 24 24"><path d="M12 13v8"/><path d="m8 17 4-4 4 4"/><path d="M4 14.9A7 7 0 1 1 15.7 8h1.8a4.5 4.5 0 0 1 2.5 8.2"/></svg>';
function cloudIcon(j, big) {
  if (!j || !j.cloud) return '';
  const st = j.cloud, b = j.backup || {};
  const tip = st === 'off' ? 'Only on this computer. Click to put it in the cloud: the team sees it, its working files are backed up on the project drive'
    : st === 'away' ? 'In the cloud; its working files are on ' + (j.home || 'another computer')
    : st === 'paused' ? 'In the cloud, but the project drive is off on this computer'
    : 'In the cloud' + (b.state === 'running' ? ' · backing up…' : b.state === 'ok' ? ' · backed up ' + ago(b.t) : b.state === 'behind' ? ' · a newer backup soon' : b.state === 'error' ? ' · the last backup failed' : '');
  return `<span class="cloud ${st}${b.state === 'running' ? ' sync' : ''}${big ? ' big' : ''}"${st === 'off' ? ` data-cloud="${esc(j.id)}"` : ''} title="${esc(tip)}">${st === 'off' ? CLOUD_UP : CLOUD_ON}</span>`;
}
async function cloudShare(id) {
  const j = JOBS.find(x => x.id === id); if (!j) return;
  if (!await uiConfirm(`Put "${j.name}" in the cloud?

It goes to the Prism project's shared drive: the team's MenaProp shows it (chat, renders, results), and its working files (HD model, Painter project, bakes, about 300-400 MB) are backed up there after every change, so another computer can work on it even when this one is off.`, 'Put it in the cloud')) return;
  try { await api(`/api/jobs/${id}/cloud`, {}); stick = true; refresh(); toast(`<span><b>${esc(j.name)}</b> is going to the cloud</span>`); } catch (err) { alert(err.message); }
}
function badge(e) {
  const v = e.latest ? e.latest + (e.drift ? ' ↑' : '') : (e.jobs.length && PLIB.tree ? 'new' : '');
  const rv = REVIEW[e.review] ? ' ' + e.review : '';
  return v ? `<span class="ver ${e.drift ? 'drift' : ''} ${e.latest ? '' : 'new'}${rv}" title="${e.drift ? 'Changed here after it was sent to Prism' : e.latest ? 'Latest version in Prism' + (rv ? ' · ' + REVIEW[e.review] : '') : 'Not in Prism yet'}">${e.review === 'approved' ? '✓ ' : e.review === 'changes' ? '↺ ' : ''}${esc(v)}</span>` : '';
}
function rowHtml(e, showPath, inRecent) {
  const on = (e.sel === sel ? 'on' : '') + (e.archived ? ' arch' : ''), ms = e.jobs.some(j => msel.has(j.id)) ? 'msel' : '', pin = `<span class="pin ${pins.has(e.path) ? 'on' : ''}" data-pin="${esc(e.path)}" title="Pin">★</span>`
    + (inRecent ? `<span class="unrec" data-unrec="${esc(e.path)}" title="Remove from Recent">×</span>` : '');
  if (lGrid) return `<div class="tile ${on} ${ms}" draggable="true" data-sel="${esc(e.sel)}" data-path="${esc(e.path)}" title="${esc(e.path)}">${e.img ? `<img src="${e.img}" alt="" loading="lazy">` : '<span class="ph"></span>'}${pin}${cloudIcon(e.jobs[0])}${badge(e)}
    <div class="cap"><span>${esc(e.name)}</span>${e.dot ? `<i class="dot ${e.dot}"></i>` : ''}</div></div>`;
  return `<div class="item ${on} ${ms}" draggable="true" data-sel="${esc(e.sel)}" data-path="${esc(e.path)}" title="${esc(e.path)}">${e.img ? `<img src="${e.img}" alt="" loading="lazy">` : '<span class="ph"></span>'}${pin}
    <span class="t"><div class="n">${esc(e.name)}</div><div class="s">${esc(showPath ? e.path.split('/').slice(0, -1).join(' / ') || e.sub : e.sub)}</div></span>
    ${e.unity && e.unityOld ? `<span class="uni ${e.unityOld ? 'old' : ''}" title="Unity has ${esc(e.unity)}${e.unityOld ? ', Prism has ' + esc(e.latest) : ''}">U ${esc(e.unity)}</span>` : ''}${e.jobs[0] && (e.jobs[0].away || e.jobs[0].busy_on) ? `<span class="far${e.jobs[0].busy_on ? ' busy' : ''}" title="${e.jobs[0].busy_on ? 'In use on ' + esc(e.jobs[0].busy_on.who) : 'Working files on ' + esc(e.jobs[0].home)}"><svg class="i" viewBox="0 0 24 24"><rect width="20" height="14" x="2" y="3" rx="2"/><path d="M8 21h8"/><path d="M12 17v4"/></svg></span>` : ''}${e.final ? '<span class="fin" title="Final: approved">★</span>' : ''}${cloudIcon(e.jobs[0])}${badge(e)}${e.dot ? `<i class="dot ${e.dot}"></i>` : ''}</div>`;
}
const wrap = rows => lGrid ? `<div class="tiles">${rows}</div>` : rows;
function renderList() {
  $('newBtn').classList.toggle('on', sel === 'new'); $('masterBtn').classList.toggle('on', sel === 'master');
  $('masterSub').textContent = MASTER.thinking ? 'Claude ' + MASTER.thinking + '…' : 'Main chat';
  $('masterDot').hidden = !MASTER.busy; $('masterDot').className = 'dot run';
  $('pLibRefresh').classList.toggle('spin', !!PLIB.loading); $('lGrid').classList.toggle('on', lGrid);
  const every = entries(), all = every.filter(e => !e.archived), q = $('lQ').value.trim().toLowerCase();   // archived: only under Archived and in a search
  const fk = FILTERS.map(([k, label, fn]) => { const n = k === 'all' ? 0 : (k === 'archived' ? every : all).filter(fn).length; return k === 'all' || n || lFilter === k ? `<button data-f="${k}" class="${lFilter === k ? 'on' : ''}">${label}${n ? `<b>${n}</b>` : ''}</button>` : ''; }).join('');
  if (keys.filt !== fk) { $('lFilt').innerHTML = fk; keys.filt = fk; }
  const pass = FILTERS.find(f => f[0] === lFilter)[2];
  let h = PLIB.loading && !PLIB.tree ? '<div class="empty" style="padding:14px 8px">Reading the Prism project…</div>' : PLIB.error && !PLIB.tree ? `<div class="empty" style="padding:14px 8px">${esc(PLIB.error)}</div>` : '';
  // nothing from Prism yet: say why (a new computer has no project picked, or no Prism)
  if (!PLIB.tree && !PLIB.loading && PPROJ) {
    const setup = `<a class="link" href="/?setup=1&t=${encodeURIComponent(TOKEN)}">setup screen</a>`;
    if (PPROJ.prism_found === false) h += `<div class="empty libwhy">Prism Pipeline was not found on this computer. The library is the team's Prism project: install Prism (${setup}), then pick the project here.</div>`;
    else if (!PLIB.project) h += `<div class="empty libwhy">No Prism project is picked on this computer. Pick the team's project in the list above (it also has the projects found on your drives), or on the ${setup}.</div>`;
  }
  if (q || lFilter !== 'all') {              // a flat result list
    const pool = lFilter === 'archived' || (q && lFilter === 'all') ? every : all;
    const hits = pool.filter(e => pass(e) && (!q || e.path.toLowerCase().includes(q) || e.jobs.some(j => j.name.toLowerCase().includes(q)))).sort((x, y) => x.name.localeCompare(y.name));
    h += hits.length ? wrap(hits.map(e => rowHtml(e, true)).join('')) : '<div class="empty" style="padding:20px 8px">Nothing matches</div>';
  } else {
    const by = new Map(all.map(e => [e.path, e]));
    const pinned = [...pins].map(k => by.get(k)).filter(Boolean), rec = recent.map(k => by.get(k)).filter(e => e && !pins.has(e.path)).slice(0, 4);
    if (pinned.length) h += '<div class="lhead">Pinned</div>' + wrap(pinned.map(e => rowHtml(e, true)).join(''));
    if (rec.length) h += '<div class="lhead lrow">Recent<button class="link" data-unrec="*" title="Empty the Recent list">Clear</button></div>' + wrap(rec.map(e => rowHtml(e, true, true)).join(''));
    const node = () => ({folders: {}, items: []}), rootN = node(), at = parts => parts.reduce((n, x) => n.folders[x] || (n.folders[x] = node()), rootN);
    for (const e of all) at(e.path.split('/').slice(0, -1)).items.push(e);
    const pf = new Set((PLIB.tree || {}).folders || []);       // Prism's folders, empty ones too: places to drop an asset
    for (const f of pf) at(f.split('/'));
    const count = n => n.items.length + Object.values(n.folders).reduce((s, c) => s + count(c), 0);
    const draw = (n, prefix) => Object.keys(n.folders).filter(k => count(n.folders[k]) || pf.has(prefix ? prefix + '/' + k : k)).sort((x, y) => x.localeCompare(y)).map(name => {
        const path = prefix ? prefix + '/' + name : name, c = n.folders[name], closed = closedFolders.has(path);
        return `<button class="fold" data-fold="${esc(path)}"><i>${closed ? '▸' : '▾'}</i>${esc(name)}<small>${count(c)}</small></button>` + (closed ? '' : `<div class="kids">${draw(c, path)}</div>`);
      }).join('') + wrap(n.items.sort((x, y) => x.name.localeCompare(y.name)).map(e => rowHtml(e)).join(''));
    h += '<div class="lhead lrow" data-droproot="1" title="Drop an object here to move it to the top level">' + esc((PLIB.tree || {}).project || 'Objects')
      + (PLIB.tree ? '<button class="link" data-newfolder="1" title="A new folder in the Prism project; drag objects onto it">+ Folder</button>' : '') + '</div>';
    h += draw(rootN, '') || (h ? '' : '<div class="empty" style="padding:20px 8px">No objects yet</div>');
  }
  if (keys.list !== h) { $('list').innerHTML = h; keys.list = h; }
  // several objects picked: one bar to act on all of them
  const picked = JOBS.filter(j => msel.has(j.id));
  const allArch = picked.length && picked.every(j => ARCH.has(jobAsset(j)));
  const mb = picked.length ? `<b>${picked.length} selected</b>${picked.length === 2 ? '<button class="btn" data-m="compare">Compare</button>' : ''}<button class="btn" data-m="ask">Ask all…</button><button class="btn" data-m="look" title="Give them all the same saved look (material library)">Look…</button><button class="btn" data-m="prism">Send to Prism</button>`
    + `<button class="btn" data-m="${allArch ? 'unarchive' : 'archive'}" title="${allArch ? 'Back in the list and in Prism' : 'Hidden here and in Prism (Prism\'s Omit); nothing is deleted'}">${allArch ? 'Restore' : 'Archive'}</button><button class="btn danger" data-m="delete" title="Delete everywhere: Prism, Unity and the app (each one asks for its name)">Delete…</button><button class="btn" data-m="clear">Clear</button>` : '';
  if (keys.mbar !== mb) { $('mbar').innerHTML = mb; $('mbar').hidden = !mb; keys.mbar = mb; }
}
const relist = () => { keys.list = null; renderList(); };
$('lQ').addEventListener('input', relist);
$('lGrid').onclick = () => { lGrid = !lGrid; localStorage.setItem('mp.grid', lGrid ? '1' : '0'); relist(); };
$('lFilt').addEventListener('click', e => { const b = e.target.closest('[data-f]'); if (b) { lFilter = b.dataset.f; keys.filt = null; relist(); } });
$('list').addEventListener('click', async e => {
  if (e.target.closest('[data-newfolder]')) {
    const v = await uiPrompt('New folder\n\nA folder in the Prism project (letters, digits and _; use / for a folder inside another, e.g. Props/Nav). Then drag objects onto it.', 'Props/', 'Props/Nav', 'Create');
    if (v === null) return;
    try { await api('/api/prism/folder', {path: v}); toast(`<span>Folder <b>${esc(v.replace(/^\/+|\/+$/g, ''))}</b> made</span>`); await loadLibrary(false); relist(); } catch (err) { alert(err.message); }
    return;
  }
  const ur = e.target.closest('[data-unrec]');
  if (ur) { const k = ur.dataset.unrec; recent = k === '*' ? [] : recent.filter(x => x !== k); localStorage.setItem('mp.recent', JSON.stringify(recent)); relist(); return; }
  const cl = e.target.closest('[data-cloud]');
  if (cl) { e.stopPropagation(); cloudShare(cl.dataset.cloud); return; }
  const pin = e.target.closest('[data-pin]');
  if (pin) { const k = pin.dataset.pin; pins.has(k) ? pins.delete(k) : pins.add(k); localStorage.setItem('mp.pins', JSON.stringify([...pins])); relist(); return; }
  const f = e.target.closest('[data-fold]');
  if (f) { const k = f.dataset.fold; closedFolders.has(k) ? closedFolders.delete(k) : closedFolders.add(k); localStorage.setItem('mp.closed', JSON.stringify([...closedFolders])); relist(); return; }
  const b = e.target.closest('[data-sel]'); if (!b) return;
  if ((e.ctrlKey || e.metaKey || e.shiftKey) && !b.dataset.sel.startsWith('asset:')) {       // pick several objects
    const id = b.dataset.sel; msel.has(id) ? msel.delete(id) : msel.add(id);
    const cur = current(); if (cur && msel.size === 1 && cur.id !== id) msel.add(cur.id);
    relist(); return;
  }
  msel.clear();
  recent = [b.dataset.path].concat(recent.filter(k => k !== b.dataset.path)).slice(0, 8); localStorage.setItem('mp.recent', JSON.stringify(recent));
  select(b.dataset.sel);
});
// ---------------- moving an asset to another folder by dragging it in the library (app/moves.py does Prism + Unity + app)
let dragPath = null;
function toast(html, ms) {
  let t = document.getElementById('toast');
  if (!t) { t = document.createElement('div'); t.id = 'toast'; document.body.appendChild(t); }
  t.innerHTML = html; t.className = 'on'; clearTimeout(t._h);
  t._h = setTimeout(() => { t.className = ''; }, ms || 9000);
  return t;
}
async function moveAsset(path, folder, undoOf) {
  const name = path.split('/').pop();
  toast(`<span>Moving <b>${esc(name)}</b>…</span>`, 60000);
  try {
    const r = await api('/api/move', {asset_path: path, folder});
    const ren = k => k === path ? r.new : k.startsWith(path + '/') ? r.new + k.slice(path.length) : k;
    [...pins].forEach(k => { if (ren(k) !== k) { pins.delete(k); pins.add(ren(k)); } }); localStorage.setItem('mp.pins', JSON.stringify([...pins]));
    recent = recent.map(ren); localStorage.setItem('mp.recent', JSON.stringify(recent));
    if (sel === 'asset:' + path) sel = 'asset:' + r.new;
    const where = r.new.includes('/') ? r.new.split('/').slice(0, -1).join(' / ') : 'the top level';
    const what = [r.prism ? 'Prism' : '', r.unity || r.records ? 'Unity' : '', (r.objects || []).length ? 'the app' : ''].filter(Boolean).join(', ');
    const t = toast(`<span>${undoOf ? 'Moved back' : 'Moved'} <b>${esc(name)}</b> to <b>${esc(where)}</b>${what ? ' · ' + esc(what) : ''}</span>${undoOf ? '' : '<button class="link" data-undo>Undo</button>'}`);
    const b = t.querySelector('[data-undo]');
    if (b) b.onclick = () => moveAsset(r.new, path.includes('/') ? path.split('/').slice(0, -1).join('/') : '', true);
    keys.list = null; await refresh(); loadLibrary(false);
  } catch (err) { toast(`<span class="bad">${esc(err.message)}</span>`, 12000); }
}
// ---------------- archive (hidden here and omitted in Prism) and delete everywhere (Prism + Unity + the app)
function archSet(list) {
  const a = new Set(list || []);
  if ([...a].sort().join('|') === [...ARCH].sort().join('|')) return;
  ARCH = a; keys.list = null; keys.filt = null; keys.head = null;
}
async function archivePaths(paths, on, undoOf) {
  const name = paths.length === 1 ? paths[0].split('/').pop() : paths.length + ' props';
  try {
    const r = await api('/api/archive', {asset_paths: paths, on});
    archSet(r.archived);
    const t = toast(`<span>${on ? 'Archived' : 'Back from the archive'}: <b>${esc(name)}</b>${r.prism ? (on ? ' · hidden in Prism too' : ' · back in Prism') : ''}</span>${undoOf ? '' : '<button class="link" data-undo>Undo</button>'}`);
    const b = t.querySelector('[data-undo]'); if (b) b.onclick = () => archivePaths(paths, !on, true);
    msel.clear(); keys = {}; render();
  } catch (err) { toast(`<span class="bad">${esc(err.message)}</span>`, 12000); }
}
async function deleteAsset(path) {
  let p;
  try { p = await api('/api/asset/delete', {asset_path: path, dry: true}); } catch (err) { alert(err.message); return false; }
  const lines = [p.prism ? '• Prism: the asset with all its products and versions' : '', p.unity ? '• Unity: Assets/Prism/' + p.asset_path + (p.records ? ` and its import record${p.records > 1 ? 's' : ''}` : '') : p.records ? '• Unity: its import records' : '',
    p.objects.length ? `• MenaProp: the object${p.objects.length > 1 ? 's' : ''} ${p.objects.join(', ')} and ${p.local > 1 ? 'their' : 'its'} chat${p.local ? '; the working folder goes to the Recycle Bin' : ''}` : '',
    p.shared ? '• The other computers: it leaves their list too' : ''].filter(Boolean);
  const v = await uiPrompt(`Delete "${p.name}" everywhere?\n\n${lines.join('\n')}\n\nPrism and Unity files are not erased: they are moved into the project's trash folder (00_Pipeline/MenaProp/_deleted), from where they can be put back.${p.unity ? ' Unity scenes that use this prop will show it as missing.' : ''}\n\nType the name ${p.name} to delete it.`, '', p.name, 'Delete');
  if (v === null) return false;
  if (v.trim() !== p.name) { alert('The name did not match; nothing was deleted.'); return false; }
  toast(`<span>Deleting <b>${esc(p.name)}</b>…</span>`, 60000);
  try {
    const r = await api('/api/asset/delete', {asset_path: path});
    pins.delete(path); localStorage.setItem('mp.pins', JSON.stringify([...pins]));
    recent = recent.filter(k => k !== path); localStorage.setItem('mp.recent', JSON.stringify(recent));
    if (sel === 'asset:' + path || JOBS.some(j => j.id === sel && jobAsset(j) === path)) select(null);
    toast(`<span>Deleted <b>${esc(p.name)}</b> · ${esc(r.done.join(', '))}</span>`, 9000);
    if ((r.warnings || []).length) alert(r.warnings.join('\n\n'));
    keys = {}; await refresh(); loadLibrary(false);
    return true;
  } catch (err) { toast(`<span class="bad">${esc(err.message)}</span>`, 15000); return false; }
}
document.addEventListener('click', e => {             // the asset page's buttons (Prism assets without an object here)
  const a = e.target.closest('[data-arch]'); if (a) { archivePaths([a.dataset.arch], a.dataset.on === '1'); return; }
  const d = e.target.closest('[data-delasset]'); if (d) deleteAsset(d.dataset.delasset);
});
$('list').addEventListener('dragstart', e => {
  const row = e.target.closest('[data-path]');
  if (!row) return;
  dragPath = row.dataset.path;
  e.dataTransfer.effectAllowed = 'move';
  e.dataTransfer.setData('text/plain', dragPath);
  row.classList.add('dragging');
});
$('list').addEventListener('dragend', e => {
  dragPath = null;
  document.querySelectorAll('#list .dragging, #list .dropon').forEach(x => x.classList.remove('dragging', 'dropon'));
});
const moveTarget = e => e.target.closest('#list [data-fold], #list [data-droproot]');
$('list').addEventListener('dragover', e => {
  const t = dragPath && moveTarget(e);
  document.querySelectorAll('#list .dropon').forEach(x => { if (x !== t) x.classList.remove('dropon'); });
  if (!t) return;
  const folder = t.dataset.fold || '', cur = dragPath.includes('/') ? dragPath.split('/').slice(0, -1).join('/') : '';
  if (folder === cur || (folder + '/').startsWith(dragPath + '/')) return;
  e.preventDefault(); e.dataTransfer.dropEffect = 'move'; t.classList.add('dropon');
});
$('list').addEventListener('drop', e => {
  const t = dragPath && moveTarget(e);
  if (!t) return;
  e.preventDefault();
  const path = dragPath; dragPath = null;
  document.querySelectorAll('#list .dragging, #list .dropon').forEach(x => x.classList.remove('dragging', 'dropon'));
  moveAsset(path, t.dataset.fold || '');
});
$('mbar').addEventListener('click', async e => {
  const b = e.target.closest('[data-m]'); if (!b) return;
  const picked = JOBS.filter(j => msel.has(j.id));
  if (b.dataset.m === 'clear') { msel.clear(); relist(); return; }
  if (b.dataset.m === 'compare' && picked.length === 2) { select('cmp:' + picked.map(j => j.id).join(',')); return; }
  if (b.dataset.m === 'look') {                      // one saved look onto every picked object (a kit that should match)
    await loadLooks();
    if (!LOOKS.length) { alert('No looks saved yet. Save one in an object\'s Material tab (Designer sliders): "+ Save this look".'); return; }
    const old = document.getElementById('lookmenu'); if (old) old.remove();
    const r = b.getBoundingClientRect(), m = document.createElement('div');
    m.id = 'lookmenu'; m.className = 'lookmenu'; m.style.left = r.left + 'px'; m.style.bottom = (innerHeight - r.top + 6) + 'px';
    m.innerHTML = `<b>Give ${picked.length} object${picked.length > 1 ? 's' : ''} the look</b>` + LOOKS.map(l => `<button data-lk="${esc(l.id)}">${l.thumb ? `<img src="${l.thumb}" alt="">` : ''}${esc(l.name)}</button>`).join('');
    document.body.appendChild(m);
    const close = ev => { if (!m.contains(ev.target)) { m.remove(); document.removeEventListener('mousedown', close); } };
    setTimeout(() => document.addEventListener('mousedown', close), 0);
    m.addEventListener('click', async ev => {
      const x = ev.target.closest('[data-lk]'); if (!x) return;
      const l = LOOKS.find(y => y.id === x.dataset.lk); m.remove();
      if (!await uiConfirm(`Give ${picked.map(j => j.name).join(', ')} the look "${l.name}"?\n\nEach one gets a material run with these values: seconds each, no credits. Every object keeps its own detection of the non-metal parts, and its earlier material stays in its History.`, 'Apply')) return;
      try {
        const res = await api('/api/looks', {action: 'apply', id: l.id, jobs: picked.map(j => j.id)});
        toast(`<span>Look <b>${esc(l.name)}</b>: ${esc(res.applied.join(', '))}${res.skipped.length ? ` · not yet: ${esc(res.skipped.join(', '))}` : ''}</span>`); refresh();
      } catch (err) { alert(err.message); }
    });
    return;
  }
  if (b.dataset.m === 'ask') {               // the master chat passes it on to each object's agent
    select('master'); $('ta').value = `For ${picked.map(j => j.name).join(', ')}: `; autosize(); $('ta').focus(); return;
  }
  if (b.dataset.m === 'archive' || b.dataset.m === 'unarchive') { archivePaths([...new Set(picked.map(jobAsset))], b.dataset.m === 'archive'); return; }
  if (b.dataset.m === 'delete') {                    // one at a time: each one is confirmed with its name
    for (const path of [...new Set(picked.map(jobAsset))]) { if (!await deleteAsset(path)) break; }
    msel.clear(); relist(); return;
  }
  if (b.dataset.m === 'prism') {
    const ready = picked.filter(j => (j.files || {}).maps && j.prism_defaults && j.prism_defaults.project);
    if (!ready.length) { alert('None of the selected objects can be sent yet (finished result and a Prism project are needed).'); return; }
    if (!await uiConfirm(`Send ${ready.length} object${ready.length > 1 ? 's' : ''} to Prism as new versions?\n\n` + ready.map(j => `${j.name}  →  ${j.prism_defaults.asset_path} / ${j.prism_defaults.product}`).join('\n'))) return;
    for (const j of ready) { try { await api(`/api/jobs/${j.id}/prism`, Object.assign({comment: 'MenaProp'}, j.prism_defaults)); } catch (err) { alert(j.name + ': ' + err.message); } }
    msel.clear(); refresh();
  }
});
// drop a concept image on a folder (or on the list): a new object starts in that folder
function dropTarget(e) { const f = e.target.closest('.fold'); return f || (e.target.closest('#list') ? $('list') : null); }
['dragenter', 'dragover'].forEach(ev => $('list').addEventListener(ev, e => {
  if (![...(e.dataTransfer.types || [])].includes('Files')) return;
  e.preventDefault(); document.querySelectorAll('#list .over, #list.over').forEach(x => x.classList.remove('over'));
  const tg = dropTarget(e); if (tg) tg.classList.add('over');
}));
['dragleave', 'drop'].forEach(ev => $('list').addEventListener(ev, e => { if (ev === 'drop' || !$('list').contains(e.relatedTarget)) document.querySelectorAll('#list .over, #list.over').forEach(x => x.classList.remove('over')); }));
$('list').addEventListener('drop', e => {
  const file = e.dataTransfer.files && e.dataTransfer.files[0]; if (!file) return;
  e.preventDefault();
  const f = e.target.closest('.fold'), folder = f ? f.dataset.fold : 'Props';
  if (e.dataTransfer.files.length > 1) { select('new'); if (mode !== 'tripo') setMode('tripo'); takeFiles(e.dataTransfer.files, folder); return; }
  const name = file.name.replace(/\.[^.]+$/, '').replace(/[^A-Za-z0-9_]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 60);
  select('new'); if (mode !== 'tripo') setMode('tripo');
  $('fName').value = name; $('fAsset').value = folder + '/' + name; assetTouched = true; takeFile(file);
});

// ---- Prism details: versions, Unity
const REVIEW = {approved: 'Approved', changes: 'Changes wanted'};
function historyHtml(pr, path) {
  return (pr.history || []).length ? `<div class="hist">${pr.history.map(v => `<div class="hrow"><span class="v">${esc(v.version)}</span><span><span class="m">${[v.user, v.date].filter(Boolean).map(esc).join(' · ')}</span>${v.comment ? `<br>${esc(v.comment)}` : ''}
    ${v.review ? `<br><span class="rev ${esc(v.review)}">${REVIEW[v.review] || esc(v.review)}</span> <span class="m">${[v.review_by, v.review_date].filter(Boolean).map(esc).join(' · ')}</span>${v.review_note ? `<br>${esc(v.review_note)}` : ''}` : ''}</span>
    ${path ? `<span class="revb" data-rpath="${esc(path)}" data-rprod="${esc(pr.name)}" data-rver="${esc(v.version)}">${v.review === 'approved' ? '' : '<button data-review="approved" title="Approve this version">✓</button>'}${v.review === 'changes' ? '' : '<button data-review="changes" title="Ask for changes">↺</button>'}${v.review ? '<button data-review="none" title="Clear the review">×</button>' : ''}</span>` : ''}</div>`).join('')}</div>` : '';
}
// approve / ask for changes on a Prism version: written into the Prism project, so the team sees it
async function reviewClick(e) {
  const b = e.target.closest('button[data-review]'); if (!b) return false;
  const w = b.closest('.revb'), status = b.dataset.review; let note = '';
  if (status === 'changes') { note = await uiPrompt('What should change? (the team sees this in Prism)', ''); if (note === null) return true; }
  w.querySelectorAll('button').forEach(x => x.disabled = true);
  try { await api('/api/prism/review', {asset_path: w.dataset.rpath, product: w.dataset.rprod, version: w.dataset.rver, status, note}); await loadLibrary(false); keys = {}; render(); }
  catch (err) { alert(err.message); w.querySelectorAll('button').forEach(x => x.disabled = false); }
  return true;
}
document.addEventListener('click', e => { if (e.target.closest('button[data-review]')) reviewClick(e); });
function productHtml(path, pr) {
  const u = UNITY.imports[path + '|' + pr.name];
  return `<div class="prod"><div class="top"><b>${esc(pr.name)}</b><span class="ver">${esc(pr.latest || 'no version')}</span>${pr.master ? '<span class="meta">master</span>' : ''}
    ${u ? `<span class="meta" style="margin-left:auto;${pr.latest && u.version !== pr.latest && u.version !== 'master' ? 'color:var(--warn)' : ''}">Unity has ${esc(u.version)}</span>` : UNITY.ok ? '<span class="meta" style="margin-left:auto">not in Unity</span>' : ''}</div>
    ${pr.file ? `<div class="meta">${esc(pr.file)}</div>` : ''}${historyHtml(pr, path)}</div>`;
}
const unityLine = () => `<div class="stats" style="margin-top:14px">Unity project: <b>${esc(UNITY.project || 'not set')}</b>${UNITY.project && !UNITY.ok ? ' (not found)' : ''} <button class="link" data-unity>Change</button></div>`;
async function askUnity() {
  const v = await uiPrompt('Unity project folder (the one with Assets and ProjectSettings). Leave empty to turn it off.', UNITY.project || '');
  if (v === null) return;
  try { UNITY = await api('/api/unity-project', {path: v}); keys = {}; render(); } catch (e) { alert(e.message); }
}
// a Prism asset that has no object in this app yet: what Prism holds, and a way to start one here
function renderAsset() {
  const a = prismAsset(sel.slice(6));
  $('newv').hidden = $('chead').hidden = $('thread').hidden = $('composer').hidden = true; $('assetv').hidden = false;
  $('assetBox').classList.remove('wide');
  const h = !a ? '<div class="empty">This asset is not in the Prism project any more.</div>'
    : `<h2>${esc(a.name)}</h2><div class="path">${esc((PLIB.tree || {}).project || '')} / ${esc(a.path)}</div>`
      + (a.preview ? `<img class="hero" src="/prism/preview?p=${encodeURIComponent(a.path)}&t=${TOKEN}&v=${PLIB.rev}" data-zoom alt="">` : '')
      + (a.description ? `<p>${esc(a.description)}</p>` : '')
      + (a.products.length ? a.products.map(pr => productHtml(a.path, pr)).join('') : '<div class="note" style="text-align:left;padding:0">Nothing has been exported for this asset yet.</div>')
      + `<div class="btns" style="margin-top:16px">${charRigOf(a) ? `<button class="btn pri" data-charimp="${esc(a.path)}" title="A character rigged and animated elsewhere: its rig (${esc(charRigOf(a).name)}) and clips${charAnimOf(a) ? ' (' + esc(charAnimOf(a).name) + ')' : ''} come in as they are, with the 3D view. No credits, nothing made again.">Bring in as a character…</button>` : ''}${a.products.filter(pr => pr.latest && /\.(fbx|glb|gltf|obj)$/i.test(pr.file || '') && !looksRigged(a.path, pr.name)).map(pr =>
          `<button class="btn pri" data-import="${esc(a.path)}" data-prod="${esc(pr.name)}" title="Its model (${esc(pr.file)}, ${esc(pr.latest)}) becomes a MenaProp object: low-poly, bake, material, chat. Several things side by side can be split into pieces first. No credits.">Bring into MenaProp${a.products.length > 1 ? ': ' + esc(pr.name) : ''}…</button>`).join('')}<button class="btn" data-newfor="${esc(a.path)}">New object for this asset</button>`
      + (ARCH.has(a.path) ? `<button class="btn" data-arch="${esc(a.path)}" data-on="0">Take out of the archive</button>` : `<button class="btn" data-arch="${esc(a.path)}" data-on="1" title="Hidden here and in Prism (Prism's Omit); nothing is deleted">Archive</button>`)
      + `<button class="btn danger" data-delasset="${esc(a.path)}" title="Prism and Unity; asks for its name first">Delete everywhere…</button></div>` + unityLine();
  if (keys.asset !== h) { $('assetBox').innerHTML = h; keys.asset = h; }
}
// two objects side by side (Ctrl+click two, then Compare in the selection bar)
function modelSource(j) {
  if (j.mode === 'files') return 'Own files';
  if (j.provider === 'hunyuan') return 'Hunyuan' + (j.hunyuan && j.hunyuan.model ? ' ' + j.hunyuan.model : '');
  return 'Tripo' + ((j.settings || {}).multiview ? ', four views' : '');
}
function prismVersion(j) {
  const d = j.prism_defaults || {}, a = prismAsset(d.asset_path), pr = a && a.products.find(x => x.name === d.product);
  return (pr && pr.latest) || (j.prism || {}).version || '';
}
function matDiffHtml(j) {
  const rows = Object.entries(j.material || {}).filter(([k, v]) => k in MATP && !same(v, MATP[k]));
  if (!rows.length) return '<span>Material</span><b>defaults</b>';
  return rows.map(([k, v]) => `<span>${esc(MAT_LABELS[k] || k)}</span><b>${Array.isArray(v) ? `<i class="sw" style="background:${toHex(v)}"></i>` : (+v).toFixed(2)}</b>`).join('');
}
function compareCol(j) {
  const f = j.files || {}, shot = (k, t) => f[k] ? `<figure><img src="${fileUrl(j, f[k])}" data-zoom alt=""><figcaption>${t}</figcaption></figure>` : `<figure><span class="ph"></span><figcaption>${t}: none</figcaption></figure>`;
  return `<div class="ccol"><h3><button class="link" data-open="${j.id}">${esc(j.name)}</button></h3><div class="path">${esc(modelSource(j))} · ${esc(statusText(j))}</div>
    <div class="gal">${shot('front', 'Front')}${shot('preview', '3/4')}</div>
    <div class="stats">${stats(j).map(x => `<span>${x}</span>`).join('')}</div>
    <div class="kv" style="margin-top:12px">${matDiffHtml(j)}<span>In Prism</span><b>${esc(prismVersion(j) || 'not yet')}</b></div></div>`;
}
function renderCompare() {
  const js = sel.slice(4).split(',').map(id => JOBS.find(j => j.id === id));
  $('newv').hidden = $('chead').hidden = $('thread').hidden = $('composer').hidden = true; $('assetv').hidden = false;
  const h = js.length === 2 && js.every(Boolean) ? `<div class="cmp">${js.map(compareCol).join('')}</div>`
    : '<div class="empty">One of these objects is no longer in the list.</div>';
  $('assetBox').classList.add('wide');
  if (keys.asset !== h) { $('assetBox').innerHTML = h; keys.asset = h; }
}
// a rigged character in Prism (Characters/..., *_rig / *_anim products): brought in as a character, never as a prop
const looksRigged = (path, product) => /^characters\//i.test(path) || /_(rig|anim)$/i.test(product);
const charRigOf = a => a.products.find(pr => pr.latest && /_rig$/i.test(pr.name) && /\.fbx$/i.test(pr.file || ''));
const charAnimOf = a => a.products.find(pr => pr.latest && /_anim$/i.test(pr.name));
async function charImport(path) {
  const a = prismAsset(path), rig = a && charRigOf(a), anim = a && charAnimOf(a);
  if (!rig) return;
  const name = await uiPrompt(`Bring ${path.split('/').pop()} in as a character: ${rig.name} ${rig.latest}${anim ? ' and ' + anim.name + ' ' + anim.latest : ''}, as they are (no credits). Its name here:`,
    path.split('/').pop().replace(/[^A-Za-z0-9_]+/g, '_').slice(0, 60), '', 'Next');
  if (name === null) return;
  const animal = await uiPrompt('What animal is it (for the Character tab)?', 'monkey', '', 'Bring in');
  if (animal === null) return;
  try {
    const r = await api('/api/import', {action: 'character', asset_path: path, rig_product: rig.name, anim_product: anim ? anim.name : '', name: name.trim(), animal});
    await refresh(); if (r.made.length) select(r.made[0].id);
    toast(`<span><b>${esc(r.made[0].name)}</b>: its rig and clips are coming in from Prism (no credits)</span>`, 7000);
  } catch (err) { alert(err.message); }
}
// "Bring into MenaProp…": a Prism asset's model becomes an object (server import_act); whole, or picked pieces
function importDialog(path, product) {
  if (document.getElementById('impDlg')) return;
  const asset = path.split('/').pop().replace(/[^A-Za-z0-9_]+/g, '_').slice(0, 56);
  const el = document.createElement('div');
  el.className = 'dlg'; el.id = 'impDlg';
  let split = null;
  const draw = (msg) => {
    const rows = split ? split.pieces.map(p => `<label class="iprow"><input type="checkbox" data-ip="${p.n}"><img src="${p.pic}" alt="" data-zoom><span><b>Piece ${p.n}</b><small>${p.tris.toLocaleString('en-US')} tris · ${p.size.map(v => v < 1 ? (v * 100).toFixed(0) + ' cm' : v.toFixed(2) + ' m').join(' × ')}</small></span>
      <input class="vn" data-ipn="${p.n}" value="${esc(asset + '_' + String(p.n).padStart(2, '0'))}" spellcheck="false"></label>`).join('') : '';
    el.innerHTML = `<div class="dlgwin pdlg impwin" role="dialog" aria-modal="true"><p class="dt">Bring ${esc(path.split('/').pop())} into MenaProp</p>
      <p class="pdesc">The model of <b>${esc(product)}</b> becomes a MenaProp object: a low-poly, the bake, the material and its chat, here (no credits). Several things side by side (barks of a tree, a rock kit)? Split it into its pieces and pick the ones you want; each becomes an object of its own.</p>
      ${split ? `<div class="iphead"><img src="${split.whole}" alt="" data-zoom><span>${split.pieces.length} piece${split.pieces.length > 1 ? 's' : ''} found</span></div><div class="iprows">${rows}</div>`
        : `<div class="prow"><label class="f">Name<input id="ipName" value="${esc(asset)}" spellcheck="false"></label></div>`}
      <label class="ipopt"><input type="checkbox" id="ipLow"> It is a game-ready low-poly already: use it as it is (bake and material only)</label>
      <p class="err" id="ipErr">${esc(msg || '')}</p>
      <div class="tfoot">${split ? '<button class="btn" data-ipwhole>The whole model</button>' : '<button class="btn" data-ipsplit>Pieces…</button>'}<span class="sp"></span><button class="btn" data-ipclose>Cancel</button><button class="btn pri" data-ipok${split ? ' disabled' : ''}>Bring in</button></div></div>`;
  };
  draw();
  document.body.appendChild(el);
  el.addEventListener('keydown', e => { if (e.key === 'Escape') el.remove(); });
  el.addEventListener('change', () => {
    if (!split) return;
    const n = el.querySelectorAll('[data-ip]:checked').length, ok = el.querySelector('[data-ipok]');
    ok.disabled = !n; ok.textContent = n > 1 ? `Bring in ${n}` : 'Bring in';
  });
  el.addEventListener('click', async e => {
    if (e.target === el || e.target.closest('[data-ipclose]')) { el.remove(); return; }
    if (e.target.closest('[data-ipwhole]')) { split = null; draw(); return; }
    const sp = e.target.closest('[data-ipsplit]');
    if (sp) {
      sp.disabled = true; sp.textContent = 'Splitting… (Blender, seconds)';
      try { split = await api('/api/import', {action: 'pieces', asset_path: path, product}); draw(); } catch (err) { draw(err.message); }
      return;
    }
    const ok = e.target.closest('[data-ipok]'); if (!ok || ok.disabled) return;
    const asLow = el.querySelector('#ipLow').checked;
    const items = split ? [...el.querySelectorAll('[data-ip]:checked')].map(c => ({piece: +c.dataset.ip, name: el.querySelector(`[data-ipn="${c.dataset.ip}"]`).value.trim(), as_low: asLow}))
      : [{piece: 0, name: el.querySelector('#ipName').value.trim(), as_low: asLow}];
    const bad = items.find(x => !/^[A-Za-z0-9_]{1,60}$/.test(x.name));
    if (bad) { el.querySelector('#ipErr').textContent = `"${bad.name}": letters, digits and _ only.`; return; }
    ok.disabled = true; ok.textContent = 'Bringing in…';
    try {
      const r = await api('/api/import', {action: 'make', asset_path: path, product, id: split ? split.id : null, items});
      el.remove(); await refresh(); if (r.made.length) select(r.made[0].id);
      toast(`<span><b>${esc(r.made.map(x => x.name).join(', '))}</b>: the low-poly, bake and material are being made (no credits)</span>`, 7000);
    } catch (err) { el.querySelector('#ipErr').textContent = err.message; ok.disabled = false; ok.textContent = 'Bring in'; }
  });
}
$('assetBox').addEventListener('click', e => {
  if (e.target.closest('[data-unity]')) { askUnity(); return; }
  const ib = e.target.closest('[data-import]'); if (ib) { importDialog(ib.dataset.import, ib.dataset.prod); return; }
  const cb = e.target.closest('[data-charimp]'); if (cb) { charImport(cb.dataset.charimp); return; }
  const b = e.target.closest('[data-newfor]'); if (!b) return;
  const path = b.dataset.newfor;
  select('new'); $('fAsset').value = path; assetTouched = true;
  if (!$('fName').value) $('fName').value = path.split('/').pop().replace(/[^A-Za-z0-9_]+/g, '_').slice(0, 60);
  validate();
});
// right panel > Prism: where this object lives in Prism, its versions, and what Unity has
function renderPrismTab(j) {
  let h = '<div class="empty">Select an object</div>';
  if (j) {
    const d = j.prism_defaults || {}, a = prismAsset(d.asset_path), pr = a && a.products.find(x => x.name === d.product);
    const hist = j.prism && j.prism.history || [], lastPub = hist.length ? hist[hist.length - 1].t : 0, drift = lastPub && (j.finished || 0) > lastPub + 3000;
    h = `<div class="kv"><span>Project</span><b>${esc((PLIB.tree || {}).project || '—')}</b><span>Asset</span><b>${esc(d.asset_path || '')}</b><span>Product</span><b>${esc(d.product || '')}</b>
        <span>In Prism</span><b>${pr && pr.latest ? esc(pr.latest) : 'not yet'}</b></div>`
      + (drift ? '<div class="warnbox">This object changed after it was sent to Prism. Send it again to publish the new look.</div>' : '')
      + (pr ? productHtml(d.asset_path, pr) : '')
      + (a ? a.products.filter(x => x !== pr).map(x => productHtml(a.path, x)).join('') : '')
      + `<div class="btns">${(j.files || {}).maps ? '<button class="btn pri" data-prismsend>Send to Prism</button>' : ''}${unityButton(j, pr)}</div>` + unityLine();
  }
  if (keys.ptab !== h) { $('prismpanel').innerHTML = h; keys.ptab = h; }
}
// Unity still has to import what Prism has: the server asks the open Unity editor (through Claude Code) to do it
function unityButton(j, pr) {
  if (!UNITY.ok || !((pr && pr.latest) || (j.prism || {}).version)) return '';
  return j.unity_busy ? '<button class="btn" disabled>Importing into Unity…</button>' : '<button class="btn" data-unityimport>Import into Unity</button>';
}
$('prismpanel').addEventListener('click', async e => {
  if (e.target.closest('[data-unity]')) { askUnity(); return; }
  const u = e.target.closest('[data-unityimport]');
  if (u && current()) {
    u.disabled = true;
    try { await api(`/api/jobs/${current().id}/unity`, {}); stick = true; refresh(); } catch (err) { alert(err.message); u.disabled = false; }
    return;
  }
  if (e.target.closest('[data-prismsend]') && current()) openPrism(current());
});
$('newBtn').onclick = () => select('new');
$('masterBtn').onclick = () => select('master');

// ---------------- middle: the conversation of one object
const STEPS = ['Model', 'Low + colour', 'Painter', 'Result'];
function stepIndex(j) {
  if (j.status === 'tripo') return 0;
  const s = j.step || '';
  if (/Render/.test(s)) return 3;
  if (/Painter/.test(s)) return 2;
  return j.status === 'pipeline' ? 1 : -1;
}
function stats(j) {
  const s = (j.summary || {}).steps || {}, al = s.align || {}, pa = s.painter || {}, a = al.after || {}, out = [];
  if (al.faces != null) out.push(`Low <b>${al.faces}</b> faces`);
  if (al.high_tris != null) out.push(`High <b>${(al.high_tris / 1000).toFixed(0)}k</b> tri`);
  if (a.low_to_high) out.push(`Low–high gap <b>${Math.max(a.low_to_high.p95_pct, a.high_to_low.p95_pct).toFixed(2)}%</b>`);
  if (pa.checks_passed != null) out.push(`Painter <b>${pa.checks_passed}</b> checks passed${(pa.checks_failed || []).length ? ', ' + pa.checks_failed.length + ' failed' : ''}`);
  if ((j.settings || {}).sizeLog2) out.push(`Texture <b>${2 ** j.settings.sizeLog2}</b>`);
  if ((j.costs || []).length) out.push(`Paid jobs <b>${j.costs.length}</b>`);
  return out;
}
// paid generator jobs: recorded by the server when each paid step is submitted (no money amounts)
const COST_NAMES = {tripo_model: ['Tripo model', 'Tripo models'], tripo_views: ['views job', 'views jobs', 'Tripo four views'],
                    tripo_texture: ['Tripo texture', 'Tripo textures'], hunyuan_model: ['Hunyuan model', 'Hunyuan models'],
                    tripo_candidate: ['Tripo candidate', 'Tripo candidates'], higgsfield_image: ['Higgsfield image', 'Higgsfield images'],
                    higgsfield_video: ['Higgsfield video', 'Higgsfield videos'], tripo_character: ['Tripo character model', 'Tripo character models'],
                    tripo_barebody: ['Tripo furless body', 'Tripo furless bodies']};
const costName = (k, n) => (COST_NAMES[k] || [k, k])[n === 1 ? 0 : 1];
// Tripo reference prices (app/credits.py PRICES): what a step costs, shown next to every paid action. Estimates.
let PRICES = {tripo_character: 110, tripo_model: 40, tripo_model_geo: 30, tripo_views: 10, tripo_texture: 10, p1: 35, p2: 100, remesh: 5, smart: 10};
const crd = n => n ? '≈ ' + Math.round(n).toLocaleString('en-US') + ' credits' : '';
function tripoCost(type, p, j) {        // the credits one paid request will take (Tripo only; Hunyuan has no price list)
  p = p || {};
  const tex = p.texture_quality === 'detailed' ? 2 * PRICES.tripo_texture : PRICES.tripo_texture;
  const s = (j && j.settings) || {};
  if (type === 'start' && j && j.kind === 'character') return PRICES.tripo_character || 110;
  if (type === 'start') return s.multiview ? PRICES.tripo_views + PRICES.tripo_model : s.approveModel ? PRICES.tripo_model_geo : PRICES.tripo_model;
  if (type === 'texture' || type === 'retexture') return tex;
  if (type === 'regenerate') return PRICES.tripo_model + (p.multiview ? PRICES.tripo_views : 0) + (p.texture_quality === 'detailed' ? PRICES.tripo_texture : 0);
  if (type === 'new_object') return PRICES.tripo_model + (p.multiview ? PRICES.tripo_views : 0);      // its model + texture
  return 0;
}
function renderSpend(month) {
  const h = Object.keys(COST_NAMES).filter(k => month[k]).map(k => `${month[k]} ${costName(k, month[k])}`).join(' · ') + (month._credits ? ` (Tripo ${crd(month._credits)})` : '') + (month._hf_credits ? ` (Higgsfield ${crd(month._hf_credits)})` : '');
  if (keys.spend !== h) { $('spend').textContent = h ? 'This month: ' + h : ''; $('spend').hidden = !h; keys.spend = h; }
}
// ---------------- credits in the top bar (app/credits.py): Higgsfield live; Tripo live with a pasted sign-in, else estimated
let CRED = {};
const credNum = v => v == null ? '' : Math.floor(v).toLocaleString('en-US');      // never shows more than there is
const credAgo = t => t ? ago(t * 1000) : '';
function renderCredits(c) {
  CRED = c || {};
  const t = CRED.tripo || {}, h = CRED.higgsfield || {};
  const tv = t.live != null && !t.error ? credNum(t.live) : t.estimate != null ? '≈ ' + credNum(t.estimate) : '';
  const hv = h.live != null ? credNum(h.live) : '';
  const parts = [tv ? `<span class="cp${t.error ? ' warn' : ''}"><b>Tripo</b> ${tv}</span>` : `<span class="cp dim"><b>Tripo</b> set up</span>`];
  if (h.connected) parts.push(`<span class="cp${h.error ? ' warn' : ''}"><b>Higgsfield</b> ${hv || '…'}</span>`);
  const k = parts.join('');
  if (keys.cred !== k) { $('cBtn').innerHTML = k; $('cBtn').hidden = false; keys.cred = k; }
  if (!$('cPop').hidden) credPop();
}
function credPop() {
  const t = CRED.tripo || {}, h = CRED.higgsfield || {};
  const tLive = t.connected && t.live != null && !t.error;
  const tRow = tLive ? `<div class="cbig">${credNum(t.live)}<small>live · ${credAgo(t.t)}${t.plan ? ' · ' + esc(t.plan) : ''}${t.expiring ? ' · ' + credNum(t.expiring) + ' expiring' : ''}</small></div>`
    : t.estimate != null ? `<div class="cbig">≈ ${credNum(t.estimate)}<small>estimate: ${t.base_source === 'live' ? 'last live reading' : 'the balance you typed'} ${t.base_t ? ago(t.base_t) : ''}${t.spent_since ? ', minus ≈ ' + credNum(t.spent_since) + ' for the paid steps since' : ''}</small></div>`
    : `<div class="cbig dim">Not set<small>Type the balance from Tripo's website, or connect the live balance.</small></div>`;
  const tErr = t.error ? `<p class="cerr">${esc(t.error)}</p>` : '';
  const hRow = !h.connected ? `<div class="cbig dim">Not connected<small>Connect Higgsfield on the setup screen (menu).</small></div>`
    : `<div class="cbig">${h.live != null ? credNum(h.live) : '…'}<small>live · ${credAgo(h.t)}${h.plan ? ' · ' + esc(h.plan) : ''}</small></div>${h.error ? `<p class="cerr">${esc(h.error)}</p>` : ''}`;
  const html = `<div class="csec"><h5>Tripo</h5>${tRow}${tErr}<div class="cacts">
      <button class="link" data-c="tripo_live">${t.connected ? 'Paste a new sign-in…' : 'Connect live balance…'}</button>
      <button class="link" data-c="tripo_set">Type the balance…</button>
      <button class="link" data-c="membership">Open Tripo</button>${t.connected ? '<button class="link danger" data-c="tripo_forget">Forget sign-in</button>' : ''}</div></div>
    <div class="csec"><h5>Higgsfield</h5>${hRow}</div>
    <p class="cnote">Read every minute and after each paid step. Tripo's estimate uses reference prices and does not see credits spent on the website.</p>`;
  if (keys.cpop !== html) { $('cPop').innerHTML = html; keys.cpop = html; }
}
function tripoSignInDialog() {
  return new Promise(done => {
    const el = document.createElement('div');
    el.className = 'dlg';
    el.innerHTML = `<div class="dlgwin cdlg" role="dialog" aria-modal="true"><p class="dt">Live Tripo balance</p>
      <p class="dd2">Tripo has no official way to read the balance, so the app reads it the way Tripo's website does, with the website's sign-in. Tripo can change this any day; then the app falls back to the estimate.</p>
      <ol class="csteps"><li>Open <b>studio.tripo3d.ai</b> in Chrome or Edge and sign in.</li><li>Press <b>F12</b>, open <b>Application</b> → <b>Cookies</b> → <b>https://studio.tripo3d.ai</b>.</li><li>Click <b>ory_kratos_session</b> and copy its <b>Value</b>.</li></ol>
      <input class="di" type="password" placeholder="Paste the value here" autocomplete="off" spellcheck="false">
      <p class="cnote">This is your Tripo sign-in: whoever has it can use your account. It is kept encrypted on this computer only, never on the project drive. It lasts about a month.</p>
      <p class="err" id="tsErr"></p>
      <div class="db"><button type="button" class="hbtn" data-x="no">Cancel</button><button type="button" class="cta" data-x="yes">Connect</button></div></div>`;
    document.body.appendChild(el);
    const inp = el.querySelector('.di'), err = el.querySelector('#tsErr'), go = el.querySelector('[data-x=yes]');
    const end = v => { el.classList.add('out'); document.removeEventListener('keydown', key, true); setTimeout(() => el.remove(), 160); done(v); };
    const ok = async () => {
      if (!inp.value.trim()) { err.textContent = 'Paste the value first.'; return; }
      go.disabled = true; err.textContent = 'Checking with Tripo…';
      try { const r = await api('/api/credits', {action: 'tripo_signin', value: inp.value}); inp.value = ''; end(r); }
      catch (e) { err.textContent = e.message; go.disabled = false; }
    };
    const key = e => { if (e.key === 'Escape') { e.preventDefault(); end(null); } else if (e.key === 'Enter') { e.preventDefault(); ok(); } };
    document.addEventListener('keydown', key, true);
    el.addEventListener('click', e => { const b = e.target.closest('[data-x]'); if (b) b.dataset.x === 'yes' ? ok() : end(null); });
    inp.focus();
  });
}
$('cBtn').addEventListener('click', () => { const p = $('cPop'); p.hidden = !p.hidden; if (!p.hidden) { keys.cpop = null; credPop(); api('/api/credits', {action: 'refresh'}).catch(() => {}); } });
document.addEventListener('click', e => { if (!e.target.closest('.cwrap') && !e.target.closest('.dlg')) $('cPop').hidden = true; });
$('cPop').addEventListener('click', async e => {
  const b = e.target.closest('[data-c]'); if (!b) return;
  const a = b.dataset.c;
  try {
    if (a === 'tripo_live') { const r = await tripoSignInDialog(); if (r) renderCredits(r); return; }
    if (a === 'tripo_set') {
      const v = await uiPrompt('Tripo balance\n\nThe number on Tripo\'s website (Membership, or the credits next to your picture). The estimate starts from it and goes down with every paid step the app makes.', CRED.tripo && CRED.tripo.estimate != null ? String(Math.round(CRED.tripo.estimate)) : '');
      if (v === null) return;
      renderCredits(await api('/api/credits', {action: 'tripo_set', value: v})); return;
    }
    if (a === 'tripo_forget' && !await uiConfirm('Forget the Tripo sign-in?\n\nThe balance becomes an estimate again.', 'Forget')) return;
    renderCredits(await api('/api/credits', {action: a}));
  } catch (err) { alert(err.message); }
});
function costsHtml(j) {
  let c = j.costs || [];
  if (!c.length) return '';
  const when = t => new Date(t).toLocaleString('en-GB', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'});
  const price = x => x.credits != null ? x.credits : x.kind === 'tripo_candidate' ? PRICES[String(x.key || '').split('-')[0]] || 0 : PRICES[x.kind] || 0;   // older records have no figure
  c = c.map(x => Object.assign({}, x, {credits: price(x)}));
  const total = c.reduce((s, x) => s + (x.credits || 0), 0);
  return `<div class="paid"><h4>Paid jobs${total ? ` <small>${crd(total)} in all</small>` : ''}</h4>${c.map(x => `<div class="prow"><span>${esc(when(x.t))}</span><span>${esc((COST_NAMES[x.kind] || [])[0] || costName(x.kind, 1))}${x.key ? ' · ' + esc(String(x.key).split('-')[0]) : ''}</span><span class="m">${x.credits ? crd(x.credits) : 'run ' + esc(x.attempt)}</span></div>`).join('')}</div>`;
}
// The latest result is one quiet row with a thumbnail; the pictures themselves live in the right panel.
function resultCard(j, m) {
  // the finished object as the design's panel: three big numbers, then the renders
  const f = j.files || {}, st = (j.summary || {}).steps || {}, al = st.align || {}, maps = (st.results || {}).maps || {};
  const ch = j.kind === 'character' ? j.character || {} : null;     // a character: its own numbers
  const facts = ch ? [[(ch.check || {}).faces ? ch.check.faces.toLocaleString('en-US') : '', 'Faces'], [(ch.rig || {}).bones || '', 'Bones'],
                      [(ch.clips || []).filter(x => x.ok).length || '', 'Clips']].filter(x => x[0]) :
                [[al.tris != null ? al.tris.toLocaleString('en-US') : '', 'Triangles'],
                 [(j.settings || {}).sizeLog2 ? ({10: '1K', 11: '2K', 12: '4K'}[j.settings.sizeLog2] || 2 ** j.settings.sizeLog2) : '', 'Texture size'],
                 [Object.keys(maps).length || '', 'Unity maps']].filter(x => x[0]);
  const shots = ['preview', 'front', 'maps'].filter(k => f[k]);
  return `<div class="card bake"><div class="h">${esc(m.text.replace(/[.]$/, ''))}<small>${ago(m.finished || j.finished)}</small></div>
    ${facts.length ? `<div class="facts">${facts.map(x => `<div><b>${x[0]}</b><span>${x[1]}</span></div>`).join('')}</div>` : ''}
    ${shots.length ? `<div class="rrow">${shots.map(k => `<img src="${fileUrl(j, f[k])}" data-zoom alt="">`).join('')}</div>` : ''}</div>`;
}
function candCard(j, m) {
  // low-poly candidates of one batch: pictures to pick from (free; the pick runs the pipeline again at that face count)
  const cs = (j.candidates || []).filter(c => (c.batch || 1) === (m.batch || 1));
  const busy = running(j) || j.status === 'queued' || j.cand_busy || j.away;
  const from = {file: 'from your files · free', zbrush: 'ZBrush ZRemesher, quads · free', p1: 'Tripo Smart Mesh P1 · paid', p2: 'Tripo Smart Mesh P2 · paid', retopo: "Tripo's low-poly of the HD · paid"}[m.source] || "from this object's HD model · free";
  return `<div class="card cands"><div class="h">Low-poly candidates<small>${from}</small></div>
    <div class="cgrid">${cs.map(c => `<figure class="${j.picked === c.n ? 'on' : ''}"><img src="${fileUrl(j, c.pic)}" data-zoom alt="" loading="lazy">
      <figcaption><b>#${c.n} · ${c.tris.toLocaleString('en-US')} tris</b>${c.origin ? `<small>${esc(c.origin)}</small>` : c.file && c.faces ? `<small>${c.faces.toLocaleString('en-US')} asked</small>` : ''}<button class="btn${j.picked === c.n ? '' : ' pri'}" data-pick="${c.n}"${busy || j.picked === c.n ? ' disabled' : ''}>${j.picked === c.n ? 'In use' : 'Use this one'}</button></figcaption></figure>`).join('')}</div></div>`;
}
function candDialog(j) {
  // where the candidates come from: made here for free, the user's own files, or made by Tripo (paid, asked again before it starts)
  return new Promise(done => {
    const ids = j.tripo || {}, hasImg = !!j.image, onTripo = !!(ids.high_model_id || ids.hd_model_id);
    const opts = [
      ['blender', "From this object's HD model", 'Made in Blender at each face count · free', true],
      ['zbrush', 'ZBrush ZRemesher (quads)', ZBRUSH ? "Clean quad topology from this object's HD model: ZBrush runs out of sight (DynaMesh, then ZRemesher), about a minute per candidate · free" : 'ZBrush 2024 or newer was not found on this computer (install it, then Check again in the setup)', ZBRUSH],
      ['file', 'My own model files', '.glb / .fbx, for example downloaded from the Tripo website · free', true],
      ['p1', 'Tripo Smart Mesh P1', `A new model from the concept image, triangles. Its shape differs from the HD, so baked detail can smear · ${crd(PRICES.p1)} each`, hasImg],
      ['p2', 'Tripo Smart Mesh P2', `A new model from the concept image, quads. Its shape differs from the HD too · ${crd(PRICES.p2)} each (Tripo's website makes four for one price)`, hasImg],
      ['retopo', "Tripo's low-poly of the HD model", (ids.high_model_id ? 'Retopology of the same model, so the bakes fit' : onTripo ? 'Made from this object’s model on Tripo, so the bakes fit' : 'The HD model of this object is not on Tripo') + ' · ' + crd(ids.high_model_id ? PRICES.remesh : PRICES.smart) + ' each', onTripo]];
    let src = 'blender', files = [];
    const el = document.createElement('div');
    el.className = 'dlg';
    el.innerHTML = `<div class="dlgwin cdlg" role="dialog" aria-modal="true"><p class="dt">Low-poly candidates</p>
      <p class="dd2">Several versions of the low-poly to pick from. The one you pick is fitted onto the HD model and gets its colour and bakes.</p>
      <div class="copts">${opts.map(o => `<button type="button" class="copt" data-src="${o[0]}"${o[3] ? '' : ' disabled'}><i class="radio"></i><span><b>${esc(o[1])}</b><small>${esc(o[2])}</small></span></button>`).join('')}</div>
      <label class="cf" id="cdFaces">Face counts (500 to 50000, up to six; Tripo: 20000 at most)<input class="di" value="1000, 2000, 3000, 5000" autocomplete="off" spellcheck="false"></label>
      <div class="cf" id="cdFiles" hidden>Model files (up to six)<div class="cfrow"><input class="di" placeholder="C:\\...\\model.glb; C:\\...\\other.fbx" autocomplete="off" spellcheck="false"><button type="button" class="hbtn" data-x="browse">Choose…</button></div></div>
      <p class="err" id="cdErr"></p>
      <div class="db"><button type="button" class="hbtn" data-x="no">Cancel</button><button type="button" class="cta" data-x="yes">Make candidates</button></div></div>`;
    document.body.appendChild(el);
    const q = s => el.querySelector(s), paid = () => ['p1', 'p2', 'retopo'].includes(src);
    const draw = () => {
      el.querySelectorAll('.copt').forEach(b => b.classList.toggle('on', b.dataset.src === src));
      q('#cdFaces').hidden = src === 'file'; q('#cdFiles').hidden = src !== 'file';
      q('[data-x=yes]').textContent = paid() ? 'Continue' : 'Make candidates'; q('#cdErr').textContent = '';
    };
    const end = v => { el.classList.add('out'); document.removeEventListener('keydown', key, true); setTimeout(() => el.remove(), 160); done(v); };
    const ok = () => {
      if (src === 'file') {
        files = q('#cdFiles input').value.split(';').map(s => s.trim().replace(/^"|"$/g, '')).filter(Boolean);
        if (!files.length || files.length > 6) { q('#cdErr').textContent = 'Give one to six model files.'; return; }
        return end({source: src, files});
      }
      const faces = q('#cdFaces input').value.split(/[ ,;]+/).filter(Boolean).map(Number);
      if (!faces.length || faces.length > 6 || faces.some(f => !(f >= 500 && f <= 50000))) { q('#cdErr').textContent = 'Give one to six face counts between 500 and 50000.'; return; }
      end({source: src, faces, paid: paid(), label: (opts.find(o => o[0] === src) || [])[1]});
    };
    const key = e => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); end(null); }
      else if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); ok(); }
    };
    document.addEventListener('keydown', key, true);
    el.addEventListener('mousedown', e => { if (e.target === el) end(null); });
    el.addEventListener('click', async e => {
      const o = e.target.closest('.copt'); if (o && !o.disabled) { src = o.dataset.src; draw(); return; }
      const b = e.target.closest('[data-x]'); if (!b) return;
      if (b.dataset.x === 'no') return end(null);
      if (b.dataset.x === 'yes') return ok();
      try {                                                    // browse: the Windows file picker (typing the paths works too)
        const a = window.pywebview && window.pywebview.api;
        if (a && a.pick_models) { const got = await a.pick_models(); if (got && got.length) q('#cdFiles input').value = got.join('; '); }
        else q('#cdErr').textContent = 'Type the full paths here, separated by ;';
      } catch (err) { q('#cdErr').textContent = 'Type the full paths here, separated by ;'; }
    });
    draw();
    q('#cdFaces input').focus();
  });
}
// "Work on it here…": what comes from the object's backup on the project drive, and how big it is. The object itself
// always comes; its versions (with a small picture each) and the Painter project are picked. null: nothing happens.
function bringDialog(j) {
  return new Promise(done => {
    const el = document.createElement('div');
    el.className = 'dlg';
    el.innerHTML = `<div class="dlgwin cdlg brdlg" role="dialog" aria-modal="true"><p class="dt">Work on "${esc(j.name)}" on this computer?</p>
      <div class="brbody"><p class="dd2">Looking at its backup on the project drive…</p></div>
      <div class="db"><span class="brsum"></span><button type="button" class="hbtn" data-x="no">Cancel</button><button type="button" class="cta" data-x="yes" disabled>Bring it here</button></div></div>`;
    document.body.appendChild(el);
    const q = s => el.querySelector(s), yes = q('[data-x=yes]');
    let plan = null, over = false;
    const end = v => { if (over) return; over = true; el.classList.add('out'); document.removeEventListener('keydown', key, true); setTimeout(() => el.remove(), 160); done(v); };
    const picked = () => [...el.querySelectorAll('[data-bv]:checked')].map(c => +c.dataset.bv);
    const painter = () => !!(q('#brSpp') && q('#brSpp').checked);
    const sum = () => {
      const files = {}, on = new Set(picked());         // a file that several chosen versions share is copied once
      plan.versions.forEach(v => { if (on.has(v.n)) Object.assign(files, v.files); });
      const b = Object.values(files).reduce((a, x) => a + x, plan.object + (painter() ? plan.painter : 0));
      q('.brsum').innerHTML = `<b>${sizeText(b)}</b> to copy`;
      const all = q('[data-x=all]'); if (all) all.textContent = on.size === plan.versions.length ? 'None' : 'All';
    };
    const ok = () => { if (yes.disabled) return; end(plan.backup ? {versions: picked(), painter: painter()} : {ask: true}); };
    const key = e => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); end(null); }
      else if (e.key === 'Enter' && !(e.target.closest && e.target.closest('[data-x]'))) { e.preventDefault(); e.stopPropagation(); ok(); }
    };
    document.addEventListener('keydown', key, true);
    el.addEventListener('mousedown', e => { if (e.target === el) end(null); });
    el.addEventListener('change', () => plan && sum());
    el.addEventListener('click', e => {
      const b = e.target.closest('[data-x]'); if (!b) return;
      if (b.dataset.x === 'no') return end(null);
      if (b.dataset.x === 'yes') return ok();
      const on = picked().length !== plan.versions.length;
      el.querySelectorAll('[data-bv]').forEach(c => { c.checked = on; });
      sum();
    });
    q('[data-x=no]').focus();
    const when = t => new Date(t).toLocaleString('en-GB', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'});
    const own = v => Object.values(v.files).reduce((a, x) => a + x, 0);
    (async () => {
      try { plan = await api(`/api/jobs/${j.id}/takeover`, {action: 'plan'}); }
      catch (err) { if (!over) q('.brbody').innerHTML = `<p class="dd2">${esc(err.message)}</p>`; return; }
      if (over) return;
      const after = `After that, ${esc(plan.home)} can only read and chat until it takes the object back.`;
      if (!plan.backup) {
        q('.brbody').innerHTML = `<p class="dd2">It has no backup on the project drive yet, so ${esc(plan.home)} is asked to hand it over; MenaProp must be open there. ${after}</p>`;
        yes.textContent = 'Ask for it'; yes.disabled = false; yes.focus(); return;
      }
      q('.brbody').innerHTML = `<p class="dd2">It comes from its backup on the project drive (${ago(plan.t)}, from ${esc(plan.from || plan.home)}). ${after}</p>
        <div class="brrow fix"><input type="checkbox" checked disabled><span><b>The object</b><small>Its current result, HD model and bakes: what it needs to work here</small></span><em>${sizeText(plan.object)}</em></div>
        ${plan.painter === null ? '' : `<label class="brrow"><input type="checkbox" id="brSpp"><span><b>Painter project</b><small>Only for "Open in Painter"; if you leave it, it comes by itself then</small></span><em>${sizeText(plan.painter)}</em></label>`}
        <div class="brhead">Versions <small>the ones you leave stay on the drive; History brings them later</small>${plan.versions.length > 1 ? '<button type="button" class="link" data-x="all">All</button>' : ''}</div>
        <div class="brlist">${plan.versions.map((v, i) => `<label class="brrow"><input type="checkbox" data-bv="${v.n}"${i ? '' : ' checked'}><span class="brpic" data-bp="${v.n}"></span>
          <span><b>v${String(v.n).padStart(3, '0')}</b>${v.pinned ? ' <span class="htag pin">Kept</span>' : ''}<span class="brl">${esc(v.label)}</span><small>${esc(BY[v.by] || v.by || '')} · ${when(v.t)}</small></span>
          <em${own(v) ? '' : ' title="Its files are the same as the object’s current result, or here already"'}>${own(v) ? sizeText(own(v)) : 'No extra'}</em></label>`).join('') || '<p class="dd2">It has no versions yet.</p>'}</div>`;
      yes.disabled = false; sum(); yes.focus();
      for (const v of plan.versions) {                  // the small pictures, one after the other: the list does not wait
        if (over) return;
        try {
          const r = await api(`/api/jobs/${j.id}/takeover`, {action: 'thumb', n: v.n}), p = q(`[data-bp="${v.n}"]`);
          if (r.file && p) p.innerHTML = `<img src="${fileUrl(j, r.file)}" alt="">`;
        } catch (err) { /* no picture: the row stays without one */ }
      }
    })();
  });
}
function prismCard(m) {
  const r = m.prism || {};
  return `<div class="note">Sent to Prism: <b>${esc(r.project)}</b> · ${esc(r.asset_path)} · ${esc(r.product)} <b>${esc(r.version)}</b></div>`;
}
// tool calls of a turn, as Claude Code lists them
const toolName = n => n.startsWith('mcp__') ? n.split('__').slice(1).join(' · ') : n;
const toolLine = x => `<div class="tl"><b>${esc(toolName(x.name || ''))}</b> ${esc(x.detail || '')}</div>`;
function toolsHtml(tools) {
  if (!tools || !tools.length) return '';
  return `<details class="tools"><summary>${tools.length} tool${tools.length === 1 ? '' : 's'} used ▸</summary>${tools.map(toolLine).join('')}</details>`;
}
function traceHtml(trace, thinking) {
  if (!thinking) return '';
  return `<div class="trace">${(trace || []).slice(-5).map(toolLine).join('')}</div><div class="typing">Claude ${esc(thinking)}…</div>`;
}
// "Materyal değişiyor: oxide_amount=0.65, oxide_color=[...]" -> Turkish labels and a colour swatch
function prettyNote(text) {
  return md(text).replace(/(\w+)=(\[[\d.,\s]+\]|[\d.]+|true)/g, (all, k, v) => {
    const label = MAT_LABELS[k]; if (!label) return k === 'reset' ? 'defaults' : all;
    if (v[0] === '[') { try { return `${label} <i class="sw" style="background:${toHex(JSON.parse(v))}"></i>`; } catch (e) { return label; } }
    return `${label} ${(+v).toFixed(2)}`;
  });
}
function intro(j) {
  const f = j.files || {}, s = j.settings || {};
  const what = j.kind === 'character' ? (j.mode === 'files' ? 'A character from my model' : 'A character from this image')
    : j.mode === 'files' ? 'Start with my own models' : 'Make a prop from this image';
  return `<div class="m user">${f.input ? `<img class="concept" src="${fileUrl(j, f.input)}" data-zoom alt="">` : ''}
    <div class="bub">${what}: <b>${esc(j.name)}</b>${j.kind === 'character' ? ` · ${esc((j.character || {}).animal || '')}` : s.faceLimit ? ` · ${s.faceLimit} faces ·${2 ** (s.sizeLog2 || 12)} px` : ''}</div></div>`;
}
function renderMsgs(j) {
  const th = activeTh(j), chat = (j.chat || []).filter(m => msgInThread(m, th));
  const results = chat.filter(m => m.role === 'result');
  const lastRes = results[results.length - 1];
  const tt = (j.threads || []).find(t => t.id === th);
  const out = [th === 'main' ? intro(j) : `<div class="note cnew">Conversation <b>${esc(tt ? tt.title : '')}</b> of ${esc(j.name)}: its own memory. It knows the other conversations of this object and the other objects, and the app's results and cards show here too.</div>`];
  // jobs from before the chat-centred UI have no result message: show their result right after the start
  if (!results.length && th === 'main' && j.files && (j.files.preview || j.files.maps)) out.push(resultCard(j, {text: 'Ready.', finished: j.finished}));
  for (const m of chat) {
    if (m.role === 'user') out.push(`<div class="m user">${m.via === 'master' ? '<span class="who">From the main chat</span>' : ''}${m.image ? `<img class="cimg" src="${fileUrl(j, m.image)}" data-zoom alt="">` : ''}${m.image && m.text === '(a picture)' ? '' : `<div class="bub">${esc(m.text)}</div>`}</div>`);
    else if (m.role === 'assistant') out.push(`<div class="m assistant"><span class="who">Claude</span>${toolsHtml(m.tools)}<div class="bub">${md(m.text)}</div></div>`);
    else if (m.role === 'note') {
      // notes that only repeat what a later row says add nothing
      if (/^(Materyal güncellendi|Yeniden çalıştırma bitti|Tripo işi ve devamı bitti|Material updated|Re-run finished|Tripo job and the rest finished|New model finished)/.test(m.text)) continue;
      if (/^(Prism'e gönderiliyor|Onaylandı, Prism|Sending to Prism|Approved, Prism)/.test(m.text) && chat.slice(chat.indexOf(m) + 1).some(x => x.role === 'prism')) continue;
      out.push(`<div class="note">${prettyNote(m.text)}</div>`);
    }
    else if (m.role === 'result') { if (m === lastRes) out.push(resultCard(j, m)); }   // older results add nothing
    else if (m.role === 'prism') out.push(prismCard(m));
    else if (m.role === 'candidates') out.push(candCard(j, m));
    else if (m.role === 'rig') {
      const r = m.rig || {};
      out.push(`<div class="card rig"><div class="h">Rigged<small>${(r.bones || []).length} bones${(r.clips || []).length ? ' · clips: ' + r.clips.map(esc).join(', ') : ''}</small></div>
        <div class="det">${(r.bones || []).map(esc).join(' · ')}</div>${(r.warnings || []).length ? `<div class="det warn">${r.warnings.map(esc).join('<br>')}</div>` : ''}
        <div class="rrow">${(r.pictures || []).map(p => `<img src="${fileUrl(j, 'rig/' + p)}" data-zoom alt="" loading="lazy">`).join('')}</div>
        <div class="det">${esc(r.fbx || '')} <button class="link" data-act="open">Open folder</button>${r.glb ? ' <button class="link" data-act="rigview" title="The rigged model and its clips in the 3D view">Play in 3D</button>' : ''} <button class="link" data-act="rigclips" title="Length, reverse copy, remove: no Claude, a few seconds">Clips…</button></div></div>`);
    }
    else if (m.role === 'export') out.push(`<div class="note">Exported to <b>${esc(m.folder || '')}</b> <button class="link" data-act="reveal">Open folder</button></div>`);
    else if (m.role === 'confirm' && (m.action || {}).type === 'material') {
      if (m.state !== 'pending') { out.push(`<div class="note">${m.state === 'approved' ? 'Approved' : 'Not used'}: ${esc(m.text)}</div>`); continue; }
      const p = j.material_plan || {};
      const rows = p.engine === 'layers' ? `<div class="mlayers">${(p.layers || []).map(L => `<div class="ml"><span class="sw" style="background:${L.smart_material ? '#ccc' : L.color === 'basecolor' ? 'linear-gradient(135deg,#c9a46b,#6b8cc9)' : 'rgb(' + (L.color || [0.5, 0.5, 0.5]).map(x => Math.round(x * 255)).join(',') + ')'}"></span><b>${esc(L.name)}</b><small>${L.smart_material ? esc(L.smart_material) : (L.color === 'basecolor' ? 'base colour' : 'colour') + ` · metal ${(+L.metallic).toFixed(2)} · rough ${(+L.roughness).toFixed(2)}`}${L.opacity < 1 ? ` · ${Math.round(L.opacity * 100)}%` : ''}${L.mask ? ' · mask ' + esc(L.mask.smart_mask) : ''}</small></div>`).join('')}</div>` : '';
      out.push(`<div class="card confirm mat"><div class="h">Claude's material<small>free · your OK before Painter runs</small></div><div>${esc(m.text)}</div>${rows}${m.reason ? `<div class="det">${esc(m.reason)}</div>` : ''}
        <div class="btns"><button class="btn pri" data-confirm="${m.id}" data-accept="1" data-kind="material">Use it</button><button class="btn" data-mengine="painter">Naci's silver</button><button class="btn" data-mengine="designer">Designer sliders</button><button class="btn" data-mengine="redecide">Decide again</button><button class="btn" data-confirm="${m.id}" data-kind="material">Stop</button></div></div>`);
      continue;
    }
    else if (m.role === 'confirm' && (m.action || {}).type === 'texture') {     // the model is made: which image to texture it from
      if (m.state !== 'pending') { out.push(`<div class="note">${m.state === 'approved' ? 'Approved' : 'Stopped'}: ${esc(m.text)}</div>`); continue; }
      const tf = j.texture_image, src = tf ? fileUrl(j, tf) : (j.files || {}).input ? fileUrl(j, j.files.input) : '';
      out.push(`<div class="card confirm tex"><div class="h">Texture<small>Tripo · ${crd(tripoCost('texture', {}, j))}</small></div><div>${esc(m.text)}</div>
        <div class="texpick">${m.pic ? `<figure><img src="${fileUrl(j, m.pic)}" data-zoom alt=""><figcaption>The model</figcaption></figure>` : ''}
          <figure class="tsrc">${src ? `<img src="${src}" data-zoom alt="">` : ''}<figcaption>Texture from <b>${tf ? esc((j.texture_from || {}).label || 'another image') : 'the concept image'}</b></figcaption></figure></div>
        <div class="btns"><button class="btn pri" data-confirm="${m.id}" data-accept="1" data-kind="paid">Texture it</button><button class="btn" data-texpick="gate">Choose another image…</button>${tf ? '<button class="btn" data-texconcept="1">Back to the concept image</button>' : ''}<button class="btn" data-confirm="${m.id}">Stop</button></div></div>`);
      continue;
    }
    else if (m.role === 'confirm' && (m.action || {}).type === 'hf_image') {     // Claude's edited Higgsfield prompt
      const p = (m.action || {}).params || {};
      if (m.state !== 'pending') { out.push(`<div class="note">${m.state === 'approved' ? 'Approved' : 'Cancelled'}: ${esc(m.text)}</div>`); continue; }
      out.push(`<div class="card confirm"><div class="h">Spends Higgsfield credits${p.price != null ? `<small>≈ ${esc(p.price)} credits</small>` : ''}</div><div>${esc(m.text)}</div>
        <details class="tprompt" open><summary>The new prompt</summary><p>${esc(p.prompt || '')}</p></details>
        <div class="det">Same model, settings and reference images as the source image. The image is kept in input/source.</div>
        <div class="btns"><button class="btn pri" data-confirm="${m.id}" data-accept="1" data-kind="hf">Approve</button><button class="btn" data-confirm="${m.id}">Cancel</button></div></div>`);
    }
    else if (m.role === 'hfimage') {                     // an image made from an edited Higgsfield prompt
      out.push(`<div class="card hfimg"><div class="h">${esc(m.text)}</div><div class="rrow"><img src="${fileUrl(j, m.image)}" data-zoom alt=""></div>
        ${m.prompt ? `<details class="tprompt"><summary>Its prompt</summary><p>${esc(m.prompt)}</p></details>` : ''}
        <div class="btns"><button class="btn" data-hfuse="revise" data-f="${esc(m.image)}" title="This object's model is made again from this image (a paid Tripo job; a card asks first)">Remake this object</button><button class="btn" data-hfuse="new" data-f="${esc(m.image)}" title="A new object of its own from this image (a paid Tripo job; a card asks first)">New object…</button></div></div>`);
    }
    else if (m.role === 'confirm' && /^char_/.test((m.action || {}).type || '')) {     // a character's next step
      const a = m.action, p = a.params || {}, hf = (a.type === 'char_videos' && p.source === 'higgsfield') || a.type === 'char_fur_images', tp = a.type === 'char_fur_newbody' || a.type === 'char_fur_paint';
      if (m.state !== 'pending') { out.push(`<div class="note">${m.state === 'approved' ? 'Approved' : 'Skipped'}: ${esc(m.text)}</div>`); continue; }
      const head = hf ? `Spends Higgsfield credits${p.price != null ? `<small>≈ ${esc(p.price)} ${a.type === 'char_fur_images' ? 'an image' : 'a video'}</small>` : ''}`
        : tp ? `Spends Tripo credits${p.price ? `<small>${crd(p.price)}</small>` : ''}`
        : {char_clips: 'Next: the clips<small>free</small>', char_videos: 'Next: reference videos<small>free · ComfyUI</small>', char_unity: 'Next: Unity<small>free</small>',
           char_fur_groom: 'Next: phone LODs<small>free</small>', char_fur_lods: 'Next: the clips with fur<small>free</small>'}[a.type] || 'Next step';
      out.push(`<div class="card confirm"><div class="h">${head}</div><div>${esc(m.text)}</div>
        <div class="btns"><button class="btn pri" data-confirm="${m.id}" data-accept="1" data-kind="${hf ? 'charhf' : tp ? 'paid' : 'char'}">Go on</button><button class="btn" data-confirm="${m.id}">Skip</button>${a.type !== 'char_clips' ? '<button class="btn" data-act="chartab">Character tab</button>' : '<button class="btn" data-act="chartab">See the rig</button>'}</div></div>`);
      continue;
    }
    else if (m.role === 'confirm') {
      const a = m.action || {}, p = a.params || {}, isPrism = a.type === 'publish_prism';
      const det = isPrism ? [(p.project || '').split(/[\\/]/).slice(-3, -2)[0], p.asset_path, p.product].filter(Boolean).map(esc).join(' · ')
                          : [p.texture_prompt ? '“' + esc(p.texture_prompt) + '”' : '', p.texture_quality === 'detailed' ? '4K texture' : '',
                             p.highFaces ? (p.highFaces / 1000) + 'k faces' : ''].filter(Boolean).join(' · ');
      if (m.state !== 'pending') {     // answered: one line is enough
        out.push(`<div class="note">${m.state === 'approved' ? 'Approved' : 'Cancelled'}: ${esc(m.text)}</div>`);
        continue;
      }
      out.push(`<div class="card confirm"><div class="h">${isPrism ? 'Send to Prism?' : 'Spends ' + (j.provider === 'hunyuan' ? 'Hunyuan' : 'Tripo') + ' credits' + (j.provider === 'hunyuan' ? '' : (x => x ? '<small>' + crd(x) + '</small>' : '')(tripoCost(a.type, p, j)))}</div><div>${esc(m.text)}</div>${det ? `<div class="det">${det}</div>` : ''}${m.pic ? `<div class="rrow wide"><img src="${fileUrl(j, m.pic)}" data-zoom alt=""></div>` : ''}${m.image ? `<div class="rrow"><img src="${fileUrl(j, m.image)}" data-zoom alt=""><span class="det">${a.type === 'new_object' ? 'a new object of its own, from this picture' : 'the new model is made from this picture; the current one stays in the History'}</span></div>` : ''}
        <div class="btns"><button class="btn pri" data-confirm="${m.id}" data-accept="1" data-kind="${isPrism ? 'prism' : 'paid'}">Approve</button><button class="btn" data-confirm="${m.id}">Cancel</button></div></div>`);
    }
  }
  return out.join('');
}
function renderTail(j) {
  const out = [];
  const cb = isChar(j) && (j.character || {}).busy;
  if (isChar(j) && (running(j) || j.status === 'queued' || cb)) {       // a character: its own steps (Character tab)
    const c = j.character || {}, st = CHAR_STEPS.map(([k, l]) => [charStepState(j, c, k), l]);
    out.push(`<div class="card prog"><div class="h">${j.status === 'queued' ? 'Queued' : 'Running'}</div><div class="bar">${st.map(([s]) => `<span class="${s === 'ok' ? 'done' : s === 'run' ? 'now' : ''}"></span>`).join('')}</div>
      <div class="lbl">${st.map(([, l]) => `<span>${l}</span>`).join('')}</div><div class="step">${esc(cb || j.step || '')}</div>
      <div class="btns">${cb ? '<button class="btn" data-char-stop>Stop</button>' : '<button class="btn" data-act="cancel">Cancel</button>'}</div></div>`);
  } else if (running(j) && /^Prism/.test(j.step || '')) {
    out.push(`<div class="card prog"><div class="h">Sending to Prism</div><div class="bar"><span class="now"></span></div><div class="step">${esc(j.step)}</div></div>`);
  } else if (running(j) || j.status === 'queued') {
    const idx = stepIndex(j), first = j.mode === 'files' ? 1 : 0;
    const bars = STEPS.map((n, i) => `<span class="${i < first || i < idx ? 'done' : i === idx ? 'now' : ''}"></span>`).join('');
    out.push(`<div class="card prog"><div class="h">${j.status === 'queued' ? 'Queued' : 'Running'}</div><div class="bar">${bars}</div>
      <div class="lbl">${STEPS.map(n => `<span>${n}</span>`).join('')}</div><div class="step">${esc(j.step || '')}</div>
      <div class="btns"><button class="btn" data-act="cancel">Cancel</button></div></div>`);
  } else if (j.status === 'failed') {
    out.push(`<div class="card fail"><div class="h">A step failed</div><div class="msgtxt">${esc(j.error || '')}</div>
      <div class="btns"><button class="btn pri" data-act="resume">Continue where it stopped</button></div></div>`);
  } else if (j.status === 'canceled') {
    out.push(`<div class="note">Cancelled. <button class="link" data-act="resume">Continue where it stopped</button></div>`);
  }
  const bth = j.chat_busy_th || 'main', here = bth === activeTh(j);
  if (here) out.push(traceHtml(j.chat_trace, j.chat_thinking));
  else if (j.chat_thinking) out.push(`<div class="note">Claude is replying in <b>${esc(((j.threads || []).find(t => t.id === bth) || {}).title || 'Main')}</b>…</div>`);
  return out.join('');
}
function renderTabs(j) {
  const ts = j.threads || [{id: 'main', title: 'Main'}], th = activeTh(j), bth = j.chat_busy ? (j.chat_busy_th || 'main') : null;
  const h = ts.map(t => `<button type="button" class="ctab${t.id === th ? ' on' : ''}" data-cth="${esc(t.id)}" title="${t.id === 'main' ? 'The first conversation of this object' : 'Double-click to rename'}">${bth === t.id ? '<i class="dot run"></i>' : ''}${esc(t.title)}${REMOTE && t.id !== 'main' && t.id === th ? `<span class="ren" data-cthren="${esc(t.id)}" title="Rename">✎</span>` : ''}${t.id !== 'main' ? `<span class="x" data-cthdel="${esc(t.id)}" title="Delete this conversation">×</span>` : ''}</button>`).join('')
    + `<button type="button" class="ctab add" data-cthnew title="A new conversation for this object, with its own memory (it still knows the others)">+</button>`;
  if (keys.tabs !== h) { $('ctabs').innerHTML = h; keys.tabs = h; }
  $('ctabs').hidden = false;
}
function setTh(j, th) {
  drafts[draftKey(j.id)] = $('ta').value;
  CTH[j.id] = th; try { localStorage.setItem('mp.cth', JSON.stringify(CTH)); } catch (e) { /* no storage */ }
  $('ta').value = drafts[draftKey(j.id)] || ''; autosize();
  keys.msgs = keys.tail = keys.sugs = keys.tabs = null; stick = true; renderChat();
}
$('ctabs').addEventListener('click', async e => {
  const j = current(); if (!j) return;
  const ren = e.target.closest('[data-cthren]');
  if (ren) {
    const t = (j.threads || []).find(x => x.id === ren.dataset.cthren);
    const title = await uiPrompt('New name of the conversation', t ? t.title : '', '', 'Rename');
    if (title) { try { await api(`/api/jobs/${j.id}/threads`, {action: 'rename', id: ren.dataset.cthren, title}); await refresh(); } catch (err) { alert(err.message); } }
    return;
  }
  const del = e.target.closest('[data-cthdel]');
  if (del) {
    const t = (j.threads || []).find(x => x.id === del.dataset.cthdel);
    if (!await uiConfirm(`Delete the conversation "${t ? t.title : ''}"?\n\nIts messages and Claude's memory of it are removed. The object, its results and the other conversations stay.`, 'Delete')) return;
    try { await api(`/api/jobs/${j.id}/threads`, {action: 'delete', id: del.dataset.cthdel}); if (activeTh(j) === del.dataset.cthdel) setTh(j, 'main'); await refresh(); } catch (err) { alert(err.message); }
    return;
  }
  if (e.target.closest('[data-cthnew]')) {
    const title = await uiPrompt('Name of the new conversation (e.g. Glass, Material, Rig)', '', 'Conversation', 'Create');
    if (title === null) return;
    try { const r = await api(`/api/jobs/${j.id}/threads`, {action: 'add', title}); await refresh(); setTh(current(), r.id); $('ta').focus(); } catch (err) { alert(err.message); }
    return;
  }
  const b = e.target.closest('[data-cth]'); if (b) setTh(j, b.dataset.cth);
});
$('ctabs').addEventListener('dblclick', async e => {
  const j = current(), b = e.target.closest('[data-cth]'); if (!j || !b || b.dataset.cth === 'main') return;
  const t = (j.threads || []).find(x => x.id === b.dataset.cth);
  const title = await uiPrompt('New name of the conversation', t ? t.title : '', '', 'Rename');
  if (!title) return;
  try { await api(`/api/jobs/${j.id}/threads`, {action: 'rename', id: b.dataset.cth, title}); await refresh(); } catch (err) { alert(err.message); }
});
function renderHead(j) {
  const f = j.files || {}, canRerun = !running(j) && j.status !== 'queued';
  // only what applies right now: no greyed-out rows
  const items = ['<button data-act="open">Open folder</button>'];
  if (canRerun && !j.away) items.push('<button data-act="rename" title="Rename this object, its folder and its files">Rename…</button>');
  if (canRerun && f.maps && PRISM) items.push(`<button data-act="export"${j.export_busy ? ' disabled' : ''}>${j.export_busy ? 'Exporting…' : 'Export to a folder…'}</button>`);
  if (j.export && j.export.folder) items.push('<button data-act="reveal">Open the last export</button>');
  if (canRerun && !j.away && !isChar(j) && (f.glb || f.maps)) items.push(`<button data-act="candidates"${j.cand_busy ? ' disabled' : ''}>${j.cand_busy ? 'Making candidates…' : 'Low-poly candidates…'}</button>`);
  if (canRerun && !j.away && f.maps) items.push('<button data-act="variants" title="New objects from this one, each with another material (clean, worn, a saved look…); no credits">Variations…</button>');
  if (isChar(j)) items.push('<button data-act="chartab">Character steps…</button>');      // a character's rig is in its tab
  else if (canRerun && !j.away && (f.glb || f.maps)) items.push(`<button data-act="rig"${j.chat_busy ? ' disabled' : ''}>${j.rig ? 'Rig again…' : 'Rig…'}</button>`);
  if (j.away && j.taking) items.push('<button disabled>Bringing it here…</button>');
  else if (j.away && j.asked_me) items.push(`<button data-act="takestop" title="It is asked to hand this object over as soon as MenaProp is open there">Asked ${esc(j.home)}: take it back</button>`);
  else if (j.away) items.push(`<button data-act="takeover"${j.asked || j.busy_on ? ' disabled' : ''}>${j.asked ? 'Asked: waiting for ' + esc(j.home) : 'Work on it here…'}</button>`);
  if (canRerun && !isChar(j) && (Object.keys(j.tripo || {}).length || j.hunyuan || j.mode === 'files')) items.push('<button data-act="rerun">Run again without credits</button>');
  if (canRerun && !j.away && !isChar(j) && j.mode === 'tripo' && (j.provider || 'tripo') === 'tripo' && (j.tripo || {}).hd_model_id)
    items.push(`<button data-act="texpick" title="Pick an image (the source image's references, any Higgsfield image, a file); a card then asks before the paid Tripo job">Texture from another image…</button>`);
  if (j.higgsfield && !j.away) items.push('<button data-act="hfsource" title="The Higgsfield image this object was made from: its prompt and references, kept in the folder; edit the prompt and make the image again">Higgsfield prompt…</button>');
  if (j.status === 'failed' || j.status === 'canceled') items.push('<button data-act="resume">Continue where it stopped</button>');
  if (running(j) || j.status === 'queued') items.push('<button data-act="cancel">Cancel</button>');
  const ap = jobAsset(j), arch = ARCH.has(ap);
  items.push(`<button data-act="${arch ? 'unarchive' : 'archive'}" title="${arch ? 'Back in the list and in Prism' : 'Hidden here and in Prism (Prism’s Omit); nothing is deleted. The Archived filter shows it.'}">${arch ? 'Take out of the archive' : 'Archive'}</button>`);
  if (!running(j)) items.push('<button data-act="delete" title="Only from this computer’s list: its files, Prism and Unity stay">Remove from list</button>');
  if (!running(j)) items.push('<button class="danger" data-act="deleteall" title="Prism, Unity and the app; asks for its name first">Delete everywhere…</button>');
  return `${f.input ? `<img src="${fileUrl(j, f.input)}" alt="">` : ''}
    <div><div class="n">${esc(j.name)}${arch ? ' <span class="archtag" title="Hidden in the list and in Prism">Archived</span>' : ''}</div><div class="s">${esc(statusText(j))}${j.busy_on ? ` · in use on ${esc(j.busy_on.who)} (${esc(j.busy_on.what)})` : j.taking ? ` · bringing it here, ${sizeText(j.taking.done)} of ${sizeText(j.taking.total)} <button class="link" data-act="takestop"${j.taking.stop ? ' disabled' : ''}>${j.taking.stop ? 'Stopping…' : 'Stop'}</button>` : j.away ? ` · working files on ${esc(j.home)}${j.asked ? ' · asked to bring them here' : ''}` : j.asked ? ` · ${esc(j.asked)} asked for it` : ''}${backupText(j)}</div></div>
    <span class="sp"></span>
    ${cloudIcon(j, true)}
    ${f.glb || REMOTE ? '<button class="hbtn only-narrow" data-act="view3d">3D</button>' : ''}
    ${canRerun && f.maps ? `<button class="hbtn star${j.final ? ' on' : ''}" data-act="final" title="${j.final ? 'Final: approved. Click to take the mark off (its files stay).' : 'Mark as final: approved; its files are copied to the _final folder'}"><svg class="i" viewBox="0 0 24 24"><path d="M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.123 2.123 0 0 0 1.595 1.16l5.166.756a.53.53 0 0 1 .294.904l-3.736 3.638a2.123 2.123 0 0 0-.611 1.878l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.122 2.122 0 0 0-1.973 0L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.122 2.122 0 0 0-.611-1.879L2.16 9.795a.53.53 0 0 1 .294-.906l5.165-.755a2.122 2.122 0 0 0 1.597-1.16z"/></svg></button>` : ''}
    ${canRerun && f.maps ? (PRISM ? '<button class="hbtn" data-act="prismform">Send to Prism</button>'
      : `<button class="hbtn cta2" data-act="export"${j.export_busy ? ' disabled' : ''}>${j.export_busy ? 'Exporting…' : 'Export'}</button>`) : ''}
    <div class="menu" id="menu"><button class="hbtn" data-act="menu" title="More">⋯</button><div class="pop">${items.join('')}</div></div>`;
}
function suggestions(j) {
  if (activeTh(j) !== 'main' || (j.chat || []).some(m => m.role === 'user')) return [];
  if (j.status !== 'done') return [];
  return ['How does it look? Anything missing?', 'Reduce the oxide a little', 'Make the metal shinier', 'Fewer polygons: 3000 faces'];
}
// Sharing: objects and chats on the project drive, so they follow to other computers (app/shared.py)
function shareDraw(sh) {
  const sw = $('shareSw');
  if (document.activeElement !== sw) sw.checked = !!sh.wanted;
  $('shareInfo').textContent = !sh.wanted ? 'Off: objects and chats stay on this computer'
    : sh.error ? sh.error : sh.on ? `${sh.count} object${sh.count === 1 ? '' : 's'} on the drive · this computer: ${sh.me}` : 'Starting…';
  $('shareInfo').classList.toggle('bad', !!(sh.wanted && sh.error));
}
$('shareSw').onchange = async () => {
  const on = $('shareSw').checked;
  if (on && !await uiConfirm('Share objects on the project drive?\n\nEvery object, its whole chat and its small results (pictures, low-poly, maps) are copied next to the Prism project. Everyone who can open that drive can read them. Sign-ins and keys never leave this computer.', 'Share')) { $('shareSw').checked = false; return; }
  try { shareDraw(await api('/api/share', {on})); } catch (err) { $('shareSw').checked = !on; alert(err.message); }
};
// Export: the Unity FBX and its three maps into a folder the user picks (the way out for people without Prism)
let PRISM = true, EXPORT_FOLDER = '', ZBRUSH = false, NOMAD = null;
async function exportTo(j) {
  let folder;
  try { const a = window.pywebview && window.pywebview.api; if (a && a.pick_folder) folder = await a.pick_folder(); } catch (e) { /* typing the path still works */ }
  if (folder === undefined) folder = await uiPrompt('Export into which folder? A folder named after the object is made inside it.', EXPORT_FOLDER || '');
  if (!folder) return;
  try { await api(`/api/jobs/${j.id}/export`, {folder}); stick = true; refresh(); } catch (err) { alert(err.message); }
}
// ---------------- master chat: sees every object; the object chats answer as its agents
function renderMaster() {
  $('newv').hidden = true; $('chead').hidden = $('thread').hidden = $('composer').hidden = false; $('ctabs').hidden = true;
  const chat = MASTER.chat || [];
  const hk = `<span class="ph mst" style="width:38px;height:38px;border-radius:8px"><svg class="i" viewBox="0 0 24 24"><path d="M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83z"/><path d="M2 12a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 12"/><path d="M2 17a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 17"/></svg></span>
    <div><div class="n">All objects</div><div class="s">${JOBS.length} object${JOBS.length === 1 ? '' : 's'}${MASTER.thinking ? ' · Claude ' + esc(MASTER.thinking) + '…' : ''}</div></div>
    <span class="sp"></span>${chat.length ? '<button class="hbtn" data-act="masterclear">Clear</button>' : ''}`;
  if (keys.head !== hk) { $('chead').innerHTML = hk; keys.head = hk; }
  const mk = 'master|' + chat.length + '|' + chat.map(m => (m.state || '') + (m.text || '').length).join(',');
  if (keys.msgs !== mk) {
    $('msgs').innerHTML = chat.map(m => {
      if (m.role === 'user') return `<div class="m user"><div class="bub">${esc(m.text)}</div></div>`;
      if (m.role === 'assistant') return `<div class="m assistant"><span class="who">Claude</span>${toolsHtml(m.tools)}<div class="bub">${md(m.text)}</div></div>`;
      if (m.role === 'agent') {
        const j = JOBS.find(x => x.id === m.job), f = (j && j.files) || {};
        const tail = m.state === 'working' ? '<span class="typing">replying…</span>'
          : `<div class="ans">${md(m.text)}</div>${m.needs_confirm ? `<div class="btns"><button class="btn pri" data-open="${m.job}">Waiting for approval: open the object</button></div>` : ''}`;
        return `<div class="agent"><div class="ah">${j && f.input ? `<img src="${fileUrl(j, f.input)}" alt="">` : ''}<b>${esc(m.name)}</b>${m.conversation && m.conversation !== 'Main' ? `<small style="color:var(--muted)"> · ${esc(m.conversation)}</small>` : ''}<span class="sp" style="flex:1"></span><button class="link" data-open="${m.job}">Open</button></div>
          <div class="ask">${esc(m.asked)}</div>${tail}</div>`;
      }
      return `<div class="note">${md(m.text)}</div>`;
    }).join('') || '<div class="empty">Ask about all objects, or give all of them a task at once.</div>';
    keys.msgs = mk;
  }
  const tk = traceHtml(MASTER.trace, MASTER.thinking);
  if (keys.tail !== tk) { $('tail').innerHTML = tk; keys.tail = tk; }
  const sg = chat.length || !JOBS.length ? '' : ['Compare the objects: which one is better?', 'Reduce the oxide a little on all of them', 'Which objects have not gone to Prism?']
    .map(s => `<button type="button" data-sug="${esc(s)}">${esc(s)}</button>`).join('');
  if (keys.sugs !== sg) { $('sugs').innerHTML = sg; keys.sugs = sg; }
  composerState(MASTER, MASTER.busy);
  if (stick) $('thread').scrollTop = $('thread').scrollHeight;
}
function renderChat() {
  $('assetv').hidden = true;
  if (sel && sel.startsWith('asset:')) return renderAsset();
  if (sel && sel.startsWith('cmp:')) return renderCompare();
  if (sel === 'master') return renderMaster();
  const j = current(), isNew = sel === 'new' || !j;
  $('newv').hidden = !isNew; $('chead').hidden = $('thread').hidden = $('composer').hidden = isNew;
  if (isNew || (sel || '').startsWith('asset:') || (sel || '').startsWith('cmp:')) $('ctabs').hidden = true;
  // only once the state has arrived: the library can render first, and an empty JOBS then is not "no objects"
  if (isNew) { if (sel !== 'new' && !JOBS.length && loaded) sel = 'new'; return; }
  const th = $('thread');
  const hk = renderHead(j);
  if (keys.head !== hk) { $('chead').innerHTML = hk; keys.head = hk; }
  const chat = j.chat || [], cth = activeTh(j);
  renderTabs(j);
  const mk = j.id + '|' + cth + '|' + chat.length + '|' + chat.map(m => m.state || '').join('') + '|' + j.finished + '|' + j.status + '|' + Math.floor(Date.now() / 60000);
  if (keys.msgs !== mk) { $('msgs').innerHTML = renderMsgs(j); keys.msgs = mk; }
  const tk = renderTail(j);
  if (keys.tail !== tk) { $('tail').innerHTML = tk; keys.tail = tk; }
  const sg = suggestions(j).map(s => `<button type="button" data-sug="${esc(s)}">${esc(s)}</button>`).join('');
  if (keys.sugs !== sg) { $('sugs').innerHTML = sg; keys.sugs = sg; }
  composerState(j, j.chat_busy);
  if (stick) th.scrollTop = th.scrollHeight;
}
$('thread').addEventListener('scroll', () => { const t = $('thread'); stick = t.scrollTop + t.clientHeight >= t.scrollHeight - 30; });
$('thread').addEventListener('load', () => { if (stick) $('thread').scrollTop = $('thread').scrollHeight; }, true);

// ---------------- Claude Code controls under the message box: model, effort, plan mode, stop, slash commands
let CLAUDE = {slash_commands: [], models: ['sonnet', 'opus', 'haiku', 'fable', 'opusplan', 'default'], model_labels: {opusplan: 'Opus plan', default: 'Default'}, efforts: ['low', 'medium', 'high', 'xhigh', 'max']};
const APP_CMDS = [['bug', 'Add a bug to App notes'], ['idea', 'Add an idea to App notes'], ['note', 'Add a note to App notes'],
                  ['clear', 'Clear the chat; Claude starts fresh'], ['model', 'Change the model'], ['effort', 'Change the thinking effort'],
                  ['plan', 'Turn plan mode on/off'], ['usage', 'Usage of this chat'], ['compact', 'Summarise the conversation to free space'],
                  ['context', 'Show context usage'], ['help', 'Commands']];
const holder = () => sel === 'master' ? MASTER : current();
const chatUrl = what => sel === 'master' ? `/api/master/${what}` : `/api/jobs/${sel}/${what}`;
let busyNow = false;
function composerState(h, busy) {
  busyNow = !!busy;
  const s = $('send');
  s.textContent = busy ? '■' : '↑'; s.title = busy ? 'Stop' : 'Send (Enter)'; s.classList.toggle('stop', !!busy); s.disabled = false;
  $('ta').placeholder = busy ? 'Claude is replying…' : 'Write a message · / for commands';
  const mk = CLAUDE.models.join() + CLAUDE.efforts.join();
  if (keys.copts !== mk) {
    const lab = CLAUDE.model_labels || {};
    $('cModel').innerHTML = CLAUDE.models.map(m => `<option value="${m}">${esc(lab[m] || m[0].toUpperCase() + m.slice(1))}</option>`).join('');
    $('cEffort').innerHTML = '<option value="">Effort: auto</option>' + CLAUDE.efforts.map(e => `<option value="${e}">Effort: ${e}</option>`).join('');
    keys.copts = mk;
  }
  const model = h.chat_model || 'sonnet';
  if (![...$('cModel').options].some(o => o.value === model)) $('cModel').add(new Option(model, model));
  if (document.activeElement !== $('cModel')) $('cModel').value = model;
  if (document.activeElement !== $('cEffort')) $('cEffort').value = h.chat_effort || '';
  $('cPlan').classList.toggle('on', h.chat_mode === 'plan');
  const api = h.chat_billing === 'api';
  $('cApi').textContent = api ? 'API credits' : 'Max plan';
  $('cApi').classList.toggle('api', api);
  $('cApi').classList.toggle('nokey', api && !API_KEY_SET);
  // how big this conversation is now: every message re-reads all of it (server.py ctx_check)
  const ctx = h === MASTER ? h.chat_ctx : ((h.threads || []).find(t => t.id === activeTh(h)) || {}).ctx;
  const big = ctx && ctx >= CTX_WARN;
  $('cInfo').textContent = ctx ? `${Math.round(ctx / 1000)}k tokens` : '';
  $('cInfo').title = ctx ? `This conversation is about ${Math.round(ctx / 1000)}k tokens; every message re-reads all of it.${big ? ' /compact shrinks it to a summary, /clear starts fresh.' : ''}` : '';
  $('cInfo').classList.toggle('big', !!big);
}
async function chatSet(body) { try { await api(chatUrl('chatset'), body); refresh(); } catch (err) { alert(err.message); } }
$('cModel').onchange = () => chatSet({model: $('cModel').value});
$('cEffort').onchange = () => chatSet({effort: $('cEffort').value});
$('cPlan').onclick = () => chatSet({mode: $('cPlan').classList.contains('on') ? '' : 'plan'});
$('cApi').onclick = async () => {
  if ($('cApi').classList.contains('api')) return chatSet({billing: ''});
  if (!API_KEY_SET) { alert('No API key is saved yet.\n\nAdd it in the settings menu, Claude and local model…, then switch this chat to API credits.'); return; }
  if (await uiConfirm('Use API credits in this chat?\n\nOnly this chat spends API credits (paid per message); the other chats stay on the Max plan.', 'Use API credits')) chatSet({billing: 'api'});
};

let slashIdx = 0;
function slashItems() {
  const v = $('ta').value;
  if (!/^\/[\w:-]*$/.test(v)) return [];
  const q = v.slice(1).toLowerCase(), seen = new Set(), out = [];
  for (const [c, d] of APP_CMDS) { seen.add(c); if (c.startsWith(q)) out.push([c, d]); }
  for (const c of CLAUDE.slash_commands || []) if (!seen.has(c) && c.toLowerCase().includes(q)) { seen.add(c); out.push([c, '']); }
  return out.slice(0, 40);
}
function renderSlash() {
  const items = slashItems(), box = $('slash');
  box.hidden = !items.length;
  if (!items.length) return;
  slashIdx = Math.min(slashIdx, items.length - 1);
  box.innerHTML = items.map(([c, d], i) => `<button type="button" class="${i === slashIdx ? 'on' : ''}" data-cmd="${esc(c)}"><b>/${esc(c)}</b><span>${esc(d)}</span></button>`).join('');
  const on = box.querySelector('.on'); if (on) on.scrollIntoView({block: 'nearest'});
}
function pickSlash(c) { $('ta').value = '/' + c + ' '; $('slash').hidden = true; autosize(); $('ta').focus(); }
$('slash').addEventListener('mousedown', e => { const b = e.target.closest('[data-cmd]'); if (b) { e.preventDefault(); pickSlash(b.dataset.cmd); } });
$('ta').addEventListener('input', () => { slashIdx = 0; renderSlash(); });
$('ta').addEventListener('blur', () => setTimeout(() => { $('slash').hidden = true; }, 150));
$('ta').addEventListener('keydown', e => {
  if ($('slash').hidden) return;
  const items = slashItems(); if (!items.length) return;
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); slashIdx = (slashIdx + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length; renderSlash(); }
  else if (e.key === 'Tab' || (e.key === 'Enter' && $('ta').value.slice(1) !== items[slashIdx][0])) { e.preventDefault(); e.stopImmediatePropagation(); pickSlash(items[slashIdx][0]); }
  else if (e.key === 'Escape') { e.stopPropagation(); $('slash').hidden = true; }
});

function autosize() { const t = $('ta'); t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight, 180) + 'px'; }
$('ta').addEventListener('input', autosize);
$('ta').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); $('form').requestSubmit(); } });
$('form').addEventListener('submit', async e => {
  e.preventDefault();
  $('slash').hidden = true;
  if (busyNow) { try { await api(chatUrl('chatstop'), {}); } catch (err) { alert(err.message); } return; }
  // /bug, /idea, /note add to App notes directly instead of messaging Claude
  const noteMatch = $('ta').value.trim().match(/^\/(bug|idea|note)(?:\s+([\s\S]*))?$/i);
  if (noteMatch) {
    const kind = noteMatch[1].toLowerCase(), body = (noteMatch[2] || '').trim();
    if (!body) { $('ta').focus(); return; }
    const j = sel === 'master' ? null : current();
    const text = j ? `${body} (from ${j.name})` : body;
    $('send').disabled = true;
    try {
      await noteAct('app', {action: 'add', text, kind});
      $('ta').value = '';
      if (sel === 'master') drafts.master = ''; else if (j) drafts[draftKey(j.id)] = '';
      autosize();
      toast(`<span>Added to App notes (${KIND[kind]})</span>`, 3000);
    } catch (err) { alert(err.message); }
    finally { $('send').disabled = false; $('ta').focus(); }
    return;
  }
  if (sel === 'master') {
    const text = $('ta').value.trim(); if (!text) return;
    $('send').disabled = true;
    try { await api('/api/master/chat', {text}); $('ta').value = ''; drafts.master = ''; autosize(); stick = true; refresh(); }
    catch (err) { alert(err.message); $('send').disabled = false; }
    return;
  }
  const j = current(), text = $('ta').value.trim();
  if (!j || (!text && !ATT)) return;
  $('send').disabled = true;
  try {
    await api(`/api/jobs/${j.id}/chat`, Object.assign({text, thread: activeTh(j)}, ATT ? {image: ATT.data} : {}));
    $('ta').value = ''; drafts[draftKey(j.id)] = ''; attSet(null); autosize(); stick = true; refresh();
  } catch (err) { alert(err.message); $('send').disabled = false; }
});
// a picture with the message (the paperclip, Ctrl+V, or dropped on the chat): the object's Claude sees it, and can
// make a new model from it (a revision, or a new object as a variation; both paid, after your OK)

function attSet(a) {
  ATT = a;
  const c = $('attChip'); c.hidden = !a;
  c.innerHTML = a ? `<img src="${a.data}" alt=""><span>${esc(a.name)}<small>sent with your message · Claude sees it</small></span><button type="button" data-attx title="Remove">×</button>` : '';
}
function attTake(file) {
  if (!file || sel === 'master' || !current()) return;
  if (!/^image\/(png|jpeg|webp)$/.test(file.type)) { alert('The picture must be PNG, JPG or WebP.'); return; }
  if (file.size > 20 * 1024 * 1024) { alert('The picture is over the 20 MB limit.'); return; }
  const rd = new FileReader();
  rd.onload = () => { attSet({data: rd.result, name: file.name || 'pasted picture'}); $('ta').focus(); };
  rd.readAsDataURL(file);
}
$('attBtn').onclick = () => $('attFile').click();
$('attFile').onchange = e => { attTake(e.target.files[0]); e.target.value = ''; };
$('attChip').addEventListener('click', e => { if (e.target.closest('[data-attx]')) attSet(null); });
$('ta').addEventListener('paste', e => {
  const it = [...(e.clipboardData || {}).items || []].find(x => x.kind === 'file' && /^image\//.test(x.type));
  if (it) { e.preventDefault(); attTake(it.getAsFile()); }
});
['dragover', 'drop'].forEach(ev => $('thread').addEventListener(ev, e => {
  if (!e.dataTransfer || ![...e.dataTransfer.types].includes('Files') || sel === 'master') return;
  e.preventDefault();
  if (ev === 'drop') attTake(e.dataTransfer.files[0]);
}));
$('sugs').addEventListener('click', e => { const b = e.target.closest('[data-sug]'); if (b) { $('ta').value = b.dataset.sug; autosize(); $('form').requestSubmit(); } });

// buttons anywhere in the conversation / header (the header sits in the title row, outside the conversation card)
const onAct = async e => {
  const z = e.target.closest('[data-zoom]');
  if (z) { $('lbImg').src = z.src; $('lb').classList.add('on'); return; }
  const o = e.target.closest('[data-open]'); if (o) { select(o.dataset.open); return; }
  if (e.target.closest('[data-act="masterclear"]')) { if (await uiConfirm('Clear the main chat? The object chats stay.')) { try { await api('/api/master/clear', {}); keys = {}; refresh(); } catch (err) { alert(err.message); } } return; }
  const j = current(); if (!j) return;
  const c = e.target.closest('button[data-confirm]');
  if (c) {
    const accept = !!c.dataset.accept;
    const cm = (j.chat || []).find(m => m.id === c.dataset.confirm) || {}, ca = cm.action || {};
    const est = j.provider === 'hunyuan' ? 0 : (ca.type === 'char_fur_newbody' || ca.type === 'char_fur_paint') ? (ca.params || {}).price || 0 : tripoCost(ca.type, ca.params, j);
    if (accept && c.dataset.kind === 'charhf') {
      if (!await uiConfirm(ca.type === 'char_fur_images'
        ? `Make the furless and the guide pictures on Higgsfield?\n\nTwo images; they spend Higgsfield credits${ca.params && ca.params.price != null ? ' (about ' + ca.params.price + ' each)' : ''}.`
        : `Make the reference videos on Higgsfield?\n\nIt spends Higgsfield credits${ca.params && ca.params.price != null ? ' (about ' + ca.params.price + ' a video)' : ''}; a video that fails is not made again by itself.`, 'Spend credits')) return;
    } else if (accept && c.dataset.kind === 'hf') {
      if (!await uiConfirm(`Make the image on Higgsfield?\n\nIt spends Higgsfield credits${ca.params && ca.params.price != null ? ' (about ' + ca.params.price + ')' : ''} and takes a minute or two.`, 'Spend credits')) return;
    } else if (accept && !['prism', 'material', 'char'].includes(c.dataset.kind) && !await uiConfirm('This job spends ' + (j.provider === 'hunyuan' ? 'Hunyuan' : 'Tripo') + ' credits' + (est ? ' (' + crd(est) + ', a reference price)' : '') + '. Approve?')) return;
    c.disabled = true;
    try { await api(`/api/jobs/${j.id}/confirm`, {msg_id: c.dataset.confirm, accept}); stick = true; refresh(); }
    catch (err) { alert(err.message); c.disabled = false; }
    return;
  }
  const hu = e.target.closest('button[data-hfuse]');
  if (hu) {                                       // an image made from an edited prompt: remake this object / a new one
    let name = '';
    if (hu.dataset.hfuse === 'new') { name = await uiPrompt('Name of the new object\n\nLetters, digits and _ only.', j.name + '_v2', 'Name', 'Continue'); if (!name) return; }
    hu.disabled = true;
    try { await api(`/api/jobs/${j.id}/hfsource`, {action: 'use', how: hu.dataset.hfuse, file: hu.dataset.f, name}); stick = true; refresh(); }
    catch (err) { alert(err.message); hu.disabled = false; }
    return;
  }
  const tp = e.target.closest('button[data-texpick]');
  if (tp) { openTexPicker(j, tp.dataset.texpick); return; }
  if (e.target.closest('button[data-texconcept]')) { texChoose({id: j.id, mode: 'gate'}, {source: 'concept'}); return; }
  const me = e.target.closest('button[data-mengine]');
  if (me) {                                       // another material instead of Claude's plan
    const k = me.dataset.mengine;
    me.disabled = true;
    try { await api(`/api/jobs/${j.id}/material`, k === 'designer' ? {reset: true} : k === 'painter' ? {engine: 'painter'} : {engine: 'auto', redecide: true}); stick = true; refresh(); }
    catch (err) { alert(err.message); me.disabled = false; }
    return;
  }
  const pk = e.target.closest('button[data-pick]');
  if (pk && !pk.disabled) {
    const pc = (j.candidates || []).find(c => c.n === +pk.dataset.pick) || {};
    if (!await uiConfirm(`Use candidate #${pk.dataset.pick}?\n\n` + (pc.file ? 'This model becomes the low-poly: it is fitted onto the HD model, then the colour, the bakes and the material are made for it.' : 'The low-poly, the bakes and the material are made again at that face count.') + ' No credits; a few minutes.', 'Use it')) return;
    try { await api(`/api/jobs/${j.id}/pick`, {n: +pk.dataset.pick}); stick = true; refresh(); } catch (err) { alert(err.message); }
    return;
  }
  const cl = e.target.closest('#chead [data-cloud]'); if (cl) { cloudShare(cl.dataset.cloud); return; }
  if (e.target.closest('[data-char-stop]')) { try { await api(`/api/jobs/${j.id}/character`, {action: 'stop'}); refresh(); } catch (err) { alert(err.message); } return; }
  const b = e.target.closest('button[data-act]'); if (!b || b.disabled) return;
  const act = b.dataset.act;
  if (act === 'menu') { $('menu').classList.toggle('on'); return; }
  $('menu') && $('menu').classList.remove('on');
  if (act === 'gallery') { showTab('img'); if (REMOTE && innerWidth <= 820) setRemoteTab('view'); else $('view').classList.add('open'); return; }
  if (act === 'rigview') { if (!RIGVIEW.has(j.id)) $('vRig').click(); return; }
  if (act === 'chartab') { showTab('char'); if (REMOTE && innerWidth <= 820) setRemoteTab('view'); else $('view').classList.add('open'); return; }
  if (act === 'rigclips') { rigClipsDialog(j); return; }
  if (act === 'takeover') {
    const req = await bringDialog(j);                  // nothing is copied before its "Bring it here"
    if (!req) return;
    try { const r = await api(`/api/jobs/${j.id}/takeover`, Object.assign({action: 'bring'}, req)); stick = true; refresh(); if (req.ask && r.note) alert(r.note); } catch (err) { alert(err.message); }
    return;
  }
  if (act === 'takestop') { b.disabled = true; try { await api(`/api/jobs/${j.id}/takeover`, {action: 'stop'}); refresh(); } catch (err) { alert(err.message); } return; }
  if (act === 'candidates') {
    const req = await candDialog(j);
    if (!req) return;
    const each = req.source === 'retopo' ? ((j.tripo || {}).high_model_id ? PRICES.remesh : PRICES.smart) : PRICES[req.source] || 0;
    if (req.paid && !await uiConfirm(`Spend Tripo credits?\n\n${req.faces.length} paid Tripo job${req.faces.length > 1 ? 's' : ''}: ${req.label}, ${req.faces.join(', ')} faces${each ? `, ${crd(each * req.faces.length)} (${each} each, a reference price)` : ''}. Each candidate is its own job; one that fails is not started again.`, 'Spend credits')) return;
    try { await api(`/api/jobs/${j.id}/candidates`, {source: req.source, faces: req.faces, files: req.files, paid: !!req.paid}); stick = true; refresh(); } catch (err) { alert(err.message); }
    return;
  }
  if (act === 'rig') {
    const v = await uiPrompt('Rig this object\n\nWhat should move, and how? For example: "the lid opens from the back edge, about 100 degrees" or "the needle spins; add a Spin clip". Leave it empty to let Claude decide from the object. Claude (Fable) plans the bones and builds them in Blender: no credits, a few minutes. The result is a second FBX in the object\'s rig folder; the normal one stays as it is.', '', 'What should move?', 'Rig it');
    if (v === null) return;
    try { await api(`/api/jobs/${j.id}/rig`, {text: v}); stick = true; refresh(); } catch (err) { alert(err.message); }
    return;
  }
  if (act === 'variants') { variantDialog(j); return; }
  if (act === 'rename') {
    const note = j.prism ? '\n\nAlready in Prism: its Prism asset and product names stay as they are so Unity links do not break.' : '';
    const v = await uiPrompt(`Rename "${j.name}"\n\nLetters, digits and _ only (60 at most). Its folder and files are renamed too.${note}`, j.name, 'New name', 'Rename');
    if (v === null) return;
    const name = v.trim();
    if (!name || name === j.name) return;
    if (!/^[A-Za-z0-9_]{1,60}$/.test(name)) { alert('The asset name can only have letters, digits and _ (60 at most).'); return; }
    try { await api(`/api/jobs/${j.id}/rename`, {name}); keys = {}; await refresh(); } catch (err) { alert(err.message); }
    return;
  }
  if (act === 'hfsource') { hfSourceDialog(j); return; }
  if (act === 'final') { try { await api(`/api/jobs/${j.id}/final`, {on: !j.final}); refresh(); } catch (err) { alert(err.message); } return; }
  if (act === 'export') { exportTo(j); return; }
  if (act === 'reveal') { try { await api(`/api/jobs/${j.id}/reveal`, {}); } catch (err) { alert(err.message); } return; }
  if (act === 'prismform') { openPrism(j); return; }
  if (act === 'prismclose') { $('prismBox').innerHTML = ''; return; }
  if (act === 'prismsend') { sendPrism(j, b); return; }
  if (act === 'prismreload') { loadPrismProjects(true); return; }
  if (act === 'view3d') {
    if (REMOTE && innerWidth < 1100) { $('view').classList.add('open'); window.dispatchEvent(new Event('resize')); return; }
    if (window.viewer) window.viewer.full(true);
    return;
  }
  if (act === 'texpick') { openTexPicker(j, 'retexture'); return; }
  if (act === 'archive' || act === 'unarchive') { archivePaths([jobAsset(j)], act === 'archive'); return; }
  if (act === 'deleteall') { deleteAsset(jobAsset(j)); return; }
  if (act === 'cancel' && !await uiConfirm('Cancel the job? Tripo tasks that already started may keep running on Tripo.')) return;
  if (act === 'resume' && !await uiConfirm('Continue the job where it stopped? Finished Tripo tasks are not charged again; unfinished ones may start again.')) return;
  if (act === 'delete' && !await uiConfirm(`Remove "${j.name}" from this computer's list? Its files stay in its folder; Prism and Unity are not touched. (To delete it everywhere use "Delete everywhere…".)`, 'Remove')) return;
  b.disabled = true;
  try { await api(`/api/jobs/${j.id}/${act}`, {}); if (act === 'delete') select(null); stick = true; refresh(); }
  catch (err) { alert(err.message); b.disabled = false; }
};
document.querySelector('.chat').addEventListener('click', onAct);
document.querySelector('.titlerow').addEventListener('click', onAct);
// ---------------- Prism Pipeline: publish the finished prop as a product version
async function loadPrismProjects(force) {
  const sel = $('pProject'); if (!sel) return;
  sel.innerHTML = '<option>Reading Prism projects…</option>'; sel.disabled = true;
  try {
    const d = await api('/api/prism-projects', {force: !!force});
    const j = current(), want = (j && j.prism_defaults && j.prism_defaults.project) || d.selected;
    if (!d.available) { sel.innerHTML = '<option value="">Prism not found</option>'; return; }
    sel.innerHTML = d.projects.map(p => `<option value="${esc(p.config)}" ${p.config === want ? 'selected' : ''} ${p.reachable ? '' : 'disabled'}>${esc(p.name)}${p.reachable ? '' : ' (drive not connected)'}${p.config === d.current ? ' · open in Prism' : ''}</option>`).join('')
      || '<option value="">No projects in Prism</option>';
    sel.disabled = false;
  } catch (e) { sel.innerHTML = `<option value="">${esc(e.message)}</option>`; }
}
function openPrism(j) {
  const d = j.prism_defaults || {}, last = j.prism;
  $('prismBox').innerHTML = `<div class="card"><div class="h">Send to Prism</div>
    <div class="stats" style="margin:0 0 4px">Writes a new product version to the team's Prism project: a Unity FBX with the textures embedded + the Unity maps. Unity imports it with its Prism tools.</div>
    <label class="f">Prism project<span style="display:flex;gap:6px"><select id="pProject" style="flex:1"></select><button class="btn" type="button" data-act="prismreload" title="Reload">↻</button></span></label>
    <div class="row3" style="grid-template-columns:1fr 1fr">
      <label class="f">Asset path<input id="pAsset" value="${esc(d.asset_path)}" autocomplete="off"></label>
      <label class="f">Product<input id="pProduct" value="${esc(d.product)}" autocomplete="off"></label>
    </div>
    <label class="f">Version note<input id="pComment" placeholder="e.g. first version, less oxide" autocomplete="off"></label>
    <label class="f" style="flex-direction:row;align-items:center;gap:8px;color:var(--ink);font-size:13.5px"><input type="checkbox" id="pLods" style="width:auto" ${localStorage.getItem('mp.lods') === '1' ? 'checked' : ''}> LODs and collider (LOD0–2 + convex collision mesh)</label>
    ${j.rig && j.rig.fbx ? `<label class="f" style="flex-direction:row;align-items:center;gap:8px;color:var(--ink);font-size:13.5px" title="The FBX from Rig…: armature, skin and animation clips; in Unity: Rig tab, Animation Type Generic"><input type="checkbox" id="pRigged" style="width:auto"> Rigged, with its clips (${(j.rig.bones || []).length} bones${(j.rig.clips || []).length ? ', ' + j.rig.clips.map(esc).join(', ') : ''}; no LODs)</label>` : ''}
    ${last ? `<div class="stats">Last publish: <b>${esc(last.project_name)}</b> · ${esc(last.asset_path)} · ${esc(last.product)} <b>${esc(last.version)}</b></div>` : ''}
    <div class="btns"><button class="btn pri" data-act="prismsend">Send</button><button class="btn" data-act="prismclose">Cancel</button></div>
    <p class="err" id="pErr" style="text-align:left"></p></div>`;
  loadPrismProjects(false);
  stick = true; setTimeout(() => { $('thread').scrollTop = $('thread').scrollHeight; $('pComment').focus(); }, 30);
  if (LOCAL_LLM) {                                   // a draft from the chat, only into an empty box
    const box = $('pComment'); box.placeholder = 'Writing a draft from the chat…';
    api(`/api/jobs/${j.id}/prismnote`, {}).then(r => {
      if ($('pComment') === box && !box.value && r.comment) { box.value = r.comment; box.select(); }
    }).catch(() => {}).finally(() => { if ($('pComment') === box) box.placeholder = 'e.g. first version, less oxide'; });
  }
}
async function sendPrism(j, b) {
  const rigged = !!($('pRigged') && $('pRigged').checked);
  const body = {project: $('pProject').value, asset_path: $('pAsset').value.trim(), product: $('pProduct').value.trim(), comment: $('pComment').value.trim(), lods: $('pLods').checked && !rigged, rigged};
  localStorage.setItem('mp.lods', body.lods ? '1' : '0');
  if (!body.project) { $('pErr').textContent = 'Select a Prism project.'; return; }
  b.disabled = true; $('pErr').textContent = '';
  try { await api(`/api/jobs/${j.id}/prism`, body); $('prismBox').innerHTML = ''; stick = true; refresh(); }
  catch (e) { $('pErr').textContent = e.message; b.disabled = false; }
}
document.addEventListener('click', e => { if (!e.target.closest('#menu') && $('menu')) $('menu').classList.remove('on'); });
$('lb').onclick = () => $('lb').classList.remove('on');
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  $('lb').classList.remove('on'); $('view').classList.remove('open', 'full');
  window.dispatchEvent(new Event('resize'));
});

// ---------------- new object
let mode = 'tripo', image = null, hfId = null;
let OBJKIND = localStorage.getItem('mp.objkind') === 'character' ? 'character' : 'prop';
function setKind(k) { OBJKIND = k; try { localStorage.setItem('mp.objkind', k); } catch (e) { /* no storage */ } setMode(mode); }
function setMode(m) {
  mode = m;
  $('paneTripo').hidden = m !== 'tripo'; $('paneFiles').hidden = m !== 'files';
  $('modeLink').textContent = m === 'tripo' ? 'Start with my own model files (no Tripo)' : 'Start from a concept image (Tripo)';
  $('provRow').hidden = m !== 'tripo';
  if (!HUNYUAN && $('fProv').value === 'hunyuan') $('fProv').value = 'tripo';
  document.querySelectorAll('#mopts .mopt').forEach(b => { b.classList.toggle('on', b.dataset.prov === $('fProv').value); b.disabled = b.dataset.prov === 'hunyuan' && !HUNYUAN; });
  $('hyDesc').textContent = HUNYUAN ? (HUNYUAN_MODEL || 'Tencent') + ' · paid per model' : 'Needs a key (setup)';
  $('advSum').textContent = `${$('fFaces').value} faces · ${$('fHigh').selectedOptions[0].textContent} detail · ${$('fSize').selectedOptions[0].textContent} px`;
  const chr = OBJKIND === 'character';
  document.querySelectorAll('#kindSeg [data-kind]').forEach(b => b.classList.toggle('on', b.dataset.kind === OBJKIND));
  $('charOpts').hidden = !chr; $('provRow').hidden = $('provRow').hidden || chr;
  document.querySelector('details.set .row3').hidden = chr;      // a character keeps its own model's faces and has no bake
  $('fLowFile').closest('label').hidden = chr;                   // and no low-poly
  if (chr && $('fProv').value === 'hunyuan') $('fProv').value = 'tripo';
  const hy = HUNYUAN && $('fProv').value === 'hunyuan';
  $('mvRow').hidden = m !== 'tripo' || hy || chr; const mv = !$('mvRow').hidden && $('fMv').checked;
  const am = m === 'tripo' && !hy && !mv;         // the model first, then the question: which image to texture it from
  const many = m === 'tripo' && batch.length > 1;
  $('assetRow').hidden = !PRISM; $('nameRow').hidden = many; $('assetLbl').textContent = many ? 'Prism folder' : 'Prism asset'; $('batch').hidden = !many;
  $('start').textContent = many ? `Add ${batch.length} to the queue` : 'Start';
  $('costNote').textContent = chr ? (m !== 'tripo' ? 'Spends no credits: your model is checked, rigged and animated here.' : `Spends Tripo credits, ${crd(PRICES.tripo_character || 110)}: a Smart Mesh P2 model (25000 faces, symmetric, textured), after a card. The rig and the clips are free.`) : many ? 'Nothing is spent yet: each object asks for your approval before it starts.' : m !== 'tripo' ? 'Spends no credits.' : hy ? `Spends Hunyuan credits (one paid job, model ${HUNYUAN_MODEL}).` : mv ? `Spends Tripo credits, ${crd(PRICES.tripo_views + PRICES.tripo_model)}: four views, then the model.` : am ? `Spends Tripo credits: ${crd(PRICES.tripo_model_geo)} for the model, then ${crd(PRICES.tripo_texture)} for its texture after you choose its image (the concept or another one).` : `Spends Tripo credits, ${crd(PRICES.tripo_model)} (one paid job).`;
  if (m === 'files') document.querySelector('details.set').open = true;
  validate();
}
$('kindSeg').addEventListener('click', e => { const b = e.target.closest('[data-kind]'); if (b) setKind(b.dataset.kind); });
let HUNYUAN = false, HUNYUAN_MODEL = '';
$('fProv').value = localStorage.getItem('mp.prov') || 'tripo';
$('fMv').onchange = () => setMode(mode);
$('fProv').onchange = () => { localStorage.setItem('mp.prov', $('fProv').value); setMode(mode); };
$('modeLink').onclick = () => setMode(mode === 'tripo' ? 'files' : 'tripo');
$('mopts').onclick = e => { const b = e.target.closest('.mopt'); if (b && !b.disabled) { $('fProv').value = b.dataset.prov; $('fProv').onchange(); } };
['fFaces', 'fHigh', 'fSize'].forEach(id => $(id).addEventListener('input', () => setMode(mode)));
function validate() {
  if (mode === 'tripo' && batch.length > 1) { $('start').disabled = false; return; }
  const nameOk = /^[A-Za-z0-9_]{1,60}$/.test($('fName').value.trim());
  $('start').disabled = !(nameOk && (mode === 'tripo' ? !!image : !!$('fHighFile').value.trim()));
}
['fName', 'fHighFile', 'fLowFile'].forEach(id => $(id).addEventListener('input', validate));
let assetTouched = false;
$('fAsset').addEventListener('input', () => { assetTouched = !!$('fAsset').value.trim(); });
// highlight the name when filled in automatically from a Higgsfield project so people notice before pressing Start
function hfNameHint(on) {
  const row = $('nameRow');
  row.classList.toggle('autofill', !!on);
  let h = row.querySelector('.namehint');
  if (on && !h) {
    h = document.createElement('small');
    h.className = 'namehint';
    h.textContent = 'Filled in from the Higgsfield project — change it if you like';
    row.appendChild(h);
  }
  if (h) h.hidden = !on;
}
$('fName').addEventListener('focus', () => hfNameHint(false));
$('fName').addEventListener('input', () => { hfNameHint(false); if (!assetTouched) $('fAsset').value = $('fName').value.trim() ? 'Props/' + $('fName').value.trim() : ''; });
// several images at once: one object per image, each held until its own approval (see new_job 'hold')
let batch = [];
const cleanName = s => s.replace(/\.[^.]+$/, '').replace(/[^A-Za-z0-9_]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 56) || 'object';
function renderBatch() {
  $('batch').innerHTML = batch.map((b, i) => `<span><img src="${b.image}" alt=""><i>${esc(b.name)}</i><button data-rm="${i}" title="Remove">×</button></span>`).join('');
}
function takeFiles(list, folder) {
  const files = [...(list || [])].filter(f => /^image\/(png|jpeg|webp)$/.test(f.type) && f.size <= 20 * 1024 * 1024).slice(0, 20);
  if (files.length < 2) { batch = []; setMode(mode); return takeFile(files[0] || (list || [])[0]); }
  const used = new Set(); batch = [];
  Promise.all(files.map(f => new Promise(res => { const rd = new FileReader(); rd.onload = () => res(rd.result); rd.readAsDataURL(f); }))).then(urls => {
    files.forEach((f, i) => { let n = cleanName(f.name), k = 2; while (used.has(n.toLowerCase())) n = cleanName(f.name) + '_' + k++; used.add(n.toLowerCase()); batch.push({name: n, image: urls[i]}); });
    image = null; hfId = null; CLEAN.crop = null; cleanReset(); $('err').textContent = ''; $('drop').querySelectorAll('img').forEach(x => x.remove());
    $('dropBig').textContent = batch.length + ' images'; $('dropHint').textContent = 'Names come from the file names';
    $('fAsset').value = folder || 'Props'; assetTouched = true; renderBatch(); setMode('tripo');
  });
}
$('batch').addEventListener('click', e => {
  const b = e.target.closest('[data-rm]'); if (!b) return;
  batch.splice(+b.dataset.rm, 1);
  if (batch.length < 2) { batch = []; resetNew(); } else { $('dropBig').textContent = batch.length + ' images'; renderBatch(); }
  setMode(mode);
});
function resetNew() {
  image = null; hfId = null; batch = []; assetTouched = false; CLEAN.crop = null; cleanReset(); hfNameHint(false); $('fAsset').value = ''; $('fName').value = ''; $('fHighFile').value = ''; $('fLowFile').value = '';
  $('drop').querySelectorAll('img').forEach(x => x.remove()); $('file').value = '';
  $('dropBig').textContent = 'Drop your concept image here'; $('dropHint').textContent = 'One object per image · PNG, JPG or WebP · up to 20 MB';
}
// ---------------- clean prop image: a concept with a scene behind it, made clean before Tripo (asked each time):
// cut out on this computer by BEN2 (free, the pixels are kept; the default), or redrawn alone on white by a Higgsfield model
let CLEAN = {models: null, model: 'ben2', busy: false, meta: null, concept: null, original: null, last: null};
function bgCheck(src) {            // is the image's border one even colour (a clean background)? true / false
  return new Promise(done => {
    const im = new Image();
    im.onload = () => {
      const c = document.createElement('canvas'), n = 64; c.width = c.height = n;
      const g = c.getContext('2d'); g.drawImage(im, 0, 0, n, n);
      const px = g.getImageData(0, 0, n, n).data, vals = [];
      for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
        if (x > 2 && x < n - 3 && y > 2 && y < n - 3) continue;
        const i = (y * n + x) * 4; vals.push([px[i], px[i + 1], px[i + 2]]);
      }
      const mean = [0, 1, 2].map(k => vals.reduce((s, v) => s + v[k], 0) / vals.length);
      const sd = Math.sqrt(vals.reduce((s, v) => s + [0, 1, 2].reduce((t, k) => t + (v[k] - mean[k]) ** 2, 0), 0) / vals.length / 3);
      done(sd < 10);
    };
    im.onerror = () => done(true);
    im.src = src;
  });
}
function cleanReset() { CLEAN.meta = null; CLEAN.concept = null; CLEAN.original = null; CLEAN.last = null; $('cleanBar').hidden = true; $('cleanBar').innerHTML = ''; }
function cleanDoneLine(r) {
  return `<div class="ct ok">Using the ${r.model === 'ben2' ? 'BEN2 cut-out' : 'clean image made by ' + esc(r.label)}. The original is kept next to it. <button type="button" class="link" id="cleanAgain">Another step on this image…</button></div>`;
}
async function cleanOffer(src, chain) {
  if (!chain) cleanReset();
  if (batch.length > 1) return;                    // BEN2 needs no Higgsfield: the bar comes without it too
  // a plain background still gets the bar, a short one: BEN2 is free and also crops and centres the prop
  CLEAN.plain = await bgCheck(src);
  CLEAN.original = src;
  cleanDraw('offer');
  if (!CLEAN.models) { try { const r = await api('/api/clean', {action: 'price'}); CLEAN.models = r.models; CLEAN.model = r.default; CLEAN.looks = r.looks || null; cleanDraw('offer'); } catch (e) { /* prices stay unknown */ } }
}
// a redraw's look (white / clay render on pink / flatten parts sheet) and its prompt, editable; the edit is kept for that look (Reset: the default)
CLEAN.look = localStorage.getItem('mp_clean_look') || 'white';
CLEAN.mat = localStorage.getItem('mp_flatten_mat') || 'silver';
function flattenWithMat(text, mat) {
  const lk = (CLEAN.looks || []).find(x => x.id === 'flatten');
  const rep = lk && lk.materials && lk.materials[mat];
  if (!rep) return text;
  const parts = String(text || '').trim().split(/\n\s*\n/);
  const i = parts.findIndex(p => p.trim().startsWith('Material:'));
  if (i >= 0) parts[i] = rep;
  return parts.join('\n\n');
}
function cleanLookRow(cur) {
  const ls = CLEAN.looks; if (!ls || !ls.length) return '';
  const lk = ls.find(x => x.id === CLEAN.look) || ls[0];
  const isFlat = lk.id === 'flatten';
  const txt = isFlat && lk.prompt === lk.default && CLEAN.mat === 'clay' ? flattenWithMat(lk.prompt, 'clay') : lk.prompt;
  return `<select id="cleanLook" data-native${cur.free ? ' hidden' : ''} title="How the redraw looks">${ls.map(x => `<option value="${x.id}"${x.id === lk.id ? ' selected' : ''}>${esc(x.label)}</option>`).join('')}</select>`
    + `<details class="cprompt"${cur.free ? ' hidden' : ''}${isFlat ? ' open' : ''}><summary>Prompt${txt !== lk.default ? ' (edited)' : ''}</summary>`
    + `<div class="cflat" id="cleanFlatRow"${isFlat ? '' : ' hidden'}><select id="cleanMat" data-native title="Material of the flat parts"><option value="silver"${CLEAN.mat !== 'clay' ? ' selected' : ''}>Oxidized silver</option><option value="clay"${CLEAN.mat === 'clay' ? ' selected' : ''}>Clay grey</option></select>`
    + `<button type="button" class="btn" id="cleanPieces">Find the pieces (Claude, free)</button><span class="cflat-st" id="cleanPiecesSt" hidden><span class="spin"></span> Claude is finding the pieces… (about a minute)</span></div>`
    + `<textarea id="cleanPrompt" spellcheck="false">${esc(txt)}</textarea><button type="button" class="link" id="cleanPromptReset"${txt === lk.default ? ' hidden' : ''}>Reset to the default</button></details>`;
}
function cleanDraw(state, extra) {
  const bar = $('cleanBar'); bar.hidden = false;
  const ms = CLEAN.models || [{id: 'ben2', label: 'Cut out (BEN2)', credits: 0, free: true}];
  const cur = ms.find(m => m.id === CLEAN.model) || ms[0];
  const opt = m => m.free ? `${esc(m.label)} · free, keeps the image${m.ready === false ? ' (first time: a one-time download)' : ''}` : `Redraw: ${esc(m.label)}${m.credits != null ? ' · ≈ ' + m.credits + ' credits' : ''}`;
  if (state === 'offer') bar.innerHTML = (CLEAN.plain ? `<div class="ct">The background looks plain already. You can still cut the prop out (it is also cropped and centred).</div>`
      : `<div class="ct"><b>This image has a background.</b> A clean prop image on white usually gives Tripo a better model.</div>`)
    + `<div class="cr"><select id="cleanModel" data-native>${ms.map(m => `<option value="${m.id}"${m.id === CLEAN.model ? ' selected' : ''}>${opt(m)}</option>`).join('')}</select>
    ${cleanLookRow(cur)}<button class="btn${CLEAN.plain ? '' : ' pri'}" id="cleanGo">${cur.free ? (CLEAN.plain ? 'Cut it out anyway' : 'Cut it out') : 'Make a clean image'}</button><button class="btn" id="cropGo" title="Several objects in one image? Pick one (found by itself on a plain background) or draw a box">Crop…</button><button class="link" id="cleanNo">${CLEAN.plain ? 'Not needed' : 'Keep this one'}</button></div>`
    + (CLEAN.crop ? `<div class="ct ok">Cropped from the full image (kept next to it as the concept). <button class="link" id="cropUndo">Back to the full image</button></div>` : '');
  if (state === 'busy') bar.innerHTML = `<div class="ct"><span class="spin"></span> ${cur.free ? 'BEN2 is cutting the prop out… (seconds on the graphics card, about 20 s without one)' : esc(cur.label) + (CLEAN.look === 'flatten' ? ' is making the flatten parts sheet… (about a minute)' : ' is making the clean image… (about a minute)')}</div>`;
  if (state === 'download') bar.innerHTML = `<div class="ct"><span class="spin"></span> Downloading the BEN2 model, once: ${extra}</div>`;
  if (state === 'pick') bar.innerHTML = `<div class="ct"><b>Which image should Tripo use?</b> ${esc(extra.label)}${extra.model === 'ben2' ? ` · free · ${(+extra.seconds || 0).toFixed(1)} s on the ${extra.device === 'GPU' ? 'graphics card' : 'processor'}` : extra.credits != null ? ' · ≈ ' + extra.credits + ' Higgsfield credits' : ''}</div>
    <div class="cpick"><figure data-cpick="orig"><img src="${CLEAN.original}" alt=""><figcaption>Original</figcaption></figure><figure data-cpick="clean" class="on"><img src="${extra.image}" alt=""><figcaption>Clean</figcaption></figure></div>
    <div class="cr"><button class="btn pri" id="cleanUse">Use the clean image</button><button class="link" id="cleanKeep">Keep the original</button></div>`;
  if (state === 'error') bar.innerHTML = `<div class="ct bad">${esc(extra)}</div><div class="cr"><button class="btn" id="cleanRetry">Try again</button><button class="link" id="cleanNo">Keep this one</button></div>`;
}
// BEN2's model file (212.6 MB): on this computer or the project drive already, or downloaded once after a yes
async function ben2Ready() {
  let st = await api('/api/clean', {action: 'ben2_status'});
  if (st.ready) return true;
  if (st.state !== 'downloading' && !await uiConfirm(`Download the BEN2 cut-out model once?\n\nBEN2_Base.onnx, ${st.size_mb} MB, from Hugging Face (PramaLLC/BEN2, MIT licence). It is kept on this computer; every cut-out after that is free and runs here.`, 'Download')) return false;
  CLEAN.busy = true;
  try {
    if (st.state !== 'downloading') st = await api('/api/clean', {action: 'ben2_download'});
    while (!st.ready && st.state === 'downloading') {
      cleanDraw('download', `${Math.round(st.got / 1048576)} of ${st.size_mb} MB`);
      await new Promise(r => setTimeout(r, 1000));
      st = await api('/api/clean', {action: 'ben2_status'});
    }
    if (!st.ready) { cleanDraw('error', 'The BEN2 model could not be downloaded: ' + (st.error || 'unknown error')); return false; }
    (CLEAN.models || []).forEach(x => { if (x.free) x.ready = true; });
    return true;
  } finally { CLEAN.busy = false; }
}
$('cleanBar').addEventListener('change', e => {
  if (e.target.id !== 'cleanModel') return;
  CLEAN.model = e.target.value;
  const m = (CLEAN.models || []).find(x => x.id === CLEAN.model) || {}, b = $('cleanGo');
  if (b) b.textContent = m.free ? (CLEAN.plain ? 'Cut it out anyway' : 'Cut it out') : 'Make a clean image';
  const l = $('cleanLook'), pr = document.querySelector('#cleanBar .cprompt');     // a look and a prompt only for a redraw
  if (l) l.hidden = !!m.free; if (pr) pr.hidden = !!m.free;
});
$('cleanBar').addEventListener('change', e => {
  if (e.target.id === 'cleanMat') {
    CLEAN.mat = e.target.value; localStorage.setItem('mp_flatten_mat', CLEAN.mat);
    const ta = $('cleanPrompt'), lk = (CLEAN.looks || []).find(x => x.id === 'flatten');
    if (ta) {
      ta.value = flattenWithMat(ta.value, CLEAN.mat);
      if (lk) { lk.prompt = ta.value; const r = $('cleanPromptReset'); if (r) r.hidden = ta.value === lk.default; }
    }
    return;
  }
  if (e.target.id !== 'cleanLook') return;
  const ta = $('cleanPrompt'), cur = (CLEAN.looks || []).find(x => x.id === CLEAN.look);
  if (cur && ta) cur.prompt = ta.value;                 // what was typed for the other look stays until the page changes
  CLEAN.look = e.target.value; localStorage.setItem('mp_clean_look', CLEAN.look);
  const lk = (CLEAN.looks || []).find(x => x.id === CLEAN.look);
  const fr = $('cleanFlatRow'); if (fr) fr.hidden = CLEAN.look !== 'flatten';
  if (CLEAN.look === 'flatten') { const pr = document.querySelector('#cleanBar .cprompt'); if (pr) pr.open = true; }
  if (lk && ta) {
    ta.value = CLEAN.look === 'flatten' && lk.prompt === lk.default && CLEAN.mat === 'clay' ? flattenWithMat(lk.prompt, 'clay') : lk.prompt;
    const r = $('cleanPromptReset'); if (r) r.hidden = ta.value === lk.default;
  }
});
$('cleanBar').addEventListener('click', async e => {
  const t = e.target.closest('button, figure'); if (!t || CLEAN.busy) return;
  if (t.id === 'cropGo') { cropDialog(CLEAN.original || image); return; }
  if (t.id === 'cropUndo' && CLEAN.crop) { const c = CLEAN.crop; CLEAN.crop = null; setImage(c.full, c.hfId); cleanOffer(c.full); return; }
  if (t.id === 'cleanNo' || t.id === 'cleanKeep') { if (CLEAN.meta && CLEAN.last) $('cleanBar').innerHTML = cleanDoneLine(CLEAN.last); else cleanReset(); return; }
  if (t.id === 'cleanAgain') { cleanOffer(image, true); return; }
  if (t.id === 'cleanPromptReset') {
    if (CLEAN.look === 'flatten') { CLEAN.mat = 'silver'; localStorage.setItem('mp_flatten_mat', 'silver'); }
    try { const r = await api('/api/clean', {action: 'prompt', look: CLEAN.look, prompt: ''}); CLEAN.looks = r.looks; cleanDraw('offer'); const d = document.querySelector('#cleanBar .cprompt'); if (d) d.open = true; }
    catch (err) { alert(err.message); }
    return;
  }
  if (t.id === 'cleanPieces') {
    const st = $('cleanPiecesSt'), go = $('cleanGo');
    CLEAN.busy = true; t.disabled = true; if (go) go.disabled = true; if (st) st.hidden = false;
    try {
      const r = await api('/api/clean', hfId ? {action: 'pieces', higgsfield_id: hfId} : {action: 'pieces', image});
      const ta = $('cleanPrompt'), lk = (CLEAN.looks || []).find(x => x.id === 'flatten');
      if (ta && r.line) {
        const base = flattenWithMat(lk ? lk.default : ta.value, CLEAN.mat);
        ta.value = base + '\n\n' + r.line;
        if (lk) lk.prompt = ta.value;
        const rst = $('cleanPromptReset'); if (rst) rst.hidden = ta.value === (lk && lk.default);
      }
    } catch (err) { alert(err.message); }
    finally { CLEAN.busy = false; t.disabled = false; if (go) go.disabled = false; if (st) st.hidden = true; }
    return;
  }
  if (t.id === 'cleanGo' || t.id === 'cleanRetry') {
    const sel = $('cleanModel'); if (sel) CLEAN.model = sel.value;
    const m = (CLEAN.models || []).find(x => x.id === CLEAN.model) || {label: CLEAN.model};
    if (m.free && !await ben2Ready()) return;
    const lk = (CLEAN.looks || []).find(x => x.id === CLEAN.look), ta = $('cleanPrompt'), prompt = ta ? ta.value.trim() : null;
    if (!m.free && ta && !prompt) { alert('Write the prompt, or reset it to the default.'); return; }
    if (!m.free && CLEAN.look === 'flatten') {
      if (prompt && !/^Pieces of this object/im.test(prompt) && !await uiConfirm('The prompt has no list of pieces; make it anyway?', 'Make it anyway')) return;
      if (!await uiConfirm(`Make a flatten parts sheet with ${m.label}?\n\n${m.credits != null ? '≈ ' + m.credits + ' Higgsfield credits. ' : ''}The object is redrawn as a flat modular parts sheet on white; you then pick the original or the parts sheet.`, 'Make it')) return;
    } else if (!m.free && CLEAN.look === 'clay') {
      if (!await uiConfirm(`Make a clay render with ${m.label}?\n\n${m.credits != null ? '≈ ' + m.credits + ' Higgsfield credits. ' : ''}The object is redrawn in plain grey primer on a pale pink background, same shapes; you then pick the original or the clay render.`, 'Make it')) return;
    } else if (!m.free) {
      if (!await uiConfirm(`Make a clean prop image with ${m.label}?\n\n${m.credits != null ? '≈ ' + m.credits + ' Higgsfield credits. ' : ''}The object is redrawn alone on a white background with the same shapes and colours; you then pick the original or the clean one.`, 'Make it')) return;
    }
    CLEAN.busy = true; cleanDraw('busy');
    try {
      const body = Object.assign(hfId ? {action: 'make', model: CLEAN.model, higgsfield_id: hfId} : {action: 'make', model: CLEAN.model, image},
        m.free ? {} : {look: CLEAN.look, prompt: prompt === null ? undefined : prompt});
      if (!m.free && lk && prompt !== null) lk.prompt = prompt;
      const r = await api('/api/clean', body);
      CLEAN.result = r; cleanDraw('pick', r);
    } catch (err) { cleanDraw('error', err.message); }
    finally { CLEAN.busy = false; }
    return;
  }
  if (t.dataset && t.dataset.cpick) { $('cleanBar').querySelectorAll('[data-cpick]').forEach(f => f.classList.toggle('on', f === t)); return; }
  if (t.id === 'cleanUse' && CLEAN.result) {
    const r = CLEAN.result, orig = image;
    CLEAN.meta = {model: r.model, label: r.label, credits: r.credits, job: r.job, look: r.look};
    if (!CLEAN.concept && orig && orig.startsWith('data:')) CLEAN.concept = orig;   // keep the very first original across chained steps
    CLEAN.last = r;
    image = r.image; hfId = null;
    const d = $('drop'); d.querySelectorAll('img').forEach(x => x.remove());
    const im = new Image(); im.src = image; im.alt = ''; d.prepend(im);
    $('dropHint').textContent = 'Clean image (' + r.label + ') · click or drop a new image to change it';
    $('cleanBar').innerHTML = cleanDoneLine(r);
    validate();
  }
});
// ---- Crop…: one object out of an image with several (three lamps side by side). On a plain background the separate
// objects are found by themselves (their boxes are offered); any box can also be drawn by hand. The cropped part is the
// image Tripo gets; the full image is kept next to it as the concept.
function setImage(src, keepHf) {
  image = src; hfId = keepHf || null;
  const d = $('drop'); d.querySelectorAll('img').forEach(x => x.remove());
  const im = new Image(); im.src = src; im.alt = ''; d.prepend(im);
  validate();
}
function findObjects(img) {           // boxes (0..1) of the separate objects on an even background
  const W = 240, H = Math.max(1, Math.round(W * img.naturalHeight / img.naturalWidth));
  const c = document.createElement('canvas'); c.width = W; c.height = H;
  const g = c.getContext('2d', {willReadFrequently: true}); g.drawImage(img, 0, 0, W, H);
  const p = g.getImageData(0, 0, W, H).data, border = [];
  for (let x = 0; x < W; x++) for (const y of [0, 1, H - 2, H - 1]) border.push(((y * W) + x) * 4);
  for (let y = 0; y < H; y++) for (const x of [0, 1, W - 2, W - 1]) border.push(((y * W) + x) * 4);
  const med = [0, 1, 2].map(k => { const v = border.map(i => p[i + k]).sort((a, b) => a - b); return v[v.length >> 1]; });
  const on = new Uint8Array(W * H);
  for (let i = 0; i < W * H; i++) {
    const a = p[i * 4 + 3] < 20, d = Math.abs(p[i * 4] - med[0]) + Math.abs(p[i * 4 + 1] - med[1]) + Math.abs(p[i * 4 + 2] - med[2]);
    on[i] = !a && d > 42 ? 1 : 0;
  }
  const grow = new Uint8Array(W * H);                // close small gaps inside one object (filigree, thin stems)
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    if (!on[y * W + x]) continue;
    for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) {
      const X = x + dx, Y = y + dy; if (X >= 0 && Y >= 0 && X < W && Y < H) grow[Y * W + X] = 1;
    }
  }
  const lab = new Int32Array(W * H), boxes = [];
  for (let s = 0; s < W * H; s++) {
    if (!grow[s] || lab[s]) continue;
    const st = [s]; lab[s] = boxes.length + 1;
    let x0 = W, y0 = H, x1 = 0, y1 = 0, n = 0;
    while (st.length) {
      const i = st.pop(), x = i % W, y = (i / W) | 0; n++;
      if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
      for (const j of [i - 1, i + 1, i - W, i + W]) if (j >= 0 && j < W * H && grow[j] && !lab[j] && Math.abs((j % W) - x) <= 1) { lab[j] = lab[s]; st.push(j); }
    }
    boxes.push({x: x0 / W, y: y0 / H, w: (x1 - x0 + 1) / W, h: (y1 - y0 + 1) / H, n});
  }
  return boxes.filter(b => b.n > W * H * 0.004).sort((a, b) => a.x - b.x);
}
function cropDialog(src) {
  if (!src || document.getElementById('cropDlg')) return;
  const el = document.createElement('div');
  el.className = 'dlg'; el.id = 'cropDlg';
  el.innerHTML = `<div class="dlgwin cropwin" role="dialog" aria-modal="true"><p class="dt">Crop: pick one object</p>
    <p class="pdesc" id="cropTip">Click a box to take that object, or drag a box of your own.</p>
    <div class="cropstage" id="cropStage"><img id="cropImg" alt="" draggable="false"><div class="cropsel" id="cropSel" hidden></div></div>
    <div class="tfoot"><span class="sp"></span><button class="btn" data-cclose>Cancel</button><button class="btn pri" data-cok disabled>Use this part</button></div></div>`;
  document.body.appendChild(el);
  const img = el.querySelector('#cropImg'), stage = el.querySelector('#cropStage'), sel = el.querySelector('#cropSel');
  let box = null;
  const show = b => {
    box = b; sel.hidden = !b; el.querySelector('[data-cok]').disabled = !b;
    if (b) Object.assign(sel.style, {left: b.x * 100 + '%', top: b.y * 100 + '%', width: b.w * 100 + '%', height: b.h * 100 + '%'});
    stage.querySelectorAll('.cropbox').forEach(x => x.classList.toggle('on', b && x.dataset.i !== undefined && +x.dataset.i === b.i));
  };
  img.onload = () => {
    const found = findObjects(img);
    if (found.length > 1) found.forEach((b, i) => {
      b.i = i;
      const d = document.createElement('div'); d.className = 'cropbox'; d.dataset.i = i; d.innerHTML = `<span>${i + 1}</span>`;
      Object.assign(d.style, {left: b.x * 100 + '%', top: b.y * 100 + '%', width: b.w * 100 + '%', height: b.h * 100 + '%'});
      stage.appendChild(d);
    });
    el.querySelector('#cropTip').textContent = found.length > 1 ? `${found.length} objects found: click one, or drag a box of your own.` : 'Drag a box around the object you want.';
    stage._found = found;
  };
  img.src = src;
  let drag = null;
  const at = e => { const r = img.getBoundingClientRect(); return [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))]; };
  stage.addEventListener('pointerdown', e => {
    const b = e.target.closest('.cropbox');
    if (b) { show(Object.assign({}, stage._found[+b.dataset.i])); return; }
    drag = at(e); stage.setPointerCapture(e.pointerId); e.preventDefault();
  });
  stage.addEventListener('pointermove', e => {
    if (!drag) return;
    const [x, y] = at(e);
    show({x: Math.min(x, drag[0]), y: Math.min(y, drag[1]), w: Math.abs(x - drag[0]), h: Math.abs(y - drag[1])});
  });
  stage.addEventListener('pointerup', () => { if (drag && box && (box.w < 0.02 || box.h < 0.02)) show(null); drag = null; });
  el.addEventListener('keydown', e => { if (e.key === 'Escape') el.remove(); });
  el.addEventListener('click', e => {
    if (e.target === el || e.target.closest('[data-cclose]')) { el.remove(); return; }
    if (!e.target.closest('[data-cok]') || !box) return;
    const W = img.naturalWidth, H = img.naturalHeight, pad = 0.06 * Math.max(box.w * W, box.h * H);
    const x0 = Math.max(0, Math.round(box.x * W - pad)), y0 = Math.max(0, Math.round(box.y * H - pad));
    const x1 = Math.min(W, Math.round((box.x + box.w) * W + pad)), y1 = Math.min(H, Math.round((box.y + box.h) * H + pad));
    const c = document.createElement('canvas'); c.width = x1 - x0; c.height = y1 - y0;
    c.getContext('2d').drawImage(img, x0, y0, x1 - x0, y1 - y0, 0, 0, x1 - x0, y1 - y0);
    let out;
    try { out = c.toDataURL('image/png'); } catch (err) { alert('This image cannot be cropped here (it comes from another site): download it and drop the file.'); return; }
    const full = CLEAN.crop ? CLEAN.crop.full : (image && image.startsWith('data:') ? image : src), keepHf = CLEAN.crop ? CLEAN.crop.hfId : hfId;
    el.remove();
    setImage(out, null);
    $('dropHint').textContent = `Cropped part (${x1 - x0} × ${y1 - y0}) · click or drop a new image to change it`;
    cleanOffer(out).then(() => { CLEAN.crop = {full, hfId: keepHf}; cleanDraw('offer'); });
  });
}
function takeFile(f) {
  if (!f) return;
  CLEAN.crop = null;
  if (!/^image\/(png|jpeg|webp)$/.test(f.type)) { $('err').textContent = 'Must be PNG, JPG or WebP.'; return; }
  if (f.size > 20 * 1024 * 1024) { $('err').textContent = 'The image is over the 20 MB limit.'; return; }
  const rd = new FileReader();
  rd.onload = () => {
    image = rd.result; hfId = null; hfNameHint(false); $('err').textContent = '';
    const d = $('drop'); d.querySelectorAll('img').forEach(x => x.remove());
    const im = new Image(); im.src = image; im.alt = ''; d.prepend(im);
    $('dropBig').textContent = f.name; $('dropHint').textContent = 'Click or drop a new image to change it';
    if (!$('fName').value) $('fName').value = f.name.replace(/\.[^.]+$/, '').replace(/[^A-Za-z0-9_]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 60);
    validate();
    cleanOffer(image);
  };
  rd.readAsDataURL(f);
}
$('file').onchange = e => takeFiles(e.target.files);
const drop = $('drop');
['dragenter', 'dragover'].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add('over'); }));
['dragleave', 'drop'].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove('over'); }));
drop.addEventListener('drop', e => takeFiles(e.dataTransfer.files, batch.length > 1 ? $('fAsset').value.trim() : null));
$('start').onclick = async () => {
  $('start').disabled = true; $('err').textContent = '';
  const body = {mode, prism_asset: $('fAsset').value.trim() || null, name: $('fName').value.trim(), faceLimit: +$('fFaces').value, highFaces: +$('fHigh').value, sizeLog2: +$('fSize').value};
  if (OBJKIND === 'character') Object.assign(body, {kind: 'character', animal: $('fAnimal').value.trim(), video: $('fCharVideo').value, unity: $('fCharUnity').checked, fur: $('fCharFur').checked});
  if (mode === 'tripo') { body.multiview = !$('mvRow').hidden && $('fMv').checked; if (hfId) body.higgsfield_id = hfId; else body.image = image; if (CLEAN.meta) { body.clean = CLEAN.meta; if (CLEAN.concept) body.concept = CLEAN.concept; } if (CLEAN.crop) { body.clean = CLEAN.meta || {model: 'crop', label: 'Cropped'}; if (CLEAN.crop.full && CLEAN.crop.full.startsWith('data:')) body.concept = CLEAN.crop.full; } body.provider = HUNYUAN ? $('fProv').value : 'tripo'; } else { body.highFile = $('fHighFile').value.trim(); body.lowFile = $('fLowFile').value.trim(); }
  try {
    let j = null;
    if (mode === 'tripo' && batch.length > 1) {          // held objects: nothing starts before each approval
      const folder = ($('fAsset').value.trim() || 'Props').replace(/^\/+|\/+$/g, '');
      while (batch.length) {
        const b = batch[0], made = await api('/api/jobs', Object.assign({}, body, {name: b.name, prism_asset: folder + '/' + b.name, image: b.image, hold: true}));
        j = j || made; batch.shift(); renderBatch();
      }
      lFilter = 'approval'; keys.filt = null;
    } else j = await api('/api/jobs', body);
    resetNew(); setMode(mode);
    await refresh(); select(j.id);
  } catch (e) { $('err').textContent = e.message; if (batch.length > 1) { $('dropBig').textContent = batch.length + ' images'; setMode(mode); } }
  validate();
};
setMode('tripo');

// ---------------- Higgsfield: pick a generated image as the concept (read-only; listing goes through Claude, so it is slow)
const HFP = {projects: null, project: null, path: [], folders: [], images: [], cursor: null, loading: false, sel: null};
const hfFolder = () => HFP.path.length ? HFP.path[HFP.path.length - 1].id : null;
// pinned Higgsfield projects stay on top of the list (this computer only); the last opened project opens again
const hfPins = store('mp.hfpins', []);
const hfPinsSave = () => { try { localStorage.setItem('mp.hfpins', JSON.stringify(hfPins)); } catch (e) { /* no storage */ } };
const hfShut = new Set(store('mp.hfshut', []));        // collapsed sections of the project list: 'pinned', 'all'
const hfSec = (key, label, n) => { const shut = hfShut.has(key);
  return `<button class="hfsub${shut ? ' shut' : ''}" data-sec="${key}" title="${shut ? 'Show' : 'Hide'}"><svg class="i" viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg><span>${label}</span><small>${n}</small></button>`; };
function hfRenderProjects() {
  if (HFP.projects === null) { $('hfProjects').innerHTML = '<div class="msg">Reading projects…</div>'; return; }
  const q = $('hfSearch').value.trim().toLowerCase();
  const row = p => { const pin = hfPins.includes(p.id);
    return `<div class="prow2${pin ? ' pinned' : ''}"><button data-p="${esc(p.id)}" class="${HFP.project && HFP.project.id === p.id ? 'on' : ''}" title="${esc(p.name)}">${esc(p.name)}</button>`
      + `<span class="pin" role="button" data-pin="${esc(p.id)}" title="${pin ? 'Unpin' : 'Pin to the top'}"><svg class="i" viewBox="0 0 24 24"><path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/></svg></span></div>`; };
  const shown = HFP.projects.filter(p => p.name.toLowerCase().includes(q));
  const pinned = hfPins.map(id => shown.find(p => p.id === id)).filter(Boolean), rest = shown.filter(p => !hfPins.includes(p.id));
  const open = key => q || !hfShut.has(key);            // a search shows everything it finds
  $('hfProjects').innerHTML = !shown.length ? '<div class="msg">No project</div>'
    : !pinned.length ? rest.map(row).join('')
    : hfSec('pinned', 'Pinned', pinned.length) + (open('pinned') ? pinned.map(row).join('') : '')
      + (rest.length ? hfSec('all', 'All projects', rest.length) + (open('all') ? rest.map(row).join('') : '') : '');
}
function hfOpenLast() {          // reopen the last project (or the first pinned one) when nothing is open yet
  if (HFP.project || !HFP.projects || !HFP.projects.length) return;
  const want = [store('mp.hflast', null)].concat(hfPins).find(id => id && HFP.projects.some(p => p.id === id));
  if (!want) return;
  HFP.project = HFP.projects.find(p => p.id === want); HFP.path = []; hfRenderProjects(); hfLoadImages(false);
}
function hfRenderGrid(err) {
  const cells = HFP.images.map(i => `<button data-img="${esc(i.id)}"><img loading="lazy" src="/hf/${encodeURIComponent(i.id)}?t=${TOKEN}" alt="">${i.liked ? '<span class="lk">♥</span>' : ''}</button>`).join('');
  const crumbs = !HFP.project ? '' : `<div class="crumbs">` + (HFP.path.length ? `<button data-up="0">${esc(HFP.project.name)}</button>` : `<b>${esc(HFP.project.name)}</b>`)
    + HFP.path.map((f, i) => '<i>›</i>' + (i < HFP.path.length - 1 ? `<button data-up="${i + 1}">${esc(f.name)}</button>` : `<b>${esc(f.name)}</b>`)).join('')
    + (HFP.path.length ? '' : ' <span>· all folders</span>') + '</div>';
  const folds = HFP.folders.length ? `<div class="fold">${HFP.folders.map(f => `<button data-folder="${esc(f.id)}" data-fname="${esc(f.name)}">${esc(f.name)}</button>`).join('')}</div>` : '';
  $('hfGrid').innerHTML = err ? crumbs + `<div class="msg">${esc(err)}</div>`
    : !HFP.project ? '<div class="msg">Pick a project</div>'
    : crumbs + folds + (cells ? `<div class="cells">${cells}</div>` : '')
      + (HFP.loading ? `<div class="msg">Reading images…</div>`
         : HFP.cursor ? '<div class="btns" style="justify-content:center"><button class="btn" id="hfMore">Load more</button></div>'
         : cells ? '' : '<div class="msg">No generated images here</div>');
  if (HFP.sel && !HFP.images.some(i => i.id === HFP.sel)) HFP.sel = null;
  hfMark();
}
async function hfLoadProjects(force) {
  HFP.projects = null; hfRenderProjects();
  try { HFP.projects = (await api('/api/higgsfield/projects', {force: !!force})).projects; hfRenderProjects(); hfOpenLast(); }
  catch (e) { HFP.projects = []; $('hfProjects').innerHTML = `<div class="msg">${esc(e.message)}</div>`; }
}
async function hfLoadImages(more, force) {
  if (HFP.loading || !HFP.project) return;
  const pid = HFP.project.id, fid = hfFolder();
  HFP.loading = true; if (!more) { HFP.images = []; HFP.cursor = null; HFP.folders = []; } hfRenderGrid();
  try {
    const r = await api('/api/higgsfield/images', {project_id: pid, folder_id: fid, cursor: more ? HFP.cursor : null, force: !!force});
    if (!HFP.project || HFP.project.id !== pid || hfFolder() !== fid) return;
    if (!more) HFP.folders = r.folders || [];
    HFP.images = HFP.images.concat(r.images); HFP.cursor = r.cursor; HFP.loading = false; hfRenderGrid();
  } catch (e) { HFP.loading = false; hfRenderGrid(e.message); }
  finally { if (HFP.project && HFP.project.id === pid && hfFolder() === fid) HFP.loading = false; }
}
$('hfBtn').onclick = () => { hfTarget(null); $('hfp').hidden = false; $('hfGateBtn').textContent = 'Connect Higgsfield'; if (!HF_DIRECT) return; if (HFP.projects === null || !HFP.projects.length) hfLoadProjects(false); else { hfRenderProjects(); hfOpenLast(); } };
$('hfGateBtn').onclick = () => $('hfConnect').onclick();
$('hfLink').addEventListener('click', async e => {         // the sign-in link, when no browser opened
  const b = e.target.closest('[data-hfcopy]'); if (!b) return;
  const inp = $('hfLink').querySelector('input');
  try { await navigator.clipboard.writeText(inp.value); } catch (x) { inp.select(); document.execCommand('copy'); }
  b.textContent = 'Copied';
});
$('hfClose').onclick = () => { $('hfp').hidden = true; hfTarget(null); };
let HF_DIRECT = null;
function hfDirect(on) {
  if (on === HF_DIRECT) return;
  const was = HF_DIRECT; HF_DIRECT = on;
  if (on) $('hfLink').hidden = true;
  const b = $('hfConnect'); b.hidden = false;
  b.textContent = on ? 'Disconnect' : 'Connect Higgsfield'; b.hidden = !on; $('hfReload').hidden = !on;
  $('hfState').textContent = on ? 'Connected' : 'Not connected'; document.querySelector('#hfp .hffoot').hidden = !on;
  b.title = 'Remove the Higgsfield sign-in from this computer.';
  document.querySelector('#hfp .body').hidden = !on; $('hfGate').hidden = on;
  if (!on) { HFP.projects = null; HFP.project = null; HFP.path = []; HFP.images = []; HFP.folders = []; HFP.sel = null; hfMark(); }
  if (on && !$('hfp').hidden && HFP.projects === null) hfLoadProjects(false);
}
$('hfConnect').onclick = async () => {
  try {
    if (HF_DIRECT) { if (await uiConfirm('Disconnect Higgsfield from MenaProp on this computer?')) await api('/api/higgsfield/disconnect', {}); }
    else {
      const r = await api('/api/higgsfield/connect', {}); $('hfGateBtn').textContent = 'Approve in your browser…';
      if (r.url) { $('hfLink').hidden = false; $('hfLink').querySelector('input').value = r.url; $('hfLink').querySelector('button').textContent = 'Copy'; }
    }
    refresh();
  } catch (e) { alert(e.message); }
};
$('hfReload').onclick = () => { if (HFP.project) hfLoadImages(false, true); else hfLoadProjects(true); };
$('hfSearch').oninput = hfRenderProjects;
$('hfp').addEventListener('click', e => {
  if (e.target === $('hfp')) { $('hfp').hidden = true; hfTarget(null); return; }
  const p = e.target.closest('[data-p]');
  const sec = e.target.closest('[data-sec]');
  if (sec) { const k = sec.dataset.sec; if (hfShut.has(k)) hfShut.delete(k); else hfShut.add(k);
    try { localStorage.setItem('mp.hfshut', JSON.stringify([...hfShut])); } catch (err) { /* no storage */ }
    hfRenderProjects(); return; }
  const pn = e.target.closest('[data-pin]');
  if (pn) { const id = pn.dataset.pin, i = hfPins.indexOf(id); if (i >= 0) hfPins.splice(i, 1); else hfPins.push(id); hfPinsSave(); hfRenderProjects(); return; }
  if (p) { try { localStorage.setItem('mp.hflast', JSON.stringify(p.dataset.p)); } catch (err) { /* no storage */ }
    HFP.project = HFP.projects.find(x => x.id === p.dataset.p); HFP.path = []; HFP.loading = false; hfRenderProjects(); hfLoadImages(false); return; }
  const fo = e.target.closest('[data-folder]');
  if (fo) { HFP.path.push({id: fo.dataset.folder, name: fo.dataset.fname}); HFP.loading = false; hfLoadImages(false); return; }
  const up = e.target.closest('[data-up]');
  if (up) { HFP.path = HFP.path.slice(0, +up.dataset.up); HFP.loading = false; hfLoadImages(false); return; }
  if (e.target.closest('#hfMore')) { hfLoadImages(true); return; }
  const b = e.target.closest('[data-img]');
  if (b) { HFP.sel = b.dataset.img; hfMark(); }
});
$('hfGrid').addEventListener('dblclick', e => { const b = e.target.closest('[data-img]'); if (b) hfPick(b.dataset.img); });
function hfMark() {                              // one image is selected; "Use this image" takes it
  document.querySelectorAll('#hfGrid [data-img]').forEach(x => x.classList.toggle('on', x.dataset.img === HFP.sel));
  const where = HFP.project ? [HFP.project.name].concat(HFP.path.map(f => f.name)).join(' / ') : '';
  $('hfSel').innerHTML = HFP.sel ? `<img src="/hf/${encodeURIComponent(HFP.sel)}?t=${TOKEN}" alt=""><span class="mx"><b>Selected image</b><small>${esc(where)}</small></span>`
    : `<span class="s" id="hfInfo">${HFP.project ? HFP.images.length + ' images' + (HFP.path.length ? ' in ' + esc(HFP.path[HFP.path.length - 1].name) : '') : ''}</span>`;
  $('hfUse').disabled = !HFP.sel;
}
function hfPick(id) {
    if (HFP.target) { const t = HFP.target; hfTarget(null); $('hfp').hidden = true; texChoose(t, {higgsfield_id: id}); return; }
    hfId = id; image = 'higgsfield'; CLEAN.crop = null; $('err').textContent = '';
    const d = $('drop'); d.querySelectorAll('img').forEach(x => x.remove());
    const im = new Image(); im.src = `/hf/${encodeURIComponent(hfId)}?t=${TOKEN}`; im.alt = ''; d.prepend(im);
    $('dropBig').textContent = 'From Higgsfield: ' + [HFP.project.name].concat(HFP.path.map(f => f.name)).join(' / '); $('dropHint').textContent = 'Click or drop a new image to change it';
    if (!$('fName').value) { $('fName').value = HFP.project.name.replace(/[^A-Za-z0-9_]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 50).toLowerCase() + '_1'; hfNameHint(true); }
    $('hfp').hidden = true; validate();
    cleanOffer(`/hf/${encodeURIComponent(hfId)}?t=${TOKEN}`);
}
$('hfUse').onclick = () => { if (HFP.sel) hfPick(HFP.sel); };
$('hfCancel').onclick = () => { $('hfp').hidden = true; hfTarget(null); };
// the picker also chooses the image an object's texture is made from (HFP.target = {id, mode}); then "Use this image"
// does not start a new object
function hfTarget(t) {
  HFP.target = t;
  document.querySelector('#hfp .top b').textContent = t ? 'Texture from a Higgsfield image' : 'Pick from Higgsfield';
  $('hfUse').firstChild.textContent = t ? 'Texture from this image' : 'Use this image';
}
// ---------------- the texture image: the concept (default), one of the source Higgsfield image's references, any
// Higgsfield image, or a file. mode 'gate': for the waiting "Texture it?" question; 'retexture': a finished object,
// then a paid card asks before the Tripo job.
async function texChoose(t, body) {
  try {
    await api(`/api/jobs/${t.id}/teximage`, Object.assign({retexture: t.mode === 'retexture'}, body));
    const d = document.getElementById('texDlg'); if (d) d.remove();
    stick = true; keys = {}; await refresh();
    toast(`<span>${body.source === 'concept' ? 'The texture is made from the concept image' : t.mode === 'retexture' ? 'Image chosen: a card in the chat asks before the paid Tripo job' : 'Texture image chosen: "Texture it" uses it'}</span>`, 5000);
  } catch (err) { alert(err.message); }
}
function openTexPicker(j, mode) {
  if (document.getElementById('texDlg')) return;
  const t = {id: j.id, mode}, src = !!j.higgsfield, el = document.createElement('div');
  el.className = 'dlg'; el.id = 'texDlg';
  el.innerHTML = `<div class="dlgwin texdlg" role="dialog" aria-modal="true"><div class="nhead"><p class="dt">${mode === 'retexture' ? 'Texture again from…' : 'Texture from…'}</p><span class="nshare">${esc(j.name)}</span><button class="rbtn" data-tclose title="Close">×</button></div>
    <div class="mseg ttabs">${src ? '<button data-ttab="refs">Source image’s references</button>' : ''}<button data-ttab="hf">A Higgsfield image</button><button data-ttab="file">A file</button></div>
    <div class="tbody"></div><div class="tfoot"><span class="sp"></span><button class="btn" data-tclose>Cancel</button><button class="btn pri" data-tuse disabled>Texture from this image</button></div></div>`;
  document.body.appendChild(el);
  let sel = null;
  const body = el.querySelector('.tbody'), use = el.querySelector('[data-tuse]');
  const tab = async k => {
    el.querySelectorAll('[data-ttab]').forEach(b => b.classList.toggle('on', b.dataset.ttab === k));
    sel = null; use.disabled = true; use.hidden = k === 'hf';
    if (k === 'refs') {
      body.innerHTML = '<div class="msg">Reading the references from Higgsfield…</div>';
      try {
        const r = await api(`/api/jobs/${j.id}/hfrefs`, {});
        if (!el.isConnected) return;
        body.innerHTML = (r.refs.length ? `<div class="tgrid">${r.refs.map(x => `<button data-tref="${esc(x.id)}" title="${esc(x.kind === 'media_input' ? 'An uploaded image' : 'A Higgsfield image')}"><img loading="lazy" src="/hf/${encodeURIComponent(x.id)}?t=${TOKEN}" alt=""></button>`).join('')}</div>`
          : '<div class="msg">The source image was made without reference images.</div>')
          + (r.prompt ? `<details class="tprompt"><summary>Its prompt${r.model ? ' · ' + esc(r.model) : ''}</summary><p>${esc(r.prompt)}</p></details>` : '');
      } catch (err) { body.innerHTML = `<div class="msg">${esc(err.message)}</div>`; }
    } else if (k === 'hf') {
      body.innerHTML = '<div class="msg">Opens the Higgsfield picker: any image of any project.<br><br><button class="btn pri" data-thf>Open the Higgsfield picker</button></div>';
    } else {
      body.innerHTML = `<label class="tfile"><input type="file" accept="image/png,image/jpeg,image/webp" hidden><b>Choose a file</b><small>PNG, JPG or WebP, up to 20 MB (or drop it here)</small></label>`;
    }
  };
  const fromFile = f => {
    if (!f || !/^image\/(png|jpeg|webp)$/.test(f.type)) { alert('The image must be PNG, JPG or WebP.'); return; }
    if (f.size > 20 * 1024 * 1024) { alert('The image is over the 20 MB limit.'); return; }
    const rd = new FileReader();
    rd.onload = () => { sel = {image: rd.result}; body.querySelector('.tfile').innerHTML = `<img src="${rd.result}" alt=""><small>${esc(f.name)}</small>`; use.disabled = false; };
    rd.readAsDataURL(f);
  };
  el.addEventListener('click', e => {
    if (e.target === el || e.target.closest('[data-tclose]')) { el.remove(); return; }
    const tb = e.target.closest('[data-ttab]'); if (tb) { tab(tb.dataset.ttab); return; }
    const rf = e.target.closest('[data-tref]');
    if (rf) { sel = {higgsfield_id: rf.dataset.tref}; el.querySelectorAll('[data-tref]').forEach(b => b.classList.toggle('on', b === rf)); use.disabled = false; return; }
    if (e.target.closest('[data-thf]')) {
      el.remove(); hfTarget(t); $('hfp').hidden = false;
      if (HF_DIRECT) { if (HFP.projects === null || !HFP.projects.length) hfLoadProjects(false); else { hfRenderProjects(); hfOpenLast(); } }
      return;
    }
    if (e.target.closest('[data-tuse]') && sel) { use.disabled = true; texChoose(t, sel); }
  });
  el.addEventListener('dblclick', e => { const rf = e.target.closest('[data-tref]'); if (rf) texChoose(t, {higgsfield_id: rf.dataset.tref}); });
  el.addEventListener('change', e => { if (e.target.type === 'file') fromFile(e.target.files[0]); });
  el.addEventListener('dragover', e => { if (e.target.closest('.tfile')) e.preventDefault(); });
  el.addEventListener('drop', e => { if (e.target.closest('.tfile')) { e.preventDefault(); fromFile(e.dataTransfer.files[0]); } });
  el.addEventListener('keydown', e => { if (e.key === 'Escape') el.remove(); });
  tab(src ? 'refs' : 'hf');
}
document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('hfp').hidden) { $('hfp').hidden = true; hfTarget(null); } });

// ---------------- right: 3D + maps of the selected object
// quick clip changes without Claude (server rig_clips, app/riganim.py): length, a reversed copy, remove, undo
async function rigClipsDialog(j) {
  const el = document.createElement('div');
  el.className = 'dlg'; el.id = 'rigClipsDlg';
  el.innerHTML = `<div class="dlgwin compdlg" role="dialog" aria-modal="true"><div class="nhead"><p class="dt">Clips of ${esc(j.name)}</p><span class="nshare">No Claude, no credits: the rig is built again in Blender (a few seconds)</span><button class="rbtn" data-rc="close" title="Close">×</button></div><div class="compbody"><div class="msg">Reading…</div></div></div>`;
  document.body.appendChild(el);
  const body = el.querySelector('.compbody');
  const close = () => { el.remove(); document.removeEventListener('keydown', key, true); };
  const key = e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); } };
  document.addEventListener('keydown', key, true);
  let st = null, busy = false;
  const draw = () => {
    body.innerHTML = (st.clips.length ? st.clips.map(c => `<div class="cstep"><b>${esc(c.name)}</b><small>${c.keys} keys · ${c.fps} fps</small>
      <div class="crow"><input type="number" min="0.1" max="60" step="0.1" value="${c.seconds}" data-sec="${esc(c.name)}" style="max-width:90px" title="Length in seconds"><span>s</span>
      <button class="btn" data-rc="retime" data-clip="${esc(c.name)}">Set length</button><button class="btn" data-rc="reverse" data-clip="${esc(c.name)}" title="A copy played backwards (e.g. Open → Close)">Reversed copy…</button><button class="btn" data-rc="remove" data-clip="${esc(c.name)}">Remove</button></div></div>`).join('')
      : '<div class="msg">This rig has no clips. Ask the chat for one (e.g. "add an Open clip, 1 second").</div>')
      + `<div class="crow">${st.undo ? '<button class="btn" data-rc="undo">Undo the last change</button>' : ''}<small>${busy ? 'Building the rig in Blender…' : 'New moves or poses: ask the chat.'}</small></div>`;
    body.querySelectorAll('button').forEach(b => { if (b.dataset.rc !== 'close') b.disabled = busy; });
  };
  const call = async d => {
    busy = true; if (st) draw();
    try { st = await api(`/api/jobs/${j.id}/rigclips`, d); keys.view = null; refresh(); }
    catch (err) { alert(err.message); }
    busy = false; if (st && document.body.contains(el)) draw();
  };
  await call({action: 'list'});
  if (!st) { close(); return; }
  el.addEventListener('mousedown', e => { if (e.target === el) close(); });
  el.addEventListener('click', async e => {
    const b = e.target.closest('[data-rc]'); if (!b || busy) return;
    const c = b.dataset.clip, a = b.dataset.rc;
    if (a === 'close') close();
    else if (a === 'retime') call({action: 'retime', clip: c, seconds: +el.querySelector(`[data-sec="${CSS.escape(c)}"]`).value});
    else if (a === 'remove' && await uiConfirm(`Remove the clip ${c}?\n\nUndo brings it back.`, 'Remove')) call({action: 'remove', clip: c});
    else if (a === 'reverse') { const n = await uiPrompt(`Name of the reversed copy of ${c}`, /open/i.test(c) ? c.replace(/open/i, m => m[0] === 'O' ? 'Close' : 'close') : c + '_back', '', 'Make it'); if (n) call({action: 'copy', clip: c, name: n.trim(), reverse: true}); }
    else if (a === 'undo') call({action: 'undo'});
  });
}
// the rigged model (Rig…) in the 3D view instead of the plain one, with its clips; per object, on this computer
const RIGVIEW = new Set(store('mp.rigview', []));
const rigGlb = j => j && j.rig && j.rig.glb ? j.rig.glb : null;
// the fur cards on or off in the 3D view (viewer.js keeps the choice); the button shows when the model has fur
function furBtn() { const b = $('vFur'); const has = !!(window.viewer && window.viewer.hasFur && window.viewer.hasFur()); b.hidden = !has; if (has) b.classList.toggle('on', window.viewer.fur()); }
$('vFur').onclick = () => { if (window.viewer) { window.viewer.fur(!window.viewer.fur()); furBtn(); } };
window.addEventListener('viewer-loaded', furBtn);
const RIGOFF = new Set();                                          // characters shown without the rig, this session
$('vRig').onclick = () => {
  const j = current(); if (!rigGlb(j)) return;
  if (isChar(j)) { RIGOFF.has(j.id) ? RIGOFF.delete(j.id) : RIGOFF.add(j.id); keys.view = null; renderView(); return; }
  RIGVIEW.has(j.id) ? RIGVIEW.delete(j.id) : RIGVIEW.add(j.id);
  try { localStorage.setItem('mp.rigview', JSON.stringify([...RIGVIEW])); } catch (e) { /* no storage */ }
  keys.view = null; renderView();
};
function renderView() {
  const j = current();
  // a character opens on its rig (the clips and the fur) unless it was switched off here
  const rig = rigGlb(j) && (RIGVIEW.has(j.id) || (isChar(j) && !RIGOFF.has(j.id))) && !VIEWV;          // the rig carries its own maps; parts are not in it
  $('vRig').hidden = !rigGlb(j); $('vRig').classList.toggle('on', !!rig);
  $('vRig').title = rig ? 'Back to the plain model' : 'The rigged model and its animation clips (made with Rig…)';
  const glb = rig ? fileUrl(j, rigGlb(j)) : j && j.files && j.files.glb ? fileUrl(j, j.files.glb) : null;
  if (VIEWV && (!j || VIEWV.id !== j.id)) viewOld(null);              // another object: back to the latest
  if (CMPV && (!j || CMPV.id !== j.id)) compareOld(null);
  if (window.viewer) {
    const msg = !j ? 'Select an object' : running(j) || j.status === 'queued' ? 'Running…' : 'This object has no 3D model';
    const partUrls = glb && !rig ? (j.parts || []).map(p => fileUrl(j, p.file)) : [];
    const vk = VIEWV ? 'old:' + VIEWV.id + ':' + VIEWV.n : (glb ? glb + '|' + partUrls.join('|') : msg);
    if (keys.view !== vk) {
      keys.view = vk; VIEWV ? window.viewer.show(VIEWV.glb, VIEWV.parts) : glb ? window.viewer.show(glb, partUrls) : window.viewer.clear(msg);
      if (CMPV && !VIEWV && glb) window.viewer.compare(CMPV.glb, CMPV.parts);     // the latest changed: the other stays beside it
    }
    window.viewer.info();                                  // the full viewer's chip, inspector and stats follow the object
  }
  const st = j ? stats(j) : [];
  const sh = st.map(x => `<span>${x}</span>`).join('');
  if (keys.vstats !== sh) { $('vstats').innerHTML = sh; $('vstats').hidden = !sh; keys.vstats = sh; }
  renderGallery(j); renderMaterial(j); renderLog(j); renderPrismTab(j); renderEdit(j); renderNotes(j); renderHistory(j); renderChar(j);
  const ch = isChar(j);                                    // a character has the Character tab instead of the Material tab
  if (keys.charTabs !== ch && sel !== 'master') {
    keys.charTabs = ch; $('tabChar').hidden = !ch; $('tabMat').hidden = ch;
    if (ch && vtab === 'mat') showTab('char'); else if (!ch && vtab === 'char') showTab('mat');
  }
  // master chat: the panel shows every object instead of one object's tabs
  const all = sel === 'master';
  if (keys.allMode !== all) {
    keys.allMode = all;
    document.querySelectorAll('#vtabs [data-tab]').forEach(b => b.hidden = all || (b.dataset.tab === 'prism' && !PRISM));
    keys.charTabs = null;                                  // Character / Material follow the object again on the next draw
    if (!PRISM && vtab === 'prism') showTab('mat');
    document.querySelectorAll('#view [data-pane]').forEach(p => p.hidden = all ? p.dataset.pane !== 'all' : p.dataset.pane !== vtab);
    window.dispatchEvent(new Event('resize'));
  }
  if (all) {
    const h = JOBS.length ? `<div class="gal">${JOBS.map(o => {
      const f = o.files || {}, src = f.preview || f.front || f.input;
      return `<figure class="ocard" data-open="${o.id}" style="cursor:pointer">${src ? `<img loading="lazy" src="${fileUrl(o, src)}" alt="">` : '<img alt="">'}<figcaption><b style="color:var(--ink)">${esc(o.name)}</b> · ${esc(statusText(o))}</figcaption></figure>`;
    }).join('')}</div>` : '<div class="empty">No objects yet</div>';
    if (keys.all !== h) { $('allpanel').innerHTML = h; keys.all = h; }
  }
}

// tabs of the right panel (remembered)
let vtab = localStorage.getItem('mp.vtab') || 'mat';
function showTab(t) {
  vtab = t; localStorage.setItem('mp.vtab', t);
  document.querySelectorAll('#vtabs [data-tab]').forEach(b => b.classList.toggle('on', b.dataset.tab === t));
  document.querySelectorAll('#view [data-pane]').forEach(p => p.hidden = p.dataset.pane !== t);
  if (t === 'log') { const pane = $('logpanel').parentElement; pane.scrollTop = pane.scrollHeight; }
  if (t === 'history' && typeof current === 'function' && current()) { keys.hist = null; renderHistory(current()); }
  window.dispatchEvent(new Event('resize'));
}
$('vtabs').addEventListener('click', e => { const b = e.target.closest('[data-tab]'); if (b) showTab(b.dataset.tab); });
showTab(vtab);

// ---------------- notes: on a prop (right panel, "Notes" tab) and on the app itself (left panel, "App notes")
let APP_NOTES = [], APP_NOTES_SHARED = false, noteFilter = 'open';
const KIND = {note: 'Note', bug: 'Bug', idea: 'Idea'};
// keep one draft per composer in localStorage so closing the window, redrawing, or restarting never loses text
const noteDraftKey = (scope, id) => scope === 'app' ? 'mp_note_draft_app' : (id ? `mp_note_draft_prop_${id}` : '');
function noteDraftGet(scope, id) {
  const k = noteDraftKey(scope, id);
  if (!k) return {text: '', kind: 'bug'};
  try {
    const d = JSON.parse(localStorage.getItem(k) || 'null');
    if (d && typeof d === 'object') return {text: String(d.text || ''), kind: KIND[d.kind] ? d.kind : 'bug'};
  } catch (e) { /* ignore bad or blocked storage */ }
  return {text: '', kind: 'bug'};
}
function noteDraftSet(scope, id, text, kind) {
  const k = noteDraftKey(scope, id);
  if (!k) return;
  try {
    const empty = scope === 'app' ? (!text && (!kind || kind === 'bug')) : !text;
    if (empty) localStorage.removeItem(k);
    else localStorage.setItem(k, JSON.stringify(scope === 'app' ? {text, kind: kind || 'bug'} : {text}));
  } catch (e) { /* no storage */ }
}
function noteDraftClear(scope, id) {
  const k = noteDraftKey(scope, id);
  if (k) try { localStorage.removeItem(k); } catch (e) { /* no storage */ }
}
function noteRows(list, scope) {
  const when = t => new Date(t).toLocaleString('en-GB', {day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'});
  return list.map(n => `<div class="nrow${n.done ? ' done' : ''}" data-note="${esc(n.id)}" data-scope="${scope}">
      <button class="nchk" data-ndone="${n.done ? 0 : 1}" title="${n.done ? 'Open again' : 'Done'}">${n.done ? '✓' : ''}</button>
      <div class="nbody">${scope === 'app' ? `<span class="nkind ${esc(n.kind)}">${KIND[n.kind] || 'Note'}</span>` : ''}<div class="ntext">${esc(n.text)}</div>
        <div class="nmeta">${esc(String(n.by || '').split(' / ').pop())} · ${when(n.t)}${n.edited ? ' · edited' : ''}</div></div>
      <span class="nacts"><button data-nedit title="Edit">✎</button><button data-ndel title="Remove">×</button></span></div>`).join('');
}
function noteComposer(scope, kinds, id = '') {
  return `<div class="ncomp" data-scope="${scope}" data-id="${esc(id)}">${kinds ? `<div class="nkinds">${['bug', 'idea', 'note'].map((k, i) => `<button data-nkind="${k}" class="${i === 0 ? 'on' : ''}">${KIND[k]}</button>`).join('')}</div>` : ''}
    <textarea placeholder="${scope === 'app' ? 'What should MenaProp do better? A bug, an idea…' : 'A note on this prop: something to fix, a decision, a request…'}" rows="3" maxlength="2000"></textarea>
    <div class="nbar"><span class="nhint">Ctrl+Enter adds it</span><button class="btn pri" data-nadd>Add note</button></div></div>`;
}
function renderNotes(j) {
  const open = j ? (j.notes || []).filter(n => !n.done).length : 0;
  $('tabNotes').innerHTML = 'Notes' + (open ? ` <b class="ncount">${open}</b>` : '');
  let h;
  if (!j) h = `<div class="empty">${/^asset:/.test(sel || '') ? 'Notes are kept on the app\'s objects. This asset is only in Prism.' : 'Select an object'}</div>`;
  else {
    const list = (j.notes || []).slice().sort((a, b) => (a.done - b.done) || (b.t - a.t));
    h = noteComposer('prop', false, j.id) + (list.length ? `<div class="nlist">${noteRows(list, 'prop')}</div>` : '<div class="empty" style="padding:18px 6px">No notes yet. The object\'s Claude sees the open ones.</div>');
  }
  const k = (j ? j.id : sel) + h;
  if (keys.notes !== k) {                         // keep what is being typed when the list redraws
    const ta = document.querySelector('#notespanel textarea'), same = keys.notesFor === (j && j.id);
    const draft = same && ta ? ta.value : (j ? noteDraftGet('prop', j.id).text : ''), focus = same && ta && document.activeElement === ta;
    $('notespanel').innerHTML = h; keys.notes = k; keys.notesFor = j && j.id;
    const nt = document.querySelector('#notespanel textarea');
    if (nt) { nt.value = draft; if (focus) nt.focus(); }
  }
}
function renderAppNotes() {
  const open = APP_NOTES.filter(n => !n.done).length;
  $('appNotesSub').textContent = open ? `${open} open · ${APP_NOTES_SHARED ? 'shared with the team' : 'on this computer'}` : 'Bugs and ideas for MenaProp';
  const box = document.getElementById('appNotesDlg');
  if (!box) return;
  const list = APP_NOTES.filter(n => noteFilter === 'all' || (noteFilter === 'open' ? !n.done : n.done)).slice().sort((a, b) => b.t - a.t);
  const pl = (PLAN || {}).plan, pend = pl ? pl.items.filter(x => x.decision === 'open').length : 0;
  const h = `<div class="nfil">${[['open', 'Open'], ['done', 'Done'], ['all', 'All']].map(([k, l]) => `<button data-nfil="${k}" class="${noteFilter === k ? 'on' : ''}">${l}<small>${k === 'all' ? APP_NOTES.length : APP_NOTES.filter(n => k === 'open' ? !n.done : n.done).length}</small></button>`).join('')}<button data-nfil="plan" class="${noteFilter === 'plan' ? 'on' : ''}" title="Claude reads the open notes and plans the work; you approve each item">Plan${pend ? `<small>${pend}</small>` : ''}</button>
      <span class="sp"></span>${noteFilter === 'plan' ? '' : '<button class="link" data-ncopy title="Copy the open notes as a list, e.g. to give them to Claude Code when working on the app">Copy open notes</button>'}</div>
    ${noteFilter === 'plan' ? planView() : `<div class="nlist">${list.length ? noteRows(list, 'app') : '<div class="empty" style="padding:18px 6px">Nothing here.</div>'}</div>`}`;
  const body = box.querySelector('.nbodyall');
  if (body.dataset.k !== h) { body.innerHTML = h; body.dataset.k = h; }
  const comp = box.querySelector('.ncomp'); if (comp) comp.hidden = noteFilter === 'plan';
}
// the plan from the open notes (app/notes_plan.py): Claude plans, the team approves / skips / comments on each item
let PLAN = null, planTick = 0;
const SIZE = {small: 'Small', medium: 'Medium', large: 'Large'};
async function planLoad(body) {
  try { PLAN = await api('/api/notes', body || {action: 'plan_get'}); }
  catch (err) { if (body) alert(err.message); }
  clearTimeout(planTick);
  if (PLAN && PLAN.busy && document.getElementById('appNotesDlg')) planTick = setTimeout(() => planLoad(), 2000);
  renderAppNotes();
}
function planView() {
  if (!PLAN) return '<div class="empty" style="padding:18px 6px">Reading the plan…</div>';
  const p = PLAN.plan, open = APP_NOTES.filter(n => !n.done), byId = Object.fromEntries(APP_NOTES.map(n => [n.id, n]));
  const head = `<div class="plhead">${PLAN.busy ? `<span class="plbusy"><i></i>${esc(PLAN.step || 'Claude is planning…')}</span>`
      : `<span>${p ? `Made ${esc(new Date(p.t).toLocaleString())} by ${esc(String(p.by || '').split(' / ').pop())} from ${p.notes.length} open note${p.notes.length === 1 ? '' : 's'}` : 'No plan yet.'}${p && open.some(n => !p.notes.includes(n.id)) ? ' · <b>newer notes are not in it</b>' : ''}</span>`}
    <span class="sp"></span>${p && p.items.some(x => x.decision === 'approved') ? '<button class="link" data-plcopy title="The approved items as a list, to give to Claude Code when working on the app">Copy the approved plan</button>' : ''}
    <button class="btn${p ? '' : ' pri'}" data-plmake${PLAN.busy || !open.length ? ' disabled' : ''} title="Claude reads the open notes and the app's files (it changes nothing; no credits, a few minutes)">${p ? 'Plan again' : 'Plan with Claude'}</button></div>
    ${PLAN.error ? `<div class="plerr">${esc(PLAN.error)}</div>` : ''}`;
  if (!p) return head + `<div class="empty" style="padding:18px 6px">${open.length ? `Claude reads the ${open.length} open note${open.length === 1 ? '' : 's'}, groups them into work items and says what each would take. You then approve or skip each item.` : 'Write some notes first.'}</div>`;
  const items = p.items.map((it, i) => `<div class="plit ${it.decision}" data-plit="${it.id}"><div class="plt"><b>${i + 1}. ${esc(it.title)}</b><span class="nkind ${esc(it.kind)}">${esc(KIND[it.kind] || it.kind)}</span><span class="plsz">${esc(SIZE[it.size] || it.size)}</span></div>
      <p>${esc(it.what)}</p>${it.why ? `<p class="plwhy">${esc(it.why)}</p>` : ''}
      ${(it.questions || []).length ? `<ul class="plq">${it.questions.map(q => `<li>${esc(q)}</li>`).join('')}</ul>` : ''}
      ${(it.notes || []).length ? `<details class="pln"><summary>${it.notes.length} note${it.notes.length === 1 ? '' : 's'}</summary>${it.notes.map(id => byId[id] ? `<div>${esc(byId[id].text)}</div>` : '').join('')}</details>` : ''}
      ${it.comment ? `<div class="plc">“${esc(it.comment)}”</div>` : ''}
      <div class="plb">${it.decision === 'open' ? `<button class="btn pri" data-pld="approved">Approve</button><button class="btn" data-pld="skipped">Skip</button>`
        : `<span class="pls">${it.decision === 'approved' ? 'Approved' : 'Skipped'}${it.decided_by ? ' by ' + esc(String(it.decided_by).split(' / ').pop()) : ''}</span><button class="link" data-pld="open">Undo</button>`}<button class="link" data-plcom>${it.comment ? 'Edit comment' : 'Comment'}</button></div></div>`).join('');
  const sk = (p.skipped || []).length ? `<details class="plskip"><summary>Not planned (${p.skipped.length})</summary>${p.skipped.map(x => `<div><b>${esc((byId[x.note] || {}).text || x.note)}</b><br>${esc(x.reason)}</div>`).join('')}</details>` : '';
  return head + (p.summary ? `<p class="plsum">${esc(p.summary)}</p>` : '') + `<div class="pllist">${items}</div>` + sk;
}
async function planClick(e) {
  if (e.target.closest('[data-plmake]')) {
    const open = APP_NOTES.filter(n => !n.done).length;
    if (!await uiConfirm(`Plan the ${open} open note${open === 1 ? '' : 's'} with Claude?\n\nClaude reads them and the app's files, changes nothing and spends no credits; it takes a few minutes. ${(PLAN || {}).plan ? 'The current plan and its decisions are replaced.' : ''}`, 'Plan')) return true;
    await planLoad({action: 'plan'}); return true;
  }
  if (e.target.closest('[data-plcopy]')) {
    try {
      const r = await api('/api/notes', {action: 'plan_text'});
      await navigator.clipboard.writeText(r.text); toast('<span>Approved plan copied</span>', 3000);
    } catch (err) { alert(err.message); }
    return true;
  }
  const row = e.target.closest('[data-plit]'); if (!row) return false;
  const it = PLAN.plan.items.find(x => x.id === row.dataset.plit); if (!it) return true;
  const d = e.target.closest('[data-pld]');
  if (d) { await planLoad({action: 'plan_decide', item: it.id, decision: d.dataset.pld}); return true; }
  if (e.target.closest('[data-plcom]')) {
    const v = await uiPrompt('Comment on this item\n\nWhat to change, or the answer to its questions. It goes with the item to whoever does the work.', it.comment || '', '', 'Save');
    if (v !== null) await planLoad({action: 'plan_decide', item: it.id, decision: it.decision, comment: v});
    return true;
  }
  return false;
}
function openAppNotes() {
  if (document.getElementById('appNotesDlg')) return;
  const el = document.createElement('div');
  el.className = 'dlg'; el.id = 'appNotesDlg';
  el.innerHTML = `<div class="dlgwin ndlg" role="dialog" aria-modal="true"><div class="nhead"><p class="dt">App notes</p><span class="nshare">${APP_NOTES_SHARED ? 'Shared with the team on the project drive' : 'On this computer (turn on sharing in the settings menu to share them)'}</span><button class="rbtn" data-nclose title="Close">×</button></div>
    ${noteComposer('app', true)}<div class="nbodyall"></div></div>`;
  document.body.appendChild(el);
  el.addEventListener('mousedown', e => { if (e.target === el) el.remove(); });
  el.addEventListener('keydown', e => { if (e.key === 'Escape') el.remove(); });
  const d = noteDraftGet('app'), comp = el.querySelector('.ncomp'), ta = comp.querySelector('textarea');
  ta.value = d.text;
  comp.querySelectorAll('[data-nkind]').forEach(b => b.classList.toggle('on', b.dataset.nkind === d.kind));
  renderAppNotes();
  ta.focus();
}
function noteEditDialog(note, kinds) {
  return new Promise(resolve => {
    const el = document.createElement('div');
    el.className = 'dlg'; el.id = 'noteEditDlg';
    const curKind = KIND[note.kind] ? note.kind : 'note';
    el.innerHTML = `<div class="dlgwin nedlg" role="dialog" aria-modal="true"><p class="dt">Edit note</p>
      ${kinds ? `<div class="nkinds">${['bug', 'idea', 'note'].map(k => `<button type="button" data-nkind="${k}" class="${k === curKind ? 'on' : ''}">${KIND[k]}</button>`).join('')}</div>` : ''}
      <textarea class="nedta" rows="5" maxlength="2000"></textarea>
      <div class="db"><span class="nhint">Ctrl+Enter saves</span><span class="sp"></span>
        <button type="button" class="hbtn" data-ne="cancel">Cancel</button>
        <button type="button" class="cta" data-ne="save">Save</button></div></div>`;
    document.body.appendChild(el);
    const ta = el.querySelector('textarea');
    ta.value = note.text || '';
    const close = val => { document.removeEventListener('keydown', onKey, true); el.remove(); resolve(val); };
    const save = () => {
      const text = ta.value;
      if (!text.trim()) { ta.focus(); return; }
      const kb = el.querySelector('[data-nkind].on');
      close({text, kind: kb ? kb.dataset.nkind : (note.kind || 'note')});
    };
    const onKey = e => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(null); }
      else if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); e.stopPropagation(); save(); }
    };
    document.addEventListener('keydown', onKey, true);
    el.addEventListener('mousedown', e => { if (e.target === el) close(null); });
    el.addEventListener('click', e => {
      const kb = e.target.closest('[data-nkind]');
      if (kb) { el.querySelectorAll('[data-nkind]').forEach(b => b.classList.toggle('on', b === kb)); return; }
      const b = e.target.closest('[data-ne]'); if (!b) return;
      if (b.dataset.ne === 'cancel') close(null);
      else if (b.dataset.ne === 'save') save();
    });
    ta.focus();
    ta.setSelectionRange(ta.value.length, ta.value.length);
  });
}
async function noteAct(scope, body) {
  const j = current();
  if (scope === 'app') { const r = await api('/api/notes', body); APP_NOTES = r.notes; renderAppNotes(); return; }
  if (!j) return;
  const r = await api(`/api/jobs/${j.id}/notes`, body); j.notes = r.notes; renderNotes(j);
}
async function noteClick(e) {
  const comp = e.target.closest('.ncomp');
  const kb = e.target.closest('[data-nkind]');
  if (kb && comp) {
    comp.dataset.kindPicked = '1';                   // the user chose the kind: the local model leaves it alone
    comp.querySelectorAll('[data-nkind]').forEach(b => b.classList.toggle('on', b === kb));
    noteDraftSet(comp.dataset.scope, comp.dataset.id, comp.querySelector('textarea').value, kb.dataset.nkind);
    return;
  }
  if (e.target.closest('[data-nclose]')) { document.getElementById('appNotesDlg').remove(); return; }
  const fb = e.target.closest('[data-nfil]'); if (fb) { noteFilter = fb.dataset.nfil; renderAppNotes(); if (noteFilter === 'plan') planLoad(); return; }
  if (e.target.closest('#appNotesDlg') && await planClick(e)) return;
  if (e.target.closest('[data-ncopy]')) {
    const txt = APP_NOTES.filter(n => !n.done).map(n => `- [${KIND[n.kind] || 'Note'}] ${n.text.replace(/\s*\n\s*/g, ' ')} (${String(n.by || '').split(' / ').pop()})`).join('\n');
    try { await navigator.clipboard.writeText(txt || '(no open notes)'); toast('<span>Open notes copied</span>', 3000); } catch (err) { alert(txt); }
    return;
  }
  try {
    if (e.target.closest('[data-nadd]')) {
      const ta = comp.querySelector('textarea'), kind = (comp.querySelector('[data-nkind].on') || {}).dataset;
      const text = ta.value, scope = comp.dataset.scope, id = comp.dataset.id, kindVal = kind ? kind.nkind : 'note';
      if (!text.trim()) { ta.focus(); return; }
      ta.value = '';                                   // cleared first: the list redraw keeps whatever is in the box
      noteDraftClear(scope, id);
      const auto = scope === 'app' && LOCAL_LLM && comp.dataset.kindPicked !== '1';   // left on the default: sort it
      delete comp.dataset.kindPicked;
      try { await noteAct(scope, {action: 'add', text, kind: kindVal, ...(auto ? {auto_kind: true} : {})}); if (auto) setTimeout(refresh, 4000); }
      catch (err) {
        noteDraftSet(scope, id, text, kind ? kind.nkind : '');
        const t2 = document.querySelector(`.ncomp[data-scope="${scope}"] textarea`); if (t2 && !t2.value) t2.value = text;
        throw err;
      }
      const t3 = document.querySelector(`.ncomp[data-scope="${scope}"] textarea`); if (t3) t3.focus(); return;
    }
    const row = e.target.closest('[data-note]'); if (!row) return;
    const id = row.dataset.note, scope = row.dataset.scope;
    if (e.target.closest('[data-ndone]')) return noteAct(scope, {action: 'done', id, done: e.target.closest('[data-ndone]').dataset.ndone === '1'});
    if (e.target.closest('[data-ndel]')) { if (await uiConfirm('Remove this note?', 'Remove')) await noteAct(scope, {action: 'delete', id}); return; }
    if (e.target.closest('[data-nedit]')) {
      const cur = (scope === 'app' ? APP_NOTES : (current() || {}).notes || []).find(n => n.id === id);
      if (!cur) return;
      const v = await noteEditDialog(cur, scope === 'app');
      if (v) await noteAct(scope, {action: 'edit', id, text: v.text, kind: v.kind});
    }
  } catch (err) { alert(err.message); }
}
['notespanel'].forEach(id => $(id).addEventListener('click', noteClick));
document.addEventListener('click', e => { if (e.target.closest('#appNotesDlg')) noteClick(e); });
document.addEventListener('input', e => {
  const ta = e.target.closest && e.target.closest('.ncomp textarea');
  if (!ta) return;
  const comp = ta.closest('.ncomp'), kb = comp.querySelector('[data-nkind].on');
  noteDraftSet(comp.dataset.scope, comp.dataset.id, ta.value, kb ? kb.dataset.nkind : '');
});
document.addEventListener('keydown', e => {
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && e.target.closest && e.target.closest('.ncomp textarea')) {
    e.preventDefault(); e.target.closest('.ncomp').querySelector('[data-nadd]').click();
  }
});
$('appNotesBtn').onclick = openAppNotes;
// ---------------- History: every finished change is a version (app/versions.py); view one in 3D, bring one back
const BY = {you: 'You', claude: 'Claude', app: 'App'};
function viewOld(v) {                    // v: {id, n, label, glb, parts} or null for the latest
  VIEWV = v; keys.view = null; keys.hist = null;
  if (v) CMPV = null;
  oldBars();
  renderView();
}
// History: Compare. The version in use stays where it is and the chosen one stands beside it (to the right)

function compareOld(v) {                 // v: {id, n, label, glb, parts} or null to stop comparing
  CMPV = v; keys.hist = null;
  if (v && VIEWV) { VIEWV = null; keys.view = null; renderView(); }
  oldBars();
  if (window.viewer) window.viewer.compare(v ? v.glb : null, v ? v.parts : []);
  renderHistory(current());
}
function oldBars() {
  const v = VIEWV || CMPV;
  for (const id of ['vOld', 'fvOld']) {
    const bar = $(id); bar.hidden = !v;
    if (v) bar.querySelector('span').textContent = VIEWV ? `Viewing v${String(v.n).padStart(3, '0')} · ${v.label}`
      : `Left: in use · right: v${String(v.n).padStart(3, '0')} · ${v.label}`;
    if (v) bar.querySelector('button').textContent = VIEWV ? 'Back to the latest' : 'Stop comparing';
  }
}
async function histLoad(j, force) {
  const k = j.id + '|' + (j.versions_n || 0) + '|' + (j.finished || 0);
  if (!force && HIST.key === k) return;
  HIST.key = k;
  try { HIST.data = await api(`/api/jobs/${j.id}/versions`, {action: 'list'}); HIST.for = j.id; }
  catch (e) { HIST.data = {error: e.message}; HIST.for = j.id; }
  keys.hist = null; renderHistory(current());
}
function sizeText(b) {
  if (b < 1048576) return b < 1024 ? b + ' B' : Math.max(1, Math.round(b / 1024)) + ' KB';
  return (b < 10485760 ? (b / 1048576).toFixed(1) : Math.round(b / 1048576)) + ' MB';
}
function renderHistory(j) {
  const pane = $('histpanel');
  if (REMOTE) { pane.innerHTML = '<div class="empty">The history is on the PC.</div>'; return; }
  if (!j) { pane.innerHTML = '<div class="empty">Select an object</div>'; return; }
  if (j.away) { keys.hist = null; pane.innerHTML = `<div class="empty">The history is on ${esc(j.home)}. "Work on it here…" in the object's menu shows its versions and brings the ones you pick.</div>`; return; }
  if (vtab === 'history') histLoad(j);
  const d = HIST.for === j.id ? HIST.data : null, busy = running(j) || j.status === 'queued';
  const parts = j.parts || [];
  const k = j.id + JSON.stringify(d) + JSON.stringify(parts) + (VIEWV ? VIEWV.n : '') + '|' + (CMPV ? CMPV.n : '') + busy;
  if (keys.hist === k) return;
  keys.hist = k;
  const done = !!(j.files || {}).glb;
  const ph = (parts.length || done) ? `<div class="hsec">Separate parts <small>own material, not baked; in the 3D view, Unity and Prism</small>${done ? `<button class="link hadd" data-padd${busy ? ' disabled' : ''} title="A glass, a light, a plain piece… as .glb, .fbx or .obj, in the same place and scale as the low-poly. Or ask the object's Claude to make one.">Add part…</button>` : ''}</div>
    <div class="hparts">${parts.map(p => `<div class="hpart"><b>${esc(p.name)}</b><small>${esc(p.kind || '')}${p.label && p.label !== p.name ? ' · ' + esc(p.label) : ''} · ${esc(BY[p.by] || p.by || '')}</small><button class="link" data-premove="${esc(p.name)}"${busy ? ' disabled' : ''}>Remove</button></div>`).join('')}</div>` : '';
  let body;
  if (!d) body = '<div class="empty">Reading the history…</div>';
  else if (d.error) body = `<div class="empty">${esc(d.error)}</div>`;
  else if (!d.versions.length) body = `<div class="empty">No versions yet. From the next change on (a material, a re-run, your edit, a change the object's Claude makes) every result is kept here.</div>`;
  else body = `<div class="hlist">${d.versions.map(v => `<div class="hver${v.current ? ' cur' : ''}${VIEWV && VIEWV.n === v.n ? ' viewing' : ''}">
      ${v.thumb ? `<img src="${fileUrl(j, v.thumb)}" alt="" loading="lazy" data-zoom>` : '<span class="ph"></span>'}
      <div class="hmeta"><div><b>v${String(v.n).padStart(3, '0')}</b>${v.current ? ' <span class="htag">In use</span>' : ''}${v.pinned ? ' <span class="htag pin">Kept</span>' : ''}</div>
        <div class="hlabel">${esc(v.label)}</div><small>${esc(BY[v.by] || v.by || '')} · ${ago(v.t)} · <span title="What this version added to the history; files it shares with other versions are kept once">+${sizeText(v.size)}</span></small></div>
      <div class="hacts">${v.here === false ? `<button class="btn" data-hfetch="${v.n}" title="This version stayed on the project drive when the object came here"${v.fetch === null ? ' disabled' : ''}>${v.fetch === null ? 'On the project drive (not connected)' : 'Bring from the drive · ' + sizeText(v.fetch)}</button>` : `<button class="btn" data-hview="${v.n}" title="Show it in the 3D view (made on the first look, a few seconds)">View</button>${v.current ? '' : `<button class="btn${CMPV && CMPV.n === v.n ? ' on' : ''}" data-hcmp="${v.n}" title="Beside the version in use, in the same 3D view (same light and turntable)">${CMPV && CMPV.n === v.n ? 'Comparing' : 'Compare'}</button>`}${v.current ? '' : `<button class="btn" data-hrestore="${v.n}"${busy ? ' disabled' : ''} title="Make it the object's result again (the current one stays in the history)">Bring back</button>`}`}
        <button class="link" data-hpin="${v.n}" data-on="${v.pinned ? 0 : 1}" title="${v.pinned ? 'Let it go when it gets old' : 'Never remove it'}">${v.pinned ? 'Unpin' : 'Pin'}</button></div></div>`).join('')}</div>
    <div class="hfoot">The newest ${d.keep} versions and the pinned ones are kept. The history takes ${sizeText(d.disk || 0)}: a file that did not change is kept once, so a change that leaves the model and its maps as they were adds almost nothing.${d.freed ? ` ${sizeText(d.freed)} freed just now.` : ''}</div>`;
  pane.innerHTML = ph + body;
}
$('histpanel').addEventListener('click', async e => {
  const j = current(); if (!j) return;
  const b = e.target.closest('button'); if (!b || b.disabled) return;
  try {
    if (b.dataset.hview) {
      const n = +b.dataset.hview;
      if (VIEWV && VIEWV.n === n) { viewOld(null); return; }
      b.disabled = true; b.textContent = 'Making…';
      const r = await api(`/api/jobs/${j.id}/versions`, {action: 'view', n});
      const v = HIST.data.versions.find(x => x.n === n) || {label: ''};
      viewOld({id: j.id, n, label: v.label, glb: fileUrl(j, r.glb), parts: r.parts.map(p => fileUrl(j, p))});
    } else if (b.dataset.hcmp) {
      const n = +b.dataset.hcmp;
      if (CMPV && CMPV.n === n) { compareOld(null); return; }
      b.disabled = true; b.textContent = 'Making…';
      const r = await api(`/api/jobs/${j.id}/versions`, {action: 'view', n});
      const v = HIST.data.versions.find(x => x.n === n) || {label: ''};
      compareOld({id: j.id, n, label: v.label, glb: fileUrl(j, r.glb), parts: r.parts.map(p => fileUrl(j, p))});
    } else if (b.dataset.hrestore) {
      const n = +b.dataset.hrestore;
      if (!await uiConfirm(`Bring back v${String(n).padStart(3, '0')}?\n\nIts low-poly, maps, parts and material values become the object's result again (free, a few seconds). What it is now stays in the history.`, 'Bring back')) return;
      b.disabled = true; b.textContent = 'Bringing back…';
      HIST.data = await api(`/api/jobs/${j.id}/versions`, {action: 'restore', n}); HIST.for = j.id;
      viewOld(null); stick = true; await refresh();
    } else if (b.dataset.hfetch) {
      b.disabled = true; b.textContent = 'Bringing…';
      HIST.data = await api(`/api/jobs/${j.id}/versions`, {action: 'fetch', n: +b.dataset.hfetch}); HIST.for = j.id; keys.hist = null; renderHistory(j);
    } else if (b.dataset.hpin) {
      HIST.data = await api(`/api/jobs/${j.id}/versions`, {action: 'pin', n: +b.dataset.hpin, on: b.dataset.on === '1'}); HIST.for = j.id; keys.hist = null; renderHistory(j);
    } else if ('padd' in b.dataset) {
      partDialog(j);
    } else if (b.dataset.premove) {
      if (!await uiConfirm(`Remove the part "${b.dataset.premove}"?\n\nIt leaves the 3D view, Unity and Prism; it stays in the earlier versions.`, 'Remove')) return;
      await api(`/api/jobs/${j.id}/parts`, {action: 'remove_part', name: b.dataset.premove}); stick = true; await refresh();
    }
  } catch (err) { alert(err.message); keys.hist = null; renderHistory(j); }
});
// "Variations…": new objects from this one, each with another material (server: variants_act). No credits.
// the Higgsfield image an object was made from: its prompt (editable), settings and references, kept in input/source;
// "Make the image" is paid on Higgsfield (the price is on the button, and asked once more); an image made that way can
// make this object again or start a new one, each through the usual paid card in the chat.
async function hfSourceDialog(j) {
  if (document.getElementById('hfsDlg')) return;
  const el = document.createElement('div');
  el.className = 'dlg'; el.id = 'hfsDlg';
  el.innerHTML = `<div class="dlgwin hfsdlg" role="dialog" aria-modal="true"><div class="nhead"><p class="dt">Higgsfield prompt</p><span class="nshare">${esc(j.name)}</span><button class="rbtn" data-h="close" title="Close">×</button></div><div class="hfsbody"><div class="msg">Reading the source image from Higgsfield…</div></div></div>`;
  document.body.appendChild(el);
  const body = el.querySelector('.hfsbody');
  let src = null, price = null, busy = false, looks = null, showPieces = false;
  const getLooks = async () => looks || (looks = (await api('/api/clean', {action: 'looks'})).looks || []);
  const close = () => { if (busy) return; el.remove(); document.removeEventListener('keydown', key, true); };
  const key = e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); } };
  document.addEventListener('keydown', key, true);
  const draw = keepText => {
    const ta = body.querySelector('textarea'), text = keepText && ta ? ta.value : ((src.made || []).slice(-1)[0] || {}).prompt || src.prompt || '';
    const set = Object.entries(src.params || {}).map(([k, v]) => `${k.replace('_', ' ')} ${v}`).join(' · ');
    body.innerHTML = `<div class="hfsrow"><figure><img src="${fileUrl(j, (j.files || {}).input || j.image || '')}" data-zoom alt=""><figcaption>The source image</figcaption></figure>
        ${(src.refs || []).map(r => r.file ? `<figure><img src="${fileUrl(j, r.file)}" data-zoom alt=""><figcaption>Reference</figcaption></figure>` : '').join('')}</div>
      <label class="hfsl">Prompt <small>${esc(src.model || '?')}${set ? ' · ' + esc(set) : ''} · the same references</small></label>
      <div class="hfspresets"><button type="button" class="link" data-h="look" data-l="clay">Clay render prompt</button><button type="button" class="link" data-h="look" data-l="flatten">Flatten prompt</button><button type="button" class="link" data-h="pieces"${showPieces ? '' : ' hidden'}>Find the pieces</button><span class="hfs-st" hidden><span class="spin"></span> Claude is finding the pieces…</span></div>
      <textarea class="hfsta" spellcheck="false">${esc(text)}</textarea>
      <div class="hfsbar"><button class="link" data-h="orig" title="Put the source image's own prompt back">Original prompt</button><span class="sp"></span>
        <button class="btn pri" data-h="make"${busy ? ' disabled' : ''}>${busy ? 'Making the image…' : 'Make the image' + (price != null ? ` · ${price} credits` : '')}</button></div>
      ${(src.made || []).length ? `<div class="hfsl">Made from the prompt</div><div class="hfsmade">${src.made.slice().reverse().map(m => `<div class="hfsm"><img src="${fileUrl(j, m.file)}" data-zoom alt="" title="${esc(m.prompt)}">
        <div class="hfsmb"><button class="btn" data-h="revise" data-f="${esc(m.file)}" title="This object's model is made again from this image (a paid Tripo job; a card in the chat asks first)">Remake this object</button><button class="btn" data-h="new" data-f="${esc(m.file)}" title="A new object of its own from this image (a paid Tripo job; a card in the chat asks first)">New object…</button><button class="link" data-h="use" data-p="${esc(m.prompt)}">Use its prompt</button></div></div>`).join('')}</div>` : ''}
      <div class="det">Kept in the object's folder: input/source (the prompt, the references, every image made here with its prompt).</div>`;
  };
  try {
    src = await api(`/api/jobs/${j.id}/hfsource`, {action: 'read'});
    if (!el.isConnected) return;
    draw(false);
    api(`/api/jobs/${j.id}/hfsource`, {action: 'price'}).then(r => { price = r.price; if (el.isConnected && !busy) { const b = body.querySelector('[data-h="make"]'); if (b && price != null) b.textContent = `Make the image · ${price} credits`; } }).catch(() => {});
  } catch (err) { body.innerHTML = `<div class="msg">${esc(err.message)}</div>`; return; }
  el.addEventListener('mousedown', e => { if (e.target === el) close(); });
  el.addEventListener('click', async e => {
    const b = e.target.closest('[data-h]'); if (!b || b.disabled) return;
    const h = b.dataset.h, ta = body.querySelector('textarea');
    if (h === 'close') { close(); return; }
    if (h === 'orig') { ta.value = src.prompt || ''; return; }
    if (h === 'use') { ta.value = b.dataset.p; ta.focus(); return; }
    if (h === 'look') {
      try {
        const ls = await getLooks(), lk = ls.find(x => x.id === b.dataset.l);
        if (lk && ta) { ta.value = lk.prompt; ta.focus(); }
        showPieces = b.dataset.l === 'flatten';
        const pb = body.querySelector('[data-h="pieces"]'); if (pb) pb.hidden = !showPieces;
      } catch (err) { alert(err.message); }
      return;
    }
    if (h === 'pieces') {
      const srcFile = (j.files || {}).input || j.image || '';
      const st = body.querySelector('.hfs-st'), mk = body.querySelector('[data-h="make"]');
      busy = true; b.disabled = true; if (mk) mk.disabled = true; if (st) st.hidden = false;
      try {
        const r = await api('/api/clean', {action: 'pieces', job: j.id, file: srcFile});
        if (ta && r.line) ta.value = ta.value.replace(/\n*Pieces of this object[^\n]*\s*$/i, '').trim() + '\n\n' + r.line;
      } catch (err) { alert(err.message); }
      finally { busy = false; b.disabled = false; if (mk) mk.disabled = false; if (st) st.hidden = true; }
      return;
    }
    if (h === 'make') {
      const prompt = ta.value.trim();
      if (!prompt) { alert('Write the prompt.'); return; }
      if (!await uiConfirm(`Make a new image on Higgsfield?\n\n${src.model}${price != null ? `, about ${price} credits` : ''}, with the same settings and references and this prompt. It takes a minute or two; the image is kept in the object's folder.`, 'Spend credits')) return;
      busy = true; draw(true);
      try { src = await api(`/api/jobs/${j.id}/hfsource`, {action: 'make', prompt}); busy = false; draw(false); }
      catch (err) { busy = false; draw(true); alert(err.message); }
      return;
    }
    if (h === 'revise' || h === 'new') {
      let name = '';
      if (h === 'new') { name = await uiPrompt('Name of the new object\n\nLetters, digits and _ only.', j.name + '_v2', 'Name', 'Continue'); if (!name) return; }
      try {
        await api(`/api/jobs/${j.id}/hfsource`, {action: 'use', how: h, file: b.dataset.f, name});
        busy = false; close(); stick = true; refresh();
        toast('<span>A card in the chat asks before the paid Tripo job</span>', 5000);
      } catch (err) { alert(err.message); }
    }
  });
}
async function variantDialog(j) {
  if (document.getElementById('varDlg')) return;
  let info;
  try { [info] = await Promise.all([api(`/api/jobs/${j.id}/variants`, {action: 'info'}), loadLooks()]); } catch (err) { alert(err.message); return; }
  const slug = s => s.replace(/[^A-Za-z0-9]+/g, '_').replace(/^_+|_+$/g, '').toLowerCase().slice(0, 20);
  const opts = info.presets.map(p => ({kind: p.kind, label: p.label, thumb: ''}))
    .concat(LOOKS.map(l => ({kind: 'look:' + l.id, label: l.name, thumb: l.thumb})));
  const el = document.createElement('div');
  el.className = 'dlg'; el.id = 'varDlg';
  el.innerHTML = `<div class="dlgwin pdlg" role="dialog" aria-modal="true"><p class="dt">Variations of ${esc(j.name)}</p>
    <p class="pdesc">Each one becomes its own object (and its own Prism asset, beside this one) with the same model and bake and another material: seconds each, no credits. Each copy takes about ${sizeText(info.bytes)} on disk.</p>
    <div class="vrows">${opts.map((o, i) => `<label class="vrow"><input type="checkbox" data-vi="${i}">${o.thumb ? `<img src="${o.thumb}" alt="">` : '<span class="ph"></span>'}<span class="vl">${esc(o.label)}${o.kind.startsWith('look:') ? ' <small>saved look</small>' : ''}</span>
      <input class="vn" data-vn="${i}" value="${esc((j.name + '_' + slug(o.label)).slice(0, 60))}" spellcheck="false"></label>`).join('')}</div>
    ${LOOKS.length ? '' : '<p class="pdesc"><small>Saved looks show here too: Material tab → Designer sliders → "+ Save this look".</small></p>'}
    <p class="err" id="vErr"></p>
    <div class="tfoot"><span class="sp"></span><button class="btn" data-vclose>Cancel</button><button class="btn pri" data-vok disabled>Make</button></div></div>`;
  document.body.appendChild(el);
  const picked = () => [...el.querySelectorAll('[data-vi]:checked')].map(c => ({kind: opts[+c.dataset.vi].kind, name: el.querySelector(`[data-vn="${c.dataset.vi}"]`).value.trim()}));
  el.addEventListener('change', () => { const n = picked().length; const ok = el.querySelector('[data-vok]'); ok.disabled = !n; ok.textContent = n > 1 ? `Make ${n}` : 'Make'; });
  el.addEventListener('keydown', e => { if (e.key === 'Escape') el.remove(); });
  el.addEventListener('click', async e => {
    if (e.target === el || e.target.closest('[data-vclose]')) { el.remove(); return; }
    const ok = e.target.closest('[data-vok]'); if (!ok || ok.disabled) return;
    const items = picked(), bad = items.find(x => !/^[A-Za-z0-9_]{1,60}$/.test(x.name));
    if (bad) { el.querySelector('#vErr').textContent = `"${bad.name}": letters, digits and _ only.`; return; }
    ok.disabled = true; ok.textContent = 'Copying…';
    try {
      const r = await api(`/api/jobs/${j.id}/variants`, {action: 'make', items});
      el.remove(); stick = true; await refresh();
      toast(`<span>Made <b>${esc(r.made.join(', '))}</b> · their materials are running now</span>`, 7000);
    } catch (err) { el.querySelector('#vErr').textContent = err.message; ok.disabled = false; ok.textContent = 'Make'; }
  });
}
// "Add part…": a separate part from a file of this computer (the same as the object's Claude does with add_part)
function partDialog(j) {
  if (document.getElementById('partDlg')) return;
  const el = document.createElement('div');
  el.className = 'dlg'; el.id = 'partDlg';
  el.innerHTML = `<div class="dlgwin pdlg" role="dialog" aria-modal="true"><p class="dt">Add a separate part</p>
    <p class="pdesc">A piece with its own material that is not baked: a glass, a light, a plain piece. It must be in the same place and scale as the low-poly (made from <b>${esc(j.name)}_low.fbx</b> in Blender). It shows in the 3D view and goes to Unity and Prism as its own mesh.</p>
    <label class="tfile pfile"><input type="file" accept=".glb,.fbx,.obj" hidden><b>Choose a .glb, .fbx or .obj file</b><small id="pFileName">or drop it here</small></label>
    <div class="prow"><label class="f">Name<input id="pName" maxlength="40" placeholder="glass" autocomplete="off"></label>
      <label class="f">Kind<select id="pKind" data-native><option value="glass">Glass (clear, see-through)</option><option value="emissive">Light (glowing)</option><option value="colour">Plain colour</option><option value="own">Its own material</option></select></label></div>
    <p class="err" id="pErr"></p>
    <div class="tfoot"><span class="sp"></span><button class="btn" data-pclose>Cancel</button><button class="btn pri" data-pok disabled>Add</button></div></div>`;
  document.body.appendChild(el);
  let file = null;
  const take = f => {
    if (!f || !/\.(glb|fbx|obj)$/i.test(f.name)) { el.querySelector('#pErr').textContent = 'Pick a .glb, .fbx or .obj file.'; return; }
    file = f; el.querySelector('#pFileName').textContent = f.name + ' · ' + (f.size / 1048576).toFixed(1) + ' MB';
    const nm = el.querySelector('#pName');
    if (!nm.value) nm.value = f.name.replace(/\.[^.]+$/, '').replace(/^.*?_(?=glass|cam)/i, '').replace(/[^A-Za-z0-9_]+/g, '_').slice(0, 40) || 'part';
    if (/glass|cam/i.test(f.name)) el.querySelector('#pKind').value = 'glass';
    el.querySelector('[data-pok]').disabled = false;
  };
  el.addEventListener('change', e => { if (e.target.type === 'file') take(e.target.files[0]); });
  el.addEventListener('dragover', e => e.preventDefault());
  el.addEventListener('drop', e => { e.preventDefault(); take(e.dataTransfer.files[0]); });
  el.addEventListener('keydown', e => { if (e.key === 'Escape') el.remove(); });
  el.addEventListener('click', async e => {
    if (e.target === el || e.target.closest('[data-pclose]')) { el.remove(); return; }
    const ok = e.target.closest('[data-pok]'); if (!ok || !file) return;
    const name = el.querySelector('#pName').value.trim();
    if (!/^[A-Za-z0-9_]{1,40}$/.test(name)) { el.querySelector('#pErr').textContent = 'The name: letters, digits and _ only (e.g. glass).'; return; }
    ok.disabled = true; ok.textContent = 'Adding…';
    const data = await new Promise(res => { const r = new FileReader(); r.onload = () => res(r.result); r.readAsDataURL(file); });
    try {
      await api(`/api/jobs/${j.id}/parts`, {action: 'add_part', name, kind: el.querySelector('#pKind').value, upload: data, filename: file.name, label: 'Part added: ' + name});
      el.remove(); stick = true; await refresh(); toast(`<span>Part <b>${esc(name)}</b> added · a new version is in the History</span>`, 5000);
    } catch (err) { el.querySelector('#pErr').textContent = err.message; ok.disabled = false; ok.textContent = 'Add'; }
  });
}
['vOld', 'fvOld'].forEach(id => $(id).addEventListener('click', e => { if (e.target.closest('[data-vlatest]')) { if (CMPV) compareOld(null); else viewOld(null); } }));
function renderGallery(j) {
  let h = '<div class="empty">Select an object</div>';
  if (j) {
    const f = j.files || {};
    // with a "before" the front render and it share the first row, so the material change reads side by side
    const items = (f.before ? [['front', 'Render (front)'], ['before', 'Before the last change'], ['preview', 'Render (3/4)']]
                            : [['preview', 'Render (3/4)'], ['front', 'Render (front)']]).concat([['sheet', 'Low-poly shape'], ['input', 'Concept image'], ['idmap_preview', 'ID map (overlay)'], ['idmap', 'ID map'], ['maps', 'Unity maps', 'wide']])
      .filter(([k]) => f[k]);
    // Tripo's four views (the four-views route): their own row on top, also while the run is still going
    const mv = [['mv_front', 'Front'], ['mv_left', 'Left'], ['mv_back', 'Back'], ['mv_right', 'Right']].filter(([k]) => f[k]);
    const mvRow = mv.length ? `<div class="mvrow"><b>Tripo's four views</b><div>${mv.map(([k, t]) => `<figure><img loading="lazy" src="${fileUrl(j, f[k])}" data-zoom alt=""><figcaption>${t}</figcaption></figure>`).join('')}</div></div>` : '';
    h = items.length || mvRow ? mvRow + `<div class="gal">${items.map(([k, t, c]) => `<figure class="${c || ''}"><img loading="lazy" src="${fileUrl(j, f[k])}" data-zoom alt=""><figcaption>${t}</figcaption></figure>`).join('')}</div>`
                     : `<div class="empty">${running(j) || j.status === 'queued' ? 'Running…' : 'No images'}</div>`;
  }
  if (keys.gal !== h) { $('gallery').innerHTML = h; keys.gal = h; }
}

// ---------------- a character (four-legged animal, 2026-12-09): the Character tab. Steps model -> check -> rig ->
// clips -> reference videos -> Unity; each next step comes as a card in the conversation (app/character.py).
const isChar = j => !!(j && j.kind === 'character');
const CHAR_STEPS = [['model', 'Model'], ['check', 'Check'], ['rig', 'Rig'], ['fur', 'Fur'], ['clips', 'Clips'], ['videos', 'Reference videos'], ['unity', 'Unity']];
function charStepState(j, c, k) {
  const order = CHAR_STEPS.map(s => s[0]), at = c.step === 'done' ? order.length : order.indexOf(c.step);
  const i = order.indexOf(k);
  if (k === 'model') return j.status === 'failed' && c.step === 'model' ? 'bad' : ['queued', 'tripo', 'waiting'].includes(j.status) ? (j.status === 'waiting' ? 'wait' : 'run') : 'ok';
  if (k === 'check' && c.source === 'prism') return 'off';
  if (k === 'check') return c.check ? (c.check.ok ? 'ok' : 'bad') : (j.status === 'pipeline' ? 'run' : 'todo');
  if (k === 'rig') return c.rig ? (c.rig.ok ? 'ok' : (c.busy && c.step === 'rig' ? 'run' : 'bad')) : (c.busy && c.step === 'rig' ? 'run' : 'todo');
  if (k === 'fur') { const f = c.fur || {}; return !f.on ? 'off' : f.done ? 'ok' : c.busy && /^Fur|groom/i.test(c.busy) ? 'run' : (f.groom || f.images) ? 'wait' : 'todo'; }
  if (k === 'clips') return (c.clips || []).length ? ((c.clips || []).every(x => x.ok) ? 'ok' : 'bad') : (c.busy && c.step === 'clips' ? 'run' : 'todo');
  if (k === 'videos') return c.video === 'none' && !(c.videos || []).length ? 'off' : (c.videos || []).length ? ((c.videos || []).every(x => x.file) ? 'ok' : 'bad') : (c.busy && c.step === 'videos' ? 'run' : 'todo');
  if (k === 'unity') return !c.unity && !c.unity_result ? 'off' : c.unity_result ? (c.unity_result.tested === false ? 'ok' : c.unity_result.ok ? 'ok' : 'bad') : (c.busy && c.step === 'unity' ? 'run' : 'todo');
  return i < at ? 'ok' : 'todo';
}
const CHAR_MARK = {ok: '✓', bad: '!', run: '…', todo: '·', off: '–', wait: '?'};
function renderChar(j) {
  if (!isChar(j)) { if (keys.char !== '') { $('charpanel').innerHTML = ''; keys.char = ''; } return; }
  const c = j.character || {}, f = rel => fileUrl(j, rel), fromPrism = c.source === 'prism', imp = j.imported || {};
  const pics = (list, n) => `<div class="gal">${(list || []).slice(0, n || 12).map(p => `<figure><img loading="lazy" data-zoom src="${f(p)}" alt=""><figcaption>${esc(p.split('/').pop().replace(/\.jpg$/, '').replace(/_/g, ' '))}</figcaption></figure>`).join('')}</div>`;
  let h = `<div class="charsteps">${CHAR_STEPS.map(([k, l]) => { const s = charStepState(j, c, k); return `<span class="cs ${s}" title="${s}"><i>${CHAR_MARK[s]}</i>${l}</span>`; }).join('')}</div>`;
  if (c.busy) h += `<div class="charbusy"><span class="dot"></span>${esc(c.busy)} <button class="link" data-char="stop">Stop</button></div>`;
  if (c.error) h += `<div class="warnbox">${esc(c.error)}</div>`;
  if (fromPrism) h += `<p class="meta">Brought in from Prism as it is: ${esc(imp.asset_path || '')} · ${esc(imp.rig_product || '')} ${esc(imp.rig_version || '')}${imp.anim_product ? ' · ' + esc(imp.anim_product) + ' ' + esc(imp.anim_version || '') : ''}. Rig, fur and clips are made there; nothing is made again here.</p>`;
  else h += `<div class="charopts"><label class="f">Animal (for the video prompts)<input id="chAnimal" value="${esc(c.animal || '')}" placeholder="red fox"></label>
    <label class="f">Reference videos<select id="chVideo">${[['local', 'On this computer (ComfyUI, free)'], ['higgsfield', 'Higgsfield (paid)'], ['none', 'None']].map(([v, l]) => `<option value="${v}"${c.video === v ? ' selected' : ''}>${l}</option>`).join('')}</select></label>
    <label class="f">Unity<select id="chUnity"><option value="1"${c.unity ? ' selected' : ''}>Put it into Unity</option><option value="0"${c.unity ? '' : ' selected'}>Not now</option></select></label></div>`;
  // check
  if (c.check) {
    const k = c.check;
    h += `<h4 class="chh">Check <small>${k.faces ? k.faces.toLocaleString('en-US') + ' faces · ' : ''}${k.ok ? 'passes the pose rules' : 'does not pass'}</small></h4>
      <ul class="chchecks">${k.checks.map(x => `<li class="${x.ok ? 'ok' : x.must ? 'bad' : 'warn'}" title="${esc(x.text)}"><i>${x.ok ? '✓' : x.must ? '✕' : '!'}</i>${esc(x.name)}<small>${esc(x.text)}</small></li>`).join('')}</ul>${pics(k.pictures, 4)}`;
    if (!k.ok && !c.rig) h += `<div class="btns"><button class="btn" data-char="rig">Rig anyway</button></div>`;
  }
  // rig
  if (c.rig || (c.check && c.check.ok)) {
    const r = c.rig || {};
    h += `<h4 class="chh">Rig <small>${r.ok ? `${r.bones} bones${r.ears ? ', ' + r.ears + ' in the ears' : ''}, every vertex weighted` : r.problems ? 'not finished' : c.busy ? 'Claude is working on it' : 'not made yet'}</small></h4>`;
    if (r.problems && r.problems.length) h += `<div class="warnbox">${r.problems.map(esc).join('<br>')}</div>`;
    if (r.pictures && r.pictures.length) h += pics(r.pictures, 8);
    if ((r.warnings || []).length) h += `<p class="meta">${r.warnings.map(esc).join('<br>')}</p>`;
    if (!c.busy && !j.chat_busy && !fromPrism) h += `<div class="btns"><button class="btn" data-char="rig">${r.t ? 'Rig again (Claude)' : 'Rig (Claude)'}</button>${r.t ? '<button class="btn" data-char="verify" title="Read the rig file again, e.g. after a fix in the chat">Check the rig</button>' : ''}${r.ok && !(c.clips || []).length ? '<button class="btn pri" data-char="next" data-step="clips">Make the clips…</button>' : ''}</div>`;
  }
  // fur
  if ((c.rig || {}).ok && fromPrism) h += `<h4 class="chh">Fur <small>${(c.fur || {}).on ? 'in the rig FBX, skinned to the rig' : 'none'}</small></h4>`;
  if ((c.rig || {}).ok && !fromPrism) {
    const fu = c.fur || {}, im = fu.images || {}, sh = fu.shrink, g = fu.groom, l = fu.lods, idle = !c.busy && !j.chat_busy;
    h += `<h4 class="chh">Fur <small>${!fu.on ? 'off' : fu.done ? 'on the rig, with phone LODs' : g ? 'groomed, ' + (fu.groom_ok ? 'LODs next' : 'waiting for your look') : im.bare ? 'pictures ready' : 'not made yet'}</small></h4>
      <label class="chfur"><input type="checkbox" id="chFur"${fu.on ? ' checked' : ''}> Hair cards on this character</label>`;
    if (im.furry || im.bare || im.guide) h += `<div class="gal">${[['furry', 'The model'], ['bare', 'Furless'], ['guide', 'Guides']].filter(([k]) => im[k]).map(([k, t]) => `<figure><img loading="lazy" data-zoom src="${f(im[k])}" alt=""><figcaption>${t}</figcaption></figure>`).join('')}</div>`;
    if (sh) h += `<p class="meta">Body shrunk to the furless picture: at most ${(100 * sh.shrink.max).toFixed(1)} cm, ${sh.shrink.moved_over_1cm} vertices over 1 cm. Outline overlap ${Object.entries(sh.views || {}).map(([k, x]) => `${k} ${x.overlap_before.toFixed(2)} → ${x.overlap_after.toFixed(2)}`).join(', ')}.</p>${sh.picture ? pics([sh.picture], 1) : ''}`;
    if (g) h += `<p class="meta">${g.cards ? g.cards.toLocaleString('en-US') + ' cards' : ''}${g.tris ? ', ' + g.tris.toLocaleString('en-US') + ' triangles' : ''}${g.version ? ' · ' + esc(g.version) + (g.versions > 1 ? ' (' + g.versions + ' tries)' : '') : ''}</p>${g.picture ? pics([g.picture], 1) : ''}`;
    if (l) h += `<table class="chtab"><tr><th>LOD</th><th>Cards</th><th>Triangles</th><th>Outline kept</th><th>Colour diff</th></tr>${(l.lods || []).map(x => { const vs = Object.values(x.views || {}); return `<tr><td>${esc(x.name.replace('Fur_', ''))}</td><td>${x.cards}</td><td>${x.tris}</td><td>${vs.length ? (100 * Math.min(...vs.map(v => v.overlap))).toFixed(1) + '%' : ''}</td><td>${vs.length ? Math.max(...vs.map(v => v.colour_diff_255)).toFixed(1) : ''}</td></tr>`; }).join('')}</table>${l.picture ? pics([l.picture], 1) : ''}`;
    if (fu.paint) h += `<p class="meta">Body colours from Tripo (unlit)${fu.paint.fitted ? ', fitted onto the body' : ''}; the fur takes its colours from them.</p>${fu.paint.picture ? pics([fu.paint.picture], 1) : ''}`;
    if (fu.newbody) h += `<p class="meta">New furless body: <button class="link" data-open="${esc(fu.newbody.id)}">${esc(fu.newbody.name)}</button></p>`;
    if (fu.on && idle) h += `<div class="btns"><button class="btn pri" data-char="fur" data-fur="continue">${g ? 'Next fur step…' : im.bare ? 'Groom it…' : 'Make the fur…'}</button><button class="btn" data-char="fur" data-fur="paint" title="Tripo, paid: an unlit texture on this body; the fur takes its colours">${fu.paint ? 'Colour the body again…' : 'Colour the body on Tripo…'}</button>${im.bare && fu.body !== 'new' ? '<button class="btn" data-char="fur" data-fur="newbody" title="Tripo, paid: a new character from the four furless views">New furless body…</button>' : ''}${g ? '<button class="btn" data-char="fur" data-fur="groom">Groom again (Claude)</button><button class="btn" data-char="fur" data-fur="check" title="Read the rig again, e.g. after a fix in the chat">Check the fur</button>' : ''}${sh ? '<button class="btn" data-char="fur" data-fur="reshrink" title="Back to the furry body, measure and shrink again">Shrink again</button>' : ''}</div>`;
  }
  // clips
  if ((c.clips || []).length) {
    if (fromPrism) h += `<h4 class="chh">Clips <small>${c.clips.filter(x => x.ok).length} of ${c.clips.length} · from Prism, as they are</small></h4>
      <table class="chtab"><tr><th>Clip</th><th>Frames</th><th>What</th></tr>${c.clips.map(x => `<tr><td>${esc(x.label)}</td><td>${x.frames || ''}</td><td class="${x.ok ? '' : 'warn'}">${x.ok ? esc(x.note || '') : 'not read'}</td></tr>`).join('')}</table>
      <div class="btns">${j.rig && j.rig.glb ? '<button class="btn" data-act="rigview">Play in 3D</button>' : ''}<button class="btn" data-act="open">Open folder</button></div>`;
    else h += `<h4 class="chh">Clips <small>${c.clips.filter(x => x.ok).length} of ${c.clips.length} · the fox's measured animation on this rig</small></h4>
      <table class="chtab"><tr><th>Clip</th><th>Frames</th><th title="Largest distance between where a planted paw / wrist / hock should be and where the leg reached">Miss</th><th title="How far a paw goes under the ground at worst (the skin's lowest point)">Paw under ground</th><th title="Biggest change of a leg bone's turning speed between two frames; the fox's walk reads about 10 at the toes, a click much more">Jerk</th></tr>
      ${c.clips.map(x => x.ok ? `<tr><td>${esc(x.label)}</td><td>${x.frames || ''}</td><td>${x.miss_cm != null ? x.miss_cm.toFixed(2) + ' cm' : ''}</td><td class="${x.sink_cm > 1 ? 'warn' : ''}">${x.sink_cm != null ? x.sink_cm.toFixed(1) + ' cm' : ''}</td><td class="${x.click_deg > (x.fox_click_deg || 15) * 1.25 + 3 ? 'warn' : ''}" title="${x.fox_click_deg ? 'The fox it came from: ' + x.fox_click_deg + '°' : ''}">${x.click_deg != null ? x.click_deg.toFixed(1) + '°' : ''}${x.fox_click_deg ? ` <small>fox ${x.fox_click_deg}</small>` : ''}</td></tr>` : `<tr><td>${esc(x.label)}</td><td colspan="4" class="warn">failed: ${esc(x.note || '')}</td></tr>`).join('')}</table>
      <div class="btns">${j.rig && j.rig.glb ? '<button class="btn" data-act="rigview">Play in 3D</button>' : ''}<button class="btn" data-act="open">Open folder</button>${!c.busy ? '<button class="btn" data-char="next" data-step="clips" title="Make them again">Again…</button>' : ''}</div>`;
  }
  // videos
  if (!fromPrism && ((c.videos || []).length || (c.clips || []).length)) {
    const v = c.videos || [];
    h += `<h4 class="chh">Reference videos <small>${v.length ? v.filter(x => x.file).length + ' of ' + v.length + ' · ' + (v[0].source === 'higgsfield' ? 'Higgsfield' : 'ComfyUI on this computer') : 'not made yet'}</small></h4>`;
    if (v.length) h += `<div class="chvids">${v.map(x => x.file ? `<figure><video src="${f(x.file)}" controls loop muted preload="metadata"></video><figcaption>${esc(x.label)}${x.seconds ? ' · ' + Math.round(x.seconds / 60) + ' min' : ''}</figcaption></figure>` : `<figure class="bad"><div class="warnbox">${esc(x.label)}: ${esc(x.error || '')}</div></figure>`).join('')}</div>`;
    if (!c.busy && (c.clips || []).length) h += `<div class="btns"><button class="btn" data-char="next" data-step="videos">${v.length ? 'Make them again…' : 'Make the videos…'}</button></div>`;
  }
  // unity
  if (!fromPrism && (c.unity_result || (c.clips || []).length)) {
    const u = c.unity_result;
    h += `<h4 class="chh">Unity <small>${u ? esc(u.project) : 'project: ' + esc(UNITY.project || 'not set')}</small></h4>`;
    if (u) {
      h += u.tested ? (u.ok ? `<ul class="chchecks"><li class="${u.slide_avg_cm > 0.5 ? 'warn' : 'ok'}"><i>✓</i>Planted paws slide<small>${(u.slide_avg_cm || 0).toFixed(2)} cm a frame on average, ${(u.slide_worst_cm || 0).toFixed(2)} at worst</small></li><li class="ok"><i>✓</i>Pounces<small>${u.pounces != null ? u.pounces : '?'} in the test run</small></li><li class="ok"><i>✓</i>Fastest turn<small>${u.turn_deg_s != null ? u.turn_deg_s : '?'} degrees a second</small></li></ul>` : `<div class="warnbox">The test did not pass: ${esc(u.text || '')}</div>`) : `<p class="meta">${esc(u.note || '')}</p>`;
      if ((u.pictures || []).length) h += pics(u.pictures, 8);
      if (u.text && u.ok) h += `<details><summary>The whole test report</summary><pre class="logpre">${esc(u.text)}</pre></details>`;
      if ((u.others || []).length) h += `<p class="meta">Other animals' clips are in this project too (${u.others.map(esc).join(', ')}); the scene uses this one's (quadruped_animal.txt).</p>`;
    }
    if (!c.busy && (c.clips || []).length) h += `<div class="btns"><button class="btn" data-unity>Project…</button><button class="btn" data-char="next" data-step="unity">${u ? 'Put it in again…' : 'Put it into Unity…'}</button></div>`;
  }
  if (keys.char !== h) { $('charpanel').innerHTML = h; keys.char = h; }
}
$('charpanel').addEventListener('change', async e => {
  const j = current(); if (!isChar(j)) return;
  const body = {action: 'set'};
  if (e.target.id === 'chFur') { try { await api(`/api/jobs/${j.id}/character`, {action: 'fur', fur: 'on', on: e.target.checked}); refresh(); } catch (err) { alert(err.message); } return; }
  if (e.target.id === 'chAnimal') body.animal = e.target.value;
  else if (e.target.id === 'chVideo') body.video = e.target.value;
  else if (e.target.id === 'chUnity') body.unity = e.target.value === '1';
  else return;
  try { await api(`/api/jobs/${j.id}/character`, body); refresh(); } catch (err) { alert(err.message); }
});
$('charpanel').addEventListener('click', async e => {
  if (e.target.closest('[data-unity]')) { askUnity(); return; }
  const b = e.target.closest('button[data-char]'); const j = current(); if (!b || !isChar(j)) return;
  if (b.dataset.char === 'stop' && !await uiConfirm('Stop what is running on this character?', 'Stop')) return;
  b.disabled = true;
  try { await api(`/api/jobs/${j.id}/character`, {action: b.dataset.char, step: b.dataset.step, fur: b.dataset.fur}); refresh(); } catch (err) { alert(err.message); b.disabled = false; }
});
function renderLog(j) {
  let h = '';
  if (j) {
    const w = ((((j.summary || {}).steps || {}).align || {}).warnings || []);
    // the paid jobs come after the log: the pane opens scrolled to the bottom
    h = (w.length ? `<div class="warnbox">${w.map(esc).join('<br>')}</div>` : '')
      + `<div class="btns" style="margin:0"><button class="btn" data-act="open">Open folder</button></div>`
      + `<pre class="logpre">${esc((j.log || []).join('\n')) || 'No log'}</pre>` + costsHtml(j);
  }
  if (keys.log !== h) {
    const pane = $('logpanel').parentElement, atBottom = pane.scrollTop + pane.clientHeight >= pane.scrollHeight - 20;
    $('logpanel').innerHTML = h; keys.log = h;
    if (atBottom) pane.scrollTop = pane.scrollHeight;
  }
}
document.querySelector('.view').addEventListener('click', async e => {
  const z = e.target.closest('[data-zoom]');
  if (z) { $('lbImg').src = z.src; $('lb').classList.add('on'); return; }
  const o = e.target.closest('[data-open]'); if (o) { select(o.dataset.open); return; }
  const b = e.target.closest('#logpanel button[data-act="open"]');
  if (b && current()) { try { await api(`/api/jobs/${current().id}/open`, {}); } catch (err) { alert(err.message); } }
});

// ---------------- edit by hand: Blender (the low) / Painter (the maps), taken back with "Use edit" (free)
function renderEdit(j) {
  const ed = j && j.edit, on = !!(ed && j.status === 'done' && j.files && j.files.glb);
  let h = '';
  if (on) {
    const tool = (t, label) => `<button data-edit="${t}:open">${label}</button>` + (ed[t] && ed[t].new ? `<button class="pri" data-edit="${t}:apply" title="Take the saved ${label.slice(8)} file back and run the rest again (free)">Use edit</button>` : '');
    const st = (show, text, t, tip) => show ? `<span class="st">${text} <button class="link" data-edit="${t}:revert" title="${tip}">reset</button></span>` : '';
    // Nomad: one split button at the end, the link's dot inside it, its iPad address behind the small part on its right
    const nm = NOMAD || {}, ntip = {on: 'Nomad connected', pairing: 'Approve MenaProp in Nomad on the iPad', searching: 'Looking for Nomad on the network', connecting: 'Connecting to Nomad', lost: 'Nomad not reachable'}[nm.state] || 'Nomad Sculpt on the iPad (same Wi-Fi)';
    const linked = ed.nomad && ed.nomad.linked;
    const nomadBtn = `<span class="nmgrp"><button data-edit="nomad:open" title="${linked ? 'Send the low to Nomad again (it replaces the one there)' : 'Send the low with its colour to Nomad Sculpt on the iPad'} · ${ntip}"><i class="nmdot ${esc(nm.state || 'off')}"></i>Open in Nomad</button>`
      + `<button class="nmaddr" data-nomad="host" title="The iPad's address: ${nm.host ? esc(nm.host) : 'found by itself'} (click to change)" aria-label="The iPad's address"><svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M5 12.5a10 10 0 0 1 14 0M8.5 16a5 5 0 0 1 7 0M12 19.5h.01"/></svg></button></span>`
      + (ed.nomad && ed.nomad.new ? '<button class="pri" data-edit="nomad:apply" title="Take the sculpt back from Nomad: with the maps it has, or baked again (free)">Use edit</button>' : '');
    h = `<span class="lbl">Edit by hand</span>${tool('blender', 'Open in Blender')}${ZBRUSH ? tool('zbrush', 'Open in ZBrush') : ''}${tool('painter', 'Open in Painter')}${nomadBtn}`
      + st(ed.mesh, 'Your mesh', 'blender', 'Back to the automatic low (free re-run)') + st(ed.paint, 'Hand-painted', 'painter', 'Back to the Designer material');
  }
  if (keys.edit !== h) { $('vedit').innerHTML = h; $('vedit').hidden = !h; keys.edit = h; }
}
document.querySelector('.view').addEventListener('click', async e => {
  if (!e.target.closest('[data-nomad="host"]')) return;
  const v = await uiPrompt('The iPad\'s address\n\nMenaProp finds Nomad by itself when the iPad is on the same Wi-Fi and Nomad hosts a link (Files, Link tab, Mode: Host). If it is not found, type the iPad\'s address: on the iPad, Settings, Wi-Fi, the (i) next to the network, IP Address (e.g. 192.168.1.20). Leave empty to search again.', (NOMAD && NOMAD.host) || '', '192.168.1.20', 'Save');
  if (v === null) return;
  try { NOMAD = await api('/api/nomad', {action: 'set', host: v.trim()}); keys.edit = null; refresh(); } catch (err) { alert(err.message); }
});
document.querySelector('.view').addEventListener('click', async e => {
  const b = e.target.closest('[data-edit]'), j = current(); if (!b || !j) return;
  const [tool, action] = b.dataset.edit.split(':');
  if (action === 'revert' && tool === 'blender' && !await uiConfirm('Back to the automatic low? Your Blender file moves to edit/old.')) return;
  let bake = false;
  if (tool === 'nomad' && action === 'apply') {
    const c = await uiChoice('Use the sculpt from Nomad\n\nKeep the maps: the new shape with the textures it has. About half a minute; good for changes of shape.\n\nBake again: the HD model follows your sculpt, then colour, Painter bake and material are made again. A few minutes. Needed after a remesh in Nomad.', 'Keep the maps', 'Bake again');
    if (!c) return;
    bake = c === 'alt';
  }
  b.disabled = true;
  try { await api(`/api/jobs/${j.id}/edit`, {tool, action, bake}); keys.edit = null; stick = true; refresh(); }
  catch (err) { alert(err.message); b.disabled = false; }
});

// ---------------- Materyal: the Designer material's values, free to change (material-only run, ~20 s)
let MATP = {};
const MAT_GROUPS = [
  ['Metal', [['silver_amount', 'Silver plating', 'Tripo colour ↔ full silver'], ['silver_bright', 'Metal brightness'], ['rough_metal', 'Metal roughness', 'low = mirror-like']]],
  ['Oxide', [['oxide_amount', 'Oxide amount'], ['oxide_color', 'Oxide colour'], ['cavity_reach', 'Oxide spread', 'deep only ↔ wide'],
                          ['rough_oxide', 'Oxide roughness'], ['metal_oxide', 'Oxide metalness']]],
  ['Polished edges', [['polish_amount', 'Polish amount'], ['polish_color', 'Polish colour'], ['edge_low', 'Edge threshold', 'low = more edges'],
                       ['rough_polish', 'Edge roughness']]],
  ['Grunge', [['grunge_amount', 'Oxide patches', 'even in every hollow ↔ only in patches'], ['grunge_contrast', 'Patch edges', 'soft ↔ sharp'],
              ['grunge_scale', 'Patch size', 'big ↔ fine'], ['edge_wear', 'Edge wear', 'clean ↔ chipped edges'],
              ['dirt_amount', 'Surface dirt', 'none ↔ dirty'], ['dirt_color', 'Dirt colour']]],
  ['Mother-of-pearl / enamel', [['nonmetal_low', 'Start threshold', 'above this brightness it no longer counts as metal'], ['nonmetal_high', 'Full threshold'],
                                           ['rough_nonmetal', 'Roughness'], ['nonmetal_tint_amount', 'Tint amount', '0 keeps the generated colour; brightness and engraving are kept'],
                                           ['nonmetal_tint', 'Tint colour'], ['nonmetal_sat_low', 'Colour threshold', 'coloured parts (pearls, gems) above this count as non-metal'],
                                           ['nonmetal_sat_high', 'Colour full threshold']]],
];
const MAT_LABELS = Object.fromEntries(MAT_GROUPS.flatMap(g => g[1]).map(r => [r[0], r[1].toLowerCase()]));
let matDraft = null;          // {id, values} while the user is editing
let LOOKS = [];               // the material library (app/looks.py): saved Designer looks
async function loadLooks() {
  if (REMOTE) { LOOKS = []; return; }            // the looks library is not open to a companion device
  try { LOOKS = (await api('/api/looks', {action: 'list'})).looks || []; } catch (e) { LOOKS = []; }
  keys.mat = null; const j = current(); if (j && !Object.keys(matChanges(j)).length) renderMaterial(j, true);
}
const toHex = c => '#' + c.map(x => Math.round(Math.min(Math.max(x, 0), 1) * 255).toString(16).padStart(2, '0')).join('');
const fromHex = h => [1, 3, 5].map(i => +(parseInt(h.substr(i, 2), 16) / 255).toFixed(3));
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
function matNow(j) { return Object.assign({}, MATP, (j && j.material) || {}); }
function matChanges(j) {
  if (!matDraft || !j || matDraft.id !== j.id) return {};
  const now = matNow(j), out = {};
  for (const k in matDraft.values) if (!same(matDraft.values[k], now[k])) out[k] = matDraft.values[k];
  return out;
}
function idmapHtml(j, busy) {
  const idm = j.idmap || null, cnt = (idm && idm.count) || 5, off = busy || j.away;
  const tip = 'Groups the texture into regions by colour, so Painter can give each region its own material. Free, a few seconds.';
  const opts = Array.from({length: 11}, (_, i) => i + 2).map(n => `<option value="${n}"${n === cnt ? ' selected' : ''}>${n}</option>`).join('');
  const body = idm ? `<div class="idbody">${idm.preview ? `<img class="idprev" src="${fileUrl(j, idm.preview)}&v=${idm.t || 0}" data-zoom alt="ID map preview">` : ''}<div class="idregs">${(idm.regions || []).map(r => {
    const ic = `rgb(${(r.color || [0, 0, 0]).join(',')})`, mc = `rgb(${(r.mean || [0, 0, 0]).join(',')})`;
    return `<span class="idreg" title="ID rgb(${(r.color || []).join(', ')}) · base rgb(${(r.mean || []).join(', ')})"><i class="idsw" style="background:${ic}"></i><i class="idsw" style="background:${mc}"></i>${Math.round((r.share || 0) * 100)}%</span>`;
  }).join('')}</div></div>` : '';
  return `<div class="idbox" title="${esc(tip)}"><div class="idhead"><b>ID map</b><select data-idcount${off ? ' disabled' : ''}>${opts}</select><button class="btn" data-idmake${off ? ' disabled' : ''}>${idm ? 'Make again' : 'Make ID map'}</button>${idm ? `<button class="link" data-idclear${off ? ' disabled' : ''}>Remove</button>` : ''}</div>${body}</div>`;
}
function renderMaterial(j, force) {
  const pane = $('matpanel');
  const has = j && j.files && (j.files.maps || j.files.glb);
  const dirty = Object.keys(matChanges(j)).length;
  $('tabMat').classList.toggle('dirty', !!dirty);
  const painted = !!(j && j.edit && j.edit.paint);
  const engine = j ? ((j.settings || {}).material || 'designer') : '';
  const smart = j ? ((((j.summary || {}).steps || {}).material || {}).smart || '') : '';
  const k = j ? j.id + '|' + JSON.stringify(j.material || {}) + '|' + !!has + '|' + j.status + '|' + painted + '|' + engine + '|' + smart + '|' + JSON.stringify(j.material_plan || {}) + '|' + JSON.stringify(j.idmap || null) : '';
  if (!force && keys.mat === k) return;
  if (!force && dirty) { updateMatBar(j); return; }  // never rebuild under the user's fingers
  keys.mat = k;
  if (!j) { pane.innerHTML = '<div class="empty">Select an object</div>'; return; }
  if (!has) { pane.innerHTML = `<div class="empty">${running(j) || j.status === 'queued' ? 'Running…' : 'This object has no material'}</div>`; return; }
  const busy = running(j) || j.status === 'queued';
  const seg = `<div class="mseg"><button data-engine="auto" class="${engine === 'auto' ? 'on' : ''}"${busy ? ' disabled' : ''}>Claude decides</button><button data-engine="painter" class="${engine === 'painter' ? 'on' : ''}"${busy ? ' disabled' : ''}>Naci's silver</button><button data-engine="designer" class="${engine === 'designer' ? 'on' : ''}"${busy ? ' disabled' : ''}>Designer sliders</button></div>`;
  const idRow = idmapHtml(j, busy);
  if (engine === 'auto') {
    const p = j.material_plan || {};
    const what = p.engine === 'smart' ? `Smart material <b>${esc(p.smart_material || '')}</b>${p.smart_material === "MenaProp Oxidized Silver" ? " (Naci's silver)" : ''}`
      : p.engine === 'layers' ? 'Its own Painter layers, bottom to top:' : p.engine === 'designer' ? 'The Designer material with chosen values' : 'Chosen at the next run';
    const rows = p.engine === 'layers' ? `<div class="mlayers">${(p.layers || []).map(L => `<div class="ml"><span class="sw" style="background:${L.smart_material ? '#ccc' : L.color === 'basecolor' ? 'linear-gradient(135deg,#c9a46b,#6b8cc9)' : 'rgb(' + (L.color || [0.5, 0.5, 0.5]).map(x => Math.round(x * 255)).join(',') + ')'}"></span><b>${esc(L.name)}</b><small>${L.smart_material ? esc(L.smart_material) : (L.color === 'basecolor' ? 'base colour' : 'colour') + ` · metal ${(+L.metallic).toFixed(2)} · rough ${(+L.roughness).toFixed(2)}`}${L.opacity < 1 ? ` · ${Math.round(L.opacity * 100)}%` : ''}${L.mask ? (L.mask.id_color ? ' · ID region ' + esc(L.mask.id_color.join(',')) : ' · mask ' + esc(L.mask.smart_mask) + (L.mask.invert ? ' (inverted)' : '')) : ''}</small></div>`).join('')}</div>` : '';
    pane.innerHTML = seg + idRow + `<div class="minfo">${p.look ? `<b>${esc(p.look)}</b><br>` : ''}${what}${rows}${p.reason ? `<p class="mwhy">${esc(p.reason)}</p>` : ''}${(p.dropped || []).length ? `<p class="mwhy">Left out: ${esc(p.dropped.join('; '))}</p>` : ''}
      <button class="btn" data-redecide${busy ? ' disabled' : ''}>Decide again</button></div>`;
    matDraft = null;
    return;
  }
  if (engine === 'painter') {
    pane.innerHTML = seg + idRow + `<div class="minfo"><b>Made in Substance Painter with Naci's method.</b> ${smart === 'builtin'
      ? 'His smart material "MenaProp Oxidized Silver" is not on this computer, so its built-in oxidized silver layers were used. Put his .spsm file in the Prism project\'s 00_Pipeline/MenaProp/smart_materials/ folder (or add it to Painter\'s shelf) and run again to use it.'
      : smart ? 'His smart material "MenaProp Oxidized Silver" was used, with this object\'s base colour.' : 'His smart material "MenaProp Oxidized Silver" is used when it is on this computer.'}
      <br><br>To tune the look with sliders, switch to "Designer sliders": the material then comes from Substance Designer (seconds per change).</div>`;
    matDraft = null;
    return;
  }
  const now = matNow(j);
  matDraft = {id: j.id, values: JSON.parse(JSON.stringify(now))};
  const row = ([key, label, hint]) => {
    const v = now[key], def = MATP[key], isColor = Array.isArray(def);
    const changed = !same(v, def);
    const input = isColor ? `<input type="color" data-k="${key}" value="${toHex(v)}">`
                          : `<input type="range" min="0" max="1" step="0.01" data-k="${key}" value="${v}">`;
    return `<div class="mrow" title="${esc(hint || '')}"><div class="lbl ${changed ? 'changed' : ''}">${esc(label)}</div>${input}<span class="val" data-v="${key}">${isColor ? '' : (+v).toFixed(2)}</span></div>`;
  };
  const looksHtml = `<div class="mgroup mlooks"><h4>Looks <small>saved materials: pick one to see it here, Apply to use it</small></h4><div class="lookrow">${LOOKS.map(l =>
      `<button class="look" data-look="${esc(l.id)}" title="${esc(l.name)}${l.from ? ' · from ' + esc(l.from) : ''}">${l.thumb ? `<img src="${l.thumb}" alt="">` : '<span class="ph"></span>'}<span class="ln">${esc(l.name)}</span><i data-lookdel="${esc(l.id)}" title="Delete this look">×</i></button>`).join('')}
      <button class="look add" data-looksave title="Keep this object's material (as applied) under a name, to give it to other objects">+<span class="ln">Save this look</span></button></div></div>`;
  pane.innerHTML = seg + idRow + (painted ? '<div class="warnbox">Hand-painted maps in use: Apply replaces them. <button class="link" data-edit="painter:revert">Back to Designer</button></div>' : '')
    + looksHtml + MAT_GROUPS.map(([title, rows]) => `<div class="mgroup"><h4>${esc(title)}</h4>${rows.filter(r => r[0] in MATP).map(row).join('')}</div>`).join('')
    + `<div class="mbar"><span class="txt" id="matTxt"></span><span class="mprev" id="matPrev" title="The 3D view shows these values, made small by Substance Designer; Apply makes the real maps"></span><button class="btn" data-mat="undo">Undo</button><button class="btn" data-mat="reset">Defaults</button><button class="btn pri" data-mat="apply">Apply</button></div>`;
  updateMatBar(j);
}
function updateMatBar(j) {
  const n = Object.keys(matChanges(j)).length, busy = j && (running(j) || j.status === 'queued');
  const txt = $('matTxt'); if (!txt) return;
  txt.textContent = n ? `${n} change${n === 1 ? '' : 's'}${busy ? ' · applied when the job finishes' : ''}` : (busy ? 'Running…' : '');
  document.querySelector('[data-mat="apply"]').disabled = !n;
  document.querySelector('[data-mat="undo"]').disabled = !n;
  document.querySelector('[data-mat="reset"]').disabled = !j || !Object.keys(j.material || {}).length;
  $('tabMat').classList.toggle('dirty', !!n);
}
$('matpanel').addEventListener('input', e => {
  const k = e.target.dataset.k, j = current(); if (!k || !matDraft || !j) return;
  matDraft.values[k] = e.target.type === 'color' ? fromHex(e.target.value) : +e.target.value;
  const v = $('matpanel').querySelector(`[data-v="${k}"]`); if (v && e.target.type !== 'color') v.textContent = (+e.target.value).toFixed(2);
  updateMatBar(j);
  matPreview(j.id, matChanges(j));
});
// ---- Designer preview: while the sliders move, the real sbsrender makes the maps small (about 1.5 s) and the 3D view
// shows them; one render at a time, and the newest values always get their turn. Apply still makes the real maps.
const MPREV = {busy: false, next: null, shown: '', h: 0, n: 0};
function prevTxt(t) { const el = $('matPrev'); if (el) el.textContent = t; }
function matPreview(id, params) {
  clearTimeout(MPREV.h);
  MPREV.h = setTimeout(() => { MPREV.next = {id, params}; matPreviewRun(); }, 200);
}
async function matPreviewRun() {
  if (MPREV.busy || !MPREV.next) return;
  const {id, params} = MPREV.next, key = id + JSON.stringify(params);
  MPREV.next = null;
  const j = current(); if (!j || j.id !== id || !window.viewer) return;
  if (!Object.keys(params).length) { matPreviewStop(); return; }
  if (key === MPREV.shown) return;
  MPREV.busy = true; prevTxt('Preview…');
  try {
    const r = await api(`/api/jobs/${id}/matpreview`, {params});
    const cur = current();
    if (cur && cur.id === id && !MPREV.next) {
      const n = ++MPREV.n, url = k => fileUrl(cur, r.files[k]) + '&p=' + n;
      if (await window.viewer.previewMaps({basecolor: url('basecolor'), roughness: url('roughness'), metallic: url('metallic')})) {
        MPREV.shown = key; prevTxt(`Preview · ${r.seconds.toFixed(1)} s`);
      }
    }
  } catch (err) { prevTxt('No preview: ' + err.message); }
  MPREV.busy = false;
  if (MPREV.next) matPreviewRun();
}
function matPreviewStop() {
  clearTimeout(MPREV.h); MPREV.next = null; MPREV.shown = ''; prevTxt('');
  if (window.viewer) window.viewer.previewClear();
}
$('matpanel').addEventListener('click', async e => {
  const eb = e.target.closest('[data-engine]'), cj = current();
  const idm = e.target.closest('[data-idmake]');
  if (idm && cj) {
    const sel = $('matpanel').querySelector('[data-idcount]');
    const count = sel ? +sel.value : 5, orig = idm.textContent;
    idm.disabled = true; idm.textContent = 'Making…';
    try { await api(`/api/jobs/${cj.id}/idmap`, {count}); keys.mat = null; keys.gal = null; await refresh(); }
    catch (err) { alert(err.message); idm.disabled = false; idm.textContent = orig; }
    return;
  }
  const idc = e.target.closest('[data-idclear]');
  if (idc && cj) {
    idc.disabled = true;
    try { await api(`/api/jobs/${cj.id}/idmap`, {action: 'clear'}); keys.mat = null; keys.gal = null; await refresh(); }
    catch (err) { alert(err.message); idc.disabled = false; }
    return;
  }
  if (e.target.closest('[data-redecide]') && cj) {
    if (!await uiConfirm("Let Claude choose the material again?\n\nIt looks at the object again and writes a new material; then the bake, the material and the maps are made again: a few minutes, no credits.", 'Decide again')) return;
    try { await api(`/api/jobs/${cj.id}/material`, {engine: 'auto', redecide: true}); keys.mat = null; refresh(); } catch (err) { alert(err.message); }
    return;
  }
  if (eb && cj && !eb.disabled && !eb.classList.contains('on')) {
    try { await switchEngine(cj, eb.dataset.engine); } catch (err) { alert(err.message); }
    return;
  }
  const lk = e.target.closest('[data-look],[data-looksave]');
  if (lk && cj) {
    const del = e.target.closest('[data-lookdel]');
    if (del) {
      const l = LOOKS.find(x => x.id === del.dataset.lookdel);
      if (l && await uiConfirm(`Delete the look "${l.name}"? Objects that use it keep their material.`, 'Delete')) {
        try { await api('/api/looks', {action: 'delete', id: l.id}); await loadLooks(); } catch (err) { alert(err.message); }
      }
      return;
    }
    if (lk.dataset.looksave !== undefined) {
      if (Object.keys(matChanges(cj)).length && !await uiConfirm('The look is kept as applied; your slider changes are not applied yet. Keep the applied look anyway?', 'Keep it')) return;
      const name = await uiPrompt('Name of the look (e.g. Old silver, Nav brass). The same name again replaces it.', '', 'Look name', 'Save');
      if (!name) return;
      try { await api('/api/looks', {action: 'save', job: cj.id, name}); await loadLooks(); toast(`<span>Look <b>${esc(name)}</b> saved</span>`); } catch (err) { alert(err.message); }
      return;
    }
    const l = LOOKS.find(x => x.id === lk.dataset.look);
    if (!l || !matDraft || matDraft.id !== cj.id) return;
    Object.assign(matDraft.values, l.values);                   // into the sliders: preview now, Apply to use it
    for (const [k, v] of Object.entries(l.values)) {
      const inp = $('matpanel').querySelector(`[data-k="${k}"]`); if (!inp) continue;
      inp.value = Array.isArray(v) ? toHex(v) : v;
      const t = $('matpanel').querySelector(`[data-v="${k}"]`); if (t && !Array.isArray(v)) t.textContent = (+v).toFixed(2);
    }
    $('matpanel').querySelectorAll('.look').forEach(x => x.classList.toggle('on', x === lk));
    updateMatBar(cj); matPreview(cj.id, matChanges(cj));
    return;
  }
  const b = e.target.closest('[data-mat]'), j = current(); if (!b || !j) return;
  if (b.dataset.mat === 'undo') { matDraft = null; matPreviewStop(); renderMaterial(j, true); return; }
  const body = b.dataset.mat === 'reset' ? {reset: true} : {params: matChanges(j)};
  if (b.dataset.mat === 'reset' && !await uiConfirm('Reset the material to its default values?')) return;
  if (b.dataset.mat === 'reset') matPreviewStop();
  b.disabled = true;
  try { await api(`/api/jobs/${j.id}/material`, body); matDraft = null; keys.mat = null; stick = true; refresh(); }
  catch (err) { alert(err.message); b.disabled = false; }
});

// how the material is made: Claude decides / Naci's silver / Designer sliders (Material tab and the full viewer)
async function switchEngine(cj, engine) {
  if (engine === 'auto') {
    if (!await uiConfirm("Let Claude choose the material from the object's look?\n\nIt shows you its choice before anything runs. Then the bake, the material and the maps are made again: a few minutes, no credits.", 'Run it')) return;
    await api(`/api/jobs/${cj.id}/material`, {engine: 'auto'});
  } else if (engine === 'painter') {
    if (!await uiConfirm("Make the material in Painter again (Naci's method)?\n\nThe bake, the material and the maps are made again: a few minutes, no credits. The Designer slider values are kept for later.", 'Run it')) return;
    await api(`/api/jobs/${cj.id}/material`, {engine: 'painter'});
  } else {
    if (!await uiConfirm('Switch to the Designer sliders?\n\nThe material is made by Substance Designer from the slider values: seconds, no credits. You can go back to the Painter material any time.', 'Switch')) return;
    await api(`/api/jobs/${cj.id}/material`, {reset: true});
  }
  keys.mat = null; refresh();
}

// ---------------- the full 3D viewer (viewer.js): what it shows of the selected object, and what it can do
const ENGINE_LABEL = {auto: "Claude's material", painter: "Naci's silver", designer: 'Designer material'};
window.mpViewInfo = () => {
  const j = current(); if (!j) return null;
  const f = j.files || {}, ap = jobAsset(j).split('/').filter(Boolean), eng = (j.settings || {}).material || 'designer', p = j.material_plan || {};
  const pv = prismVersion(j), img = k => f[k] ? fileUrl(j, f[k]) : '';
  return {id: j.id, name: j.name, path: ap.slice(0, -1).join(' / ') || 'Props', sizeLog2: (j.settings || {}).sizeLog2 || 12,
    busy: running(j) || j.status === 'queued',
    thumb: img('input') || img('preview'), backdrop: img('preview') || img('input'),
    engine: eng, engineLabel: f.maps || f.glb ? ENGINE_LABEL[eng] + (j.versions_n ? ' · v' + String(j.versions_n).padStart(3, '0') : '') + (pv ? ' · Prism ' + pv : '') : '',
    look: eng === 'auto' ? (p.engine === 'layers' ? 'its own Painter layers' : p.engine === 'smart' ? p.smart_material || '' : p.engine === 'designer' ? 'Designer' : '') : '',
    busy: running(j) || j.status === 'queued', stats: stats(j), mat: eng === 'designer' ? matNow(j) : null,
    canPrism: !!(PRISM && j.status === 'done' && f.glb)};
};
window.mpView = {
  async ask(text) { const j = current(); if (!j) throw new Error('Select an object'); await api(`/api/jobs/${j.id}/chat`, {text, thread: activeTh(j)}); stick = true; refresh(); },
  async engine(e) { const j = current(); if (j) await switchEngine(j, e); },
  async material(id, params) { await api(`/api/jobs/${id}/material`, {params}); matDraft = null; keys.mat = null; stick = true; refresh(); },
  shot: (id, png) => api(`/api/jobs/${id}/shot`, {png}),
  turntable: (id, kind, data) => api(`/api/jobs/${id}/turntable`, {kind, data}),
  async texsize(id, n) {                                  // the texture budget in the full viewer's Stats
    if (!await uiConfirm(`Make this object's maps ${2 ** n / 1024}K?\n\nThe bake, the material and the maps are made again at that size: a few minutes, no credits. The current result stays in its History.`, 'Run it')) return false;
    await api(`/api/jobs/${id}/texsize`, {sizeLog2: n}); stick = true; refresh(); return true;
  },
  preview: (id, params) => matPreview(id, params),       // the full viewer's Designer sliders
  previewStop: () => matPreviewStop(),
  folder: id => api(`/api/jobs/${id}/open`, {}),
  prism() { const j = current(); if (j) openPrism(j); },
};
$('vFull').onclick = () => { if (window.viewer) window.viewer.full(true); };
window.addEventListener('viewer-ready', () => { keys.view = null; renderView(); });

// ---------------- status + polling
// a newer Prism Pipeline (machine.prism_update_state): a notice, Update (its official installer), how the update goes
let LAST_ST = null;
function prismChip(st) {
  LAST_ST = st;
  const ins = st.prism_install || {}, up = st.prism_update || {};
  if (ins.state === 'running') return `<span class="chip warn" title="${esc(ins.detail || '')}"><i></i>Prism update: ${esc((ins.detail || 'running…').replace(/^(Downloading Prism [\d.]+… \d+%).*/, '$1').slice(0, 60))}</span>`;
  if (ins.state === 'failed') return `<span class="chip bad" id="prismUpd" style="cursor:pointer" title="${esc(ins.detail || '')} (click to try again)"><i></i>Prism update stopped</span>`;
  if (up.available) return `<span class="chip ok" id="prismUpd" style="cursor:pointer" title="This computer has Prism v${esc(up.installed)}${up.untested ? '; MenaProp is made with v' + esc(up.tested) + ', the new one is not tried with it yet' : ''}"><i></i>Prism v${esc(up.latest)} is out</span>`;
  return '';
}
async function prismUpdate(st) {
  const up = (st && st.prism_update) || {};
  if (!await uiConfirm(`Update Prism Pipeline to v${up.latest || '?'}? (this computer has v${up.installed || '?'})\n\nThe app downloads Prism's official installer (about 350 MB), checks that it is signed by Prism Software, and opens it: close Prism, Unity and your 3D apps, then follow its windows. Windows asks once for permission.${up.untested ? `\n\nMenaProp is made with Prism v${up.tested}; publishing with the new one has not been tried yet.` : ''}`, 'Update')) return;
  try { await api('/api/setup', {id: 'install:prism'}); keys.chips = null; refresh(); } catch (e) { alert(e.message); }
}
let updResultKey = null, updInstalling = false, updAuto = null, updTick = 0;
async function updatePostpone() {
  updAuto = null; updInstalling = false; updateAutoDraw();
  try { await api('/api/update', {action: 'postpone'}); keys.chips = null; refresh(); } catch (e) { alert(e.message); }
}
function updateAutoDraw() {
  let b = document.getElementById('updBanner');
  if (!updAuto) { if (b) b.remove(); clearInterval(updTick); updTick = 0; return; }
  const sec = Math.max(0, Math.ceil(updAuto.at - Date.now() / 1000));
  if (sec === 0) updInstalling = true;
  if (!b) {
    b = document.createElement('div'); b.id = 'updBanner';
    b.onclick = e => { if (e.target.closest('[data-upost]')) updatePostpone(); };
    document.body.appendChild(b);
  }
  b.innerHTML = `<span>Updating to <b>v${esc(updAuto.version)}</b> in ${sec} s…</span><button type="button" class="link" data-upost>Not now</button>`;
}
function updateDialog(up) {
  if (!up || document.getElementById('updDlg')) return;
  const el = document.createElement('div');
  el.className = 'dlg'; el.id = 'updDlg';
  const note = up.notes ? up.notes + '\n\n' : '';
  el.innerHTML = `<div class="dlgwin" role="dialog" aria-modal="true"><p class="dt">MenaProp v${esc(up.latest || '?')} is out</p>
    <p class="dd2">${esc(note)}MenaProp closes, installs the new version and opens again.</p>
    <div class="db"><button type="button" class="hbtn" data-u="cancel">Cancel</button><button type="button" class="hbtn" data-u="open">Open the folder</button><button type="button" class="cta" data-u="install">Update now</button></div></div>`;
  document.body.appendChild(el);
  const close = () => { el.classList.add('out'); document.removeEventListener('keydown', key, true); setTimeout(() => el.remove(), 160); };
  const key = e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); } };
  document.addEventListener('keydown', key, true);
  el.addEventListener('mousedown', e => { if (e.target === el) close(); });
  el.addEventListener('click', async e => {
    const b = e.target.closest('[data-u]'); if (!b) return;
    if (b.dataset.u === 'cancel') { close(); return; }
    if (b.dataset.u === 'open') { close(); try { await api('/api/update', {action: 'open'}); } catch (err) { alert(err.message); } return; }
    if (b.dataset.u === 'install') {
      el.querySelectorAll('button').forEach(x => x.disabled = true);
      try {
        await api('/api/update', {action: 'install'});
        close(); updInstalling = true; updAuto = null; updateAutoDraw();
        toast('<span>Updating… MenaProp opens again in a minute</span>', 60000);
        keys.chips = null;
      } catch (err) {
        el.querySelectorAll('button').forEach(x => x.disabled = false);
        alert(err.message);
      }
    }
  });
  el.querySelector('.cta').focus();
}
// ---------------- What's new (app/whatsnew.json): shown once after an update; the version number and the settings menu open it again.
// Show me points at the new thing on the screen (a ring and a note), or says where it is when it is not on the screen.
async function whatsNew(all) {
  if (document.getElementById('wnDlg')) return;
  let wn;
  try { wn = await api('/api/whatsnew', {}); } catch (e) { return; }
  const list = all ? wn.versions : wn.versions.filter(v => wn.unseen.includes(v.version));
  if (!list.length) { if (all) alert('No notes for this version yet.'); return; }
  const el = document.createElement('div');
  el.className = 'dlg'; el.id = 'wnDlg';
  const tips = [];
  el.innerHTML = `<div class="dlgwin wndlg" role="dialog" aria-modal="true"><p class="dt">What's new in MenaProp</p><div class="wnl">${list.map(v => `<div class="wnv"><h4>v${esc(v.version)}${v.version === wn.current ? ' <small>this version</small>' : ''}</h4>${v.tips.map(t => {
    tips.push(t);
    return `<div class="wnt"><div><b>${esc(t.title)}</b><p>${esc(t.text)}</p></div>${t.target || t.how ? `<button type="button" class="btn" data-wn="${tips.length - 1}">Show me</button>` : ''}</div>`;
  }).join('')}</div>`).join('')}</div>
    <div class="db">${all ? '' : '<button type="button" class="hbtn" data-wn="all">All versions</button>'}<button type="button" class="cta" data-wn="ok">Got it</button></div></div>`;
  document.body.appendChild(el);
  let marked = all;
  const close = () => {
    el.classList.add('out'); document.removeEventListener('keydown', key, true); setTimeout(() => el.remove(), 160);
    if (!marked) { marked = true; api('/api/whatsnew', {action: 'seen'}).catch(() => {}); }
  };
  const key = e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); } };
  document.addEventListener('keydown', key, true);
  el.addEventListener('mousedown', e => { if (e.target === el) close(); });
  el.addEventListener('click', e => {
    const b = e.target.closest('[data-wn]'); if (!b) return;
    if (b.dataset.wn === 'ok') { close(); return; }
    if (b.dataset.wn === 'all') { close(); setTimeout(() => whatsNew(true), 200); return; }
    close(); setTimeout(() => spotlight(tips[+b.dataset.wn]), 200);
  });
  el.querySelector('.cta').focus();
}
function spotlight(t) {
  document.querySelectorAll('.wnring,.wnbub').forEach(x => x.remove());
  if (!t) return;
  let el = null;
  try { el = t.target ? [...document.querySelectorAll(t.target)].find(x => { const r = x.getBoundingClientRect(); return r.width > 0 && r.height > 0; }) : null; } catch (e) { el = null; }
  const bub = document.createElement('div');
  bub.className = 'wnbub';
  bub.innerHTML = `<b>${esc(t.title)}</b><span>${esc(el ? t.text : (t.how || t.text))}</span>`;
  document.body.appendChild(bub);
  let ring = null;
  if (el) {
    el.scrollIntoView({block: 'nearest', inline: 'nearest'});
    const r = el.getBoundingClientRect(), pad = 6;
    ring = document.createElement('div');
    ring.className = 'wnring';
    Object.assign(ring.style, {left: r.left - pad + 'px', top: r.top - pad + 'px', width: r.width + pad * 2 + 'px', height: r.height + pad * 2 + 'px'});
    document.body.appendChild(ring);
    const w = bub.offsetWidth, h = bub.offsetHeight, below = r.bottom + pad + 12 + h < innerHeight;
    bub.style.left = Math.max(10, Math.min(r.left + r.width / 2 - w / 2, innerWidth - w - 10)) + 'px';
    bub.style.top = (below ? r.bottom + pad + 12 : Math.max(10, r.top - pad - 12 - h)) + 'px';
  } else {
    bub.classList.add('mid');
  }
  let timer = 0;
  const end = () => { clearTimeout(timer); document.removeEventListener('mousedown', end, true); document.removeEventListener('keydown', end, true); bub.remove(); if (ring) ring.remove(); };
  setTimeout(() => { document.addEventListener('mousedown', end, true); document.addEventListener('keydown', end, true); }, 50);
  timer = setTimeout(end, 15000);
}
$('ver').onclick = () => whatsNew(true);
$('ver').title = "What's new";
$('wnOpen').onclick = () => { $('bellPop').hidden = true; whatsNew(true); };
setTimeout(() => whatsNew(false), 1500);

// ---------------- Companion mode (app/remote.py): this PC from an iPad through a Cloudflare Tunnel.
// On the PC: the address, the tunnel's token, cloudflared, on / off, pairing codes and the paired devices.
// On a paired device (window.MP_REMOTE): follow and approve only; the team's open PCs can be switched to.
function setRemoteTab(tab) {
  if (!REMOTE) return;
  if (sheetMode()) {
    drawer(tab === 'side');
    if (tab === 'view') sheetSnap('peek');
    sheetSync();
    window.dispatchEvent(new Event('resize'));
    return;
  }
  document.body.dataset.rtab = tab;
  document.querySelectorAll('#remoteTabs [data-rtab]').forEach(b => b.classList.toggle('on', b.dataset.rtab === tab));
  if (tab === 'view') {
    window.dispatchEvent(new Event('resize'));
    requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
  }
  if (tab === 'chat' && stick) { const th = $('thread'); if (th) th.scrollTop = th.scrollHeight; }
}
// ---------------- phone layout (2026-12-07): the 3D view fills the screen, the chat is a sheet dragged up from the
// bottom (peek: the last message and the input; half; full), the objects are a drawer from the left (the menu button or
// a swipe from the left edge), the panel (Images, Prism, Details, Notes, Log) a sheet of its own (the i button)
const MSHEET = matchMedia('(max-width: 820px)');
const sheetMode = () => REMOTE && MSHEET.matches;
let sheetSnapName = 'peek', sheetTelling = false;
function sheetHeights() {
  const top = document.querySelector('.cols') ? document.querySelector('.cols').getBoundingClientRect().top : 64;
  const kb = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--kb-h')) || 0;
  const avail = innerHeight - top - kb;
  const comp = $('composer') ? $('composer').offsetHeight : 64;
  return {top, peek: Math.min(avail, comp + 120), half: Math.round(avail * 0.55), full: Math.max(comp + 120, avail - 6)};
}
function sheetApply(h) { document.documentElement.style.setProperty('--sheet-h', Math.round(h) + 'px'); }
function sheetSnap(name) {
  sheetSnapName = name;
  const hs = sheetHeights();
  document.documentElement.style.setProperty('--top-h', Math.round(hs.top) + 'px');
  document.documentElement.style.setProperty('--peek-h', Math.round(hs.peek) + 'px');   // the 3D view ends above it
  document.body.classList.toggle('peek', name === 'peek');
  sheetApply(hs[name]);
  sheetTelling = true;                                 // for the 3D view; the sheet's own resize listener must not answer it
  window.dispatchEvent(new Event('resize'));
  sheetTelling = false;
  if (name !== 'peek') { const th = $('thread'); if (th && stick) th.scrollTop = th.scrollHeight; }
}
function sheetSync() {
  if (!sheetMode()) { document.body.classList.remove('msheet', 'drawer', 'info', 'no3d'); return; }
  document.body.classList.add('msheet');
  const obj = !!current() && sel !== 'master' && !/^(asset|cmp):/.test(sel || '') && sel !== 'new';
  document.body.classList.toggle('no3d', !obj);
  if (!obj) document.body.classList.remove('info');
  sheetSnap(sheetSnapName);
}
function drawer(open) { document.body.classList.toggle('drawer', !!open); }
// Back (the Android app's back gesture asks this first): close what is open, innermost first; false = nothing was open
window.mpBack = () => {
  const fv = $('fv');
  if (fv && !fv.hidden) { if (window.viewer) window.viewer.full(false); return true; }
  const dlg = document.querySelector('.dlg'); if (dlg) { dlg.remove(); return true; }
  if (document.body.classList.contains('drawer')) { drawer(false); return true; }
  if (document.body.classList.contains('info')) { document.body.classList.remove('info'); return true; }
  if (sheetMode() && !document.body.classList.contains('no3d') && sheetSnapName !== 'peek') { sheetSnap('peek'); return true; }
  return false;
};
if (REMOTE) {
  const chatEl = document.querySelector('.chat');
  const handle = document.createElement('div');
  handle.className = 'shandle'; handle.innerHTML = '<i></i>'; handle.title = 'Drag up for the chat';
  chatEl.prepend(handle);
  let drag = null;
  handle.addEventListener('pointerdown', e => {
    handle.setPointerCapture(e.pointerId);
    drag = {y: e.clientY, h: chatEl.getBoundingClientRect().height, t: Date.now()};
    document.body.classList.add('dragging');
  });
  handle.addEventListener('pointermove', e => {
    if (!drag) return;
    const hs = sheetHeights();
    sheetApply(Math.max(hs.peek, Math.min(hs.full, drag.h - (e.clientY - drag.y))));
  });
  const release = e => {
    if (!drag) return;
    const dy = e.clientY - drag.y, v = dy / Math.max(1, Date.now() - drag.t), hs = sheetHeights();
    const h = drag.h - dy;
    document.body.classList.remove('dragging');
    drag = null;
    if (Math.abs(dy) < 6) { sheetSnap(sheetSnapName === 'peek' ? 'half' : 'peek'); return; }          // a tap toggles
    if (v < -0.6) { sheetSnap(h > hs.half ? 'full' : 'half'); return; }                               // a quick flick
    if (v > 0.6) { sheetSnap(h < hs.half ? 'peek' : 'half'); return; }
    const near = ['peek', 'half', 'full'].sort((a, b) => Math.abs(hs[a] - h) - Math.abs(hs[b] - h))[0];
    sheetSnap(near);
  };
  handle.addEventListener('pointerup', release);
  handle.addEventListener('pointercancel', release);
  $('ta').addEventListener('focus', () => { if (sheetMode() && sheetSnapName === 'peek') sheetSnap('half'); });
  // the objects drawer: the menu button, a swipe from the left edge, the shade closes it
  const shade = document.createElement('div');
  shade.id = 'drawerShade'; shade.addEventListener('click', () => drawer(false));
  document.body.appendChild(shade);
  let edge = null;
  document.addEventListener('touchstart', e => { const t = e.touches[0]; edge = sheetMode() && t.clientX < 18 ? {x: t.clientX, y: t.clientY} : null; }, {passive: true});
  document.addEventListener('touchmove', e => {
    if (!edge) return;
    const t = e.touches[0];
    if (t.clientX - edge.x > 60 && Math.abs(t.clientY - edge.y) < 50) { drawer(true); edge = null; }
  }, {passive: true});
  // the panel sheet (Images, Prism, Details, Notes, Log): an i button next to the full screen one
  const vb = document.querySelector('#stage .vbar');
  if (vb) {
    const ib = document.createElement('button');
    ib.type = 'button'; ib.className = 'vinfo'; ib.title = 'Images, Prism, details, notes, log';
    ib.innerHTML = '<svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 8h.01"/></svg>';
    ib.onclick = () => document.body.classList.toggle('info');
    vb.appendChild(ib);
  }
  const vcard = document.querySelector('#view .vcard');
  if (vcard) {
    const ih = document.createElement('div');
    ih.className = 'shandle infohandle'; ih.innerHTML = '<i></i>'; ih.title = 'Close';
    ih.onclick = () => document.body.classList.remove('info');
    vcard.prepend(ih);
  }
  MSHEET.addEventListener('change', sheetSync);
  window.addEventListener('resize', () => { if (sheetMode() && !sheetTelling) sheetSnap(sheetSnapName); });
  setTimeout(sheetSync, 0);
}
function remoteSync() {
  if (!REMOTE) return;
  if (sheetMode()) sheetSync();
  const j = current();
  const ask = !!(j && (j.chat || []).some(m => m.role === 'confirm' && m.state === 'pending'));
  const dot = $('rtabAsk'); if (dot) dot.hidden = !ask;
  const vt = $('viewSheetTitle'); if (vt) vt.textContent = j ? j.name : sel === 'master' ? 'All objects' : '3D Viewer';
}
if (REMOTE) {
  document.body.classList.add('remote');
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});   // "Install app" on Android
  // the top system bar follows the full viewer when its dark background is on (the page's grey otherwise)
  const themeMeta = document.querySelector('meta[name="theme-color"]'), fvEl = $('fv');
  if (themeMeta && fvEl) new MutationObserver(() => {
    const dark = !fvEl.hidden && fvEl.dataset.look === 'dark';
    themeMeta.content = dark ? '#1a1a1a' : '#ececec';
  }).observe(fvEl, {attributes: true, attributeFilter: ['hidden', 'data-look', 'class']});
  // iPhone notch / home-indicator safe areas, enabled for companion devices only so desktop index.html stays unchanged
  // only in the installed app: in a normal Chrome tab viewport-fit=cover is reported to break Android's install sheet
  const vp = document.querySelector('meta[name="viewport"]');
  const installed = matchMedia('(display-mode: standalone), (display-mode: fullscreen)').matches;
  if (vp && installed && !/viewport-fit/.test(vp.content)) vp.content += ', viewport-fit=cover';
  // the keyboard shrinks the page (Chrome on Android otherwise lays the keyboard over fixed parts like the chat sheet)
  if (vp && !/interactive-widget/.test(vp.content) && !/MenaPropApp/.test(navigator.userAgent)) vp.content += ', interactive-widget=resizes-content';   // the app tells --kb-h itself
  // narrow-screen bottom tab bar (Objects / Chat / 3D)
  const nav = document.createElement('nav');
  nav.id = 'remoteTabs';
  nav.innerHTML = '<button type="button" data-rtab="side"><svg class="i" viewBox="0 0 24 24"><rect width="7" height="7" x="3" y="3" rx="1"/><rect width="7" height="7" x="14" y="3" rx="1"/><rect width="7" height="7" x="14" y="14" rx="1"/><rect width="7" height="7" x="3" y="14" rx="1"/></svg><span>Objects</span></button>'
    + '<button type="button" data-rtab="chat"><svg class="i" viewBox="0 0 24 24"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg><span>Chat</span><i class="rdot" id="rtabAsk" hidden></i></button>'
    + '<button type="button" data-rtab="view"><svg class="i" viewBox="0 0 24 24"><path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/></svg><span>3D</span></button>';
  nav.addEventListener('click', e => { const b = e.target.closest('[data-rtab]'); if (b) setRemoteTab(b.dataset.rtab); });
  document.body.appendChild(nav);
  // the page keeps clear of the tab bar by its real height (it grows with a large text size and the safe area)
  const tabsH = () => document.documentElement.style.setProperty('--tabs-h', nav.offsetHeight + 'px');
  if (window.ResizeObserver) new ResizeObserver(tabsH).observe(nav);
  tabsH();
  // a small full-screen button in the viewer itself (the big one is at the bottom of the panel)
  const vb = document.querySelector('#stage .vbar');
  if (vb) {
    const fb = document.createElement('button');
    fb.type = 'button'; fb.className = 'vfullmini'; fb.title = 'Full screen';
    fb.innerHTML = '<svg class="i" viewBox="0 0 24 24"><path d="M15 3h6v6"/><path d="M9 21H3v-6"/><path d="M21 3l-7 7"/><path d="M3 21l7-7"/></svg>';
    fb.onclick = () => { if (window.viewer) window.viewer.full(true); };
    vb.appendChild(fb);
  }
  // full-screen 3D sheet header (used on iPad landscape 821-1099px when .view.open is active)
  const sb = document.createElement('div');
  sb.id = 'viewSheetBar';
  sb.innerHTML = '<b id="viewSheetTitle">3D Viewer</b><button type="button" class="hbtn" id="viewClose">Close</button>';
  sb.querySelector('#viewClose').onclick = () => $('view').classList.remove('open');
  $('view').prepend(sb);
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && $('view').classList.contains('open')) $('view').classList.remove('open'); });
  setRemoteTab(sel && sel !== 'new' ? 'chat' : 'side');
  showTab('img');                                 // the material controls change the object: not on a companion
  // keep the chat composer visible above the on-screen keyboard on phones and iPads
  if (window.visualViewport) {
    const vv = window.visualViewport;
    const syncVV = () => {
      const kb = window.innerHeight - vv.height > 120;
      document.body.classList.toggle('kb', kb);
      document.documentElement.style.setProperty('--vvh', vv.height + 'px');
      if (kb) {
        window.scrollTo(0, 0);
        const th = $('thread');
        if (th && stick) th.scrollTop = th.scrollHeight;
      }
    };
    vv.addEventListener('resize', syncVV);
    vv.addEventListener('scroll', () => { if (document.body.classList.contains('kb')) window.scrollTo(0, 0); });
    syncVV();
  }
}
let compTick = 0;
async function companionDialog() {
  if (document.getElementById('compDlg')) return;
  const el = document.createElement('div');
  el.className = 'dlg'; el.id = 'compDlg';
  el.innerHTML = '<div class="dlgwin compdlg" role="dialog" aria-modal="true"><div class="nhead"><p class="dt">Companion</p><span class="nshare">Use this PC from a phone, a tablet or another computer</span><button class="rbtn" data-c="close" title="Close">×</button></div><div class="compbody"><div class="msg">Reading…</div></div></div>';
  document.body.appendChild(el);
  const body = el.querySelector('.compbody');
  let st = null, pair = null;
  const close = () => { clearInterval(compTick); el.remove(); document.removeEventListener('keydown', key, true); };
  const key = e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); } };
  document.addEventListener('keydown', key, true);
  const draw = () => {
    const t = st.tunnel || {}, ins = st.install || {}, left = pair ? Math.max(0, Math.ceil((pair.until - Date.now()) / 1000)) : 0;
    const host = st.host ? `https://${esc(st.host)}` : '';
    body.innerHTML = `
      <div class="cstep"><b>1. This PC's address</b><small>A name under your domain in Cloudflare, e.g. pc1.menaworks.xyz. In Cloudflare Zero Trust: Networks, Tunnels, create a tunnel for this PC with this public hostname, service <code>http://localhost:${st.port || 8766}</code>, and an Access application with the team's e-mails in front of it.</small>
        <div class="crow"><input id="compHost" placeholder="${esc(st.suggest_host || 'pc1.example.com')}" value="${esc(st.host || st.suggest_host || '')}" spellcheck="false"><button class="btn" data-c="host">Save</button></div></div>
      <div class="cstep"><b>Cloudflare Access</b><small>Zero Trust: your team name (the first part of <code>&lt;team&gt;.cloudflareaccess.com</code>) and the Access application's <b>AUD tag</b> (on its Overview page). The app checks Access's signature on every request with them.</small>
        <div class="crow"><input id="compTeam" placeholder="team name" value="${esc(st.team || '')}" spellcheck="false"><input id="compAud" placeholder="AUD tag" value="${esc(st.aud || '')}" spellcheck="false"><button class="btn" data-c="access">Save</button></div>${st.team_from_drive ? '<small class="cok">Filled in from the project drive (set on another PC of the team).</small>' : ''}</div>
      <div class="cstep"><b>2. The tunnel's token</b><small>Cloudflare shows it when the tunnel is made (the long text after "--token"). Kept encrypted on this PC for your Windows user.</small>
        <div class="crow"><input id="compTok" type="password" placeholder="${st.token_set ? 'Saved · paste a new one to change it' : 'Paste the token'}" autocomplete="off"><button class="btn" data-c="token">Save</button></div></div>
      <div class="cstep"><b>3. cloudflared</b><small>Cloudflare's connector, from Cloudflare's GitHub releases, checked against the checksum GitHub lists.</small>
        <div class="crow">${st.cloudflared ? '<span class="cok">On this PC</span>' : ins.state === 'running' ? `<span>${esc(ins.detail || 'Installing…')}</span>` : `<button class="btn" data-c="install">Install</button>${ins.state === 'failed' ? `<span class="cbad">${esc(ins.detail || '')}</span>` : ''}`}</div></div>
      <div class="cstep"><b>4. On</b><div class="crow"><label class="cswitch"><input type="checkbox" id="compOn"${st.on ? ' checked' : ''}${st.host && st.token_set && st.cloudflared && st.team && st.aud ? '' : ' disabled'}> Open this PC for companions</label>
        <span class="${t.state === 'on' ? 'cok' : t.error ? 'cbad' : ''}">${t.state === 'on' ? 'Tunnel connected' : t.state === 'starting' ? 'Connecting…' : t.error ? esc(t.error) : 'Off'}</span>${host && t.state === 'on' ? ` <span class="caddr">${host}</span>` : ''}</div></div>
      <div class="cstep"><b>Devices</b><small>${st.shared ? 'Paired once, a device works on every PC of the team (the list is on the project drive).' : 'Turn on sharing in the settings menu to pair a device once for every PC of the team.'}</small>
        ${pair && left ? `<div class="cpair"><span>Type this code on the device:</span><b>${esc(pair.code)}</b><small>valid ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}</small></div>` : `<div class="crow"><button class="btn pri" data-c="pair"${st.on && t.state === 'on' ? '' : ' disabled'}>Pair a device</button><small>Open ${host || 'the address'} on the device first.</small></div>`}
        ${(st.devices || []).length ? `<div class="cdevs">${st.devices.map(d => `<div><b>${esc(d.name)}</b><small>paired ${esc(new Date(d.t).toLocaleDateString())}</small><button class="link" data-c="remove" data-id="${esc(d.id)}">Remove</button></div>`).join('')}</div>` : ''}</div>
      ${(st.pcs || []).length ? `<div class="cstep"><b>The team's PCs</b>${st.pcs.map(p => `<div class="cpc"><i class="${p.open ? 'on' : ''}"></i>${esc(p.machine)} · ${esc(p.host)}</div>`).join('')}</div>` : ''}`;
  };
  const load = async body2 => {
    try { const r = await api('/api/companion', body2 || {action: 'status'}); st = r; if (r.pair) pair = {code: r.pair.code, until: Date.now() + r.pair.seconds * 1000}; draw(); }
    catch (err) { alert(err.message); }
  };
  await load();
  compTick = setInterval(() => { if (pair || (st && ((st.install || {}).state === 'running' || (st.tunnel || {}).state === 'starting'))) load(); else draw(); }, 2000);
  el.addEventListener('mousedown', e => { if (e.target === el) close(); });
  el.addEventListener('change', e => { if (e.target.id === 'compOn') load({action: 'set', on: e.target.checked}); });
  el.addEventListener('click', async e => {
    const b = e.target.closest('[data-c]'); if (!b) return;
    const c = b.dataset.c;
    if (c === 'close') close();
    else if (c === 'host') load({action: 'set', host: $('compHost').value.trim()});
    else if (c === 'access') load({action: 'set', team: $('compTeam').value.trim(), aud: $('compAud').value.trim()});
    else if (c === 'token') { const v = $('compTok').value.trim(); if (v) load({action: 'set', token: v}); }
    else if (c === 'install') load({action: 'install'});
    else if (c === 'pair') load({action: 'pair'});
    else if (c === 'remove' && await uiConfirm('Remove this device?\n\nIt can no longer open MenaProp until it is paired again.', 'Remove')) load({action: 'remove', id: b.dataset.id});
  });
}
if ($('compOpen')) $('compOpen').onclick = () => { $('bellPop').hidden = true; companionDialog(); };
async function settingsDialog() {
  const el = document.createElement('div');
  el.className = 'dlg'; el.id = 'setDlg';
  el.innerHTML = '<div class="dlgwin setdlg" role="dialog" aria-modal="true"><div class="nhead"><p class="dt">Claude and local model</p><button class="rbtn" data-s="close" title="Close">×</button></div><div class="setbody"><div class="msg">Reading…</div></div></div>';
  document.body.appendChild(el);
  const body = el.querySelector('.setbody');
  let tick = null;
  const close = () => { clearInterval(tick); el.remove(); document.removeEventListener('keydown', key, true); };
  const key = e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); } };
  document.addEventListener('keydown', key, true);
  const localStep = L => {
    const ins = L.install || {}, busy = ins.state === 'running';
    const where = L.running ? (L.gpu ? 'running on the graphics card' : 'running on the processor (Blender or Painter is open)') : 'starts when needed';
    const act = busy ? `<span>${esc(ins.detail || 'Downloading…')}</span>`
      : !L.installed ? `<button class="btn pri" data-s="lget">Download (${Math.round(L.size_mb / 1024 * 10) / 10} GB)</button>${ins.state === 'failed' ? `<span class="cbad">${esc(ins.detail || '')}</span>` : ''}`
      : `<label class="cswitch"><input type="checkbox" id="setLocal"${L.enabled ? ' checked' : ''}> Use it</label><span class="${L.enabled ? 'cok' : ''}">${L.enabled ? esc(where) : 'Off'}</span><button class="btn" data-s="ldel">Remove</button>`;
    return `<div class="cstep"><b>Local model (${esc(L.model)})</b><small>A small model that runs on this PC, free and offline, for small jobs: names a new conversation tab after its first answer, sorts a new app note you leave on Bug, drafts the Prism version note. The chats stay on Claude. While Blender or Painter is open it runs on the processor, so it takes nothing from a bake.</small>
        <div class="crow">${act}</div>${L.error && L.enabled ? `<small class="cbad">${esc(L.error)}</small>` : ''}</div>`;
  };
  let mcp = null;
  const mcpStep = m => `<div class="cstep"><b>MenaProp in Claude Code (MCP)</b><small>Claude Code, and other programs that speak MCP, can use MenaProp: look at the objects, start new ones, change them, send them to Prism, delete. <b>Paid steps, publishing and deleting run at once</b>, without a question here; Claude Code asks by its own permission settings. MenaProp opens by itself when it is closed.</small>
        <div class="crow">${!m.claude ? '<span class="cwarn">Claude Code is not on this PC</span>' : m.connected ? '<span class="cok">Connected</span><button class="btn" data-s="mdel">Remove</button>' : `<button class="btn pri" data-s="madd">Connect</button>${m.other ? '<span class="cwarn">Connected to another copy of MenaProp</span>' : ''}`}<button class="btn" data-s="mcopy" title="For Claude Desktop, Cursor and others: their MCP settings file">Copy the settings for other programs</button></div>
        ${m.connected ? '<small>Claude Code sessions that are open now see it after they start again.</small>' : ''}</div>`;
  const mcpLoad = async action => { try { mcp = await api('/api/mcp', {action}); const el2 = body.querySelector('.mcpstep'); if (el2) el2.innerHTML = mcpStep(mcp); } catch (err) { alert(err.message); } };
  const draw = st => {
    API_KEY_SET = !!st.key_set;
    const L = st.local || {};
    clearInterval(tick); tick = null;
    if ((L.install || {}).state === 'running') tick = setInterval(() => load(), 1500);
    body.innerHTML = `<div class="mcpstep">${mcp ? mcpStep(mcp) : ''}</div>` + localStep(L) + `
      <div class="cstep"><b>Anthropic API key</b><small>Chats use your Max plan. A chat you switch to <b>API credits</b> (the button under its message box, or /api on) spends this key instead; the other chats stay on the Max plan. Make the key in the Claude Console, in the organisation that has the credits. It is kept encrypted on this PC for your Windows user and never shown again.</small>
        <div class="crow"><input id="setKey" type="password" placeholder="${st.key_set ? 'Saved · paste a new one to change it' : 'sk-ant-…'}" autocomplete="off" spellcheck="false"><button class="btn" data-s="save">Save</button>${st.key_set ? '<button class="btn" data-s="remove">Remove</button>' : ''}</div>
        <div class="crow">${st.key_set ? '<span class="cok">A key is saved</span>' : '<span class="cwarn">No key saved</span>'}</div></div>`;
  };
  const load = async body2 => {
    try { const r = await api('/api/settings', body2 || {}); if (document.body.contains(el)) draw(r); if (body2) refresh(); }
    catch (err) { clearInterval(tick); alert(err.message); }
  };
  await load();
  mcpLoad('status');
  el.addEventListener('mousedown', e => { if (e.target === el) close(); });
  el.addEventListener('change', e => { if (e.target.id === 'setLocal') load({local: e.target.checked ? 'on' : 'off'}); });
  el.addEventListener('click', async e => {
    const b = e.target.closest('[data-s]'); if (!b) return;
    if (b.dataset.s === 'close') close();
    else if (b.dataset.s === 'madd' || b.dataset.s === 'mdel') { b.disabled = true; await mcpLoad(b.dataset.s === 'madd' ? 'connect' : 'remove'); b.disabled = false; }
    else if (b.dataset.s === 'mcopy') { try { await navigator.clipboard.writeText(mcp.config); toast('<span>Copied</span>', 2500); } catch (err) { alert(mcp.config); } }
    else if (b.dataset.s === 'lget') load({local: 'install'});
    else if (b.dataset.s === 'ldel' && await uiConfirm('Remove the local model?\n\nIts files (about 2.7 GB) are deleted from this PC. Download it again any time.', 'Remove')) load({local: 'remove'});
    else if (b.dataset.s === 'save') { const v = $('setKey').value.trim(); if (v) load({key: v}); }
    else if (b.dataset.s === 'remove' && await uiConfirm('Remove the API key?\n\nChats set to API credits stop until a key is saved again or they are switched back to Max.', 'Remove')) load({key: ''});
  });
}
if ($('settingsOpen')) $('settingsOpen').onclick = () => { $('bellPop').hidden = true; settingsDialog(); };
// the Android app (android/, served at /MenaProp-Companion.apk): offered on an Android phone in the browser, not inside
// the app itself; a band once (until closed) and a link in the settings menu
function apkOffer(c) {
  const ua = navigator.userAgent;
  if (!REMOTE || !c || !c.apk || !/Android/i.test(ua) || /MenaPropApp/.test(ua)) return;
  if (!$('apkLink')) {
    const a = document.createElement('a');
    a.id = 'apkLink'; a.className = 'wnopen'; a.href = '/MenaProp-Companion.apk'; a.textContent = 'Android app (APK)';
    a.title = 'MenaProp as an app on this phone: full screen, under transparent system bars';
    $('wnOpen').before(a);
  }
  if (localStorage.getItem('mp_apk_band') === 'closed' || $('apkBand')) return;
  const b = document.createElement('div');
  b.id = 'apkBand';
  b.innerHTML = '<span>MenaProp is also an Android app: full screen, transparent bars.</span><a class="btn pri" href="/MenaProp-Companion.apk">Download</a><button type="button" class="link" data-x>Not now</button>';
  b.addEventListener('click', e => { if (e.target.closest('[data-x],a')) { localStorage.setItem('mp_apk_band', 'closed'); b.remove(); } });
  document.body.appendChild(b);
}
// on a companion device the settings menu also has the PC it works on and the team's other PCs
function pcList(c) {
  if (!REMOTE || !c) return;
  const pcs = c.pcs || [], here = c.here || location.hostname, me = pcs.find(p => p.host === here) || {machine: here.split('.')[0], host: here};
  const row = (p, on) => `<button type="button" class="pcrow${on ? ' on' : ''}"${on || !p.open ? ' disabled' : ` data-pc="${esc(p.host)}"`}><i class="${on || p.open ? 'on' : ''}"></i><span><b>${esc(p.machine)}</b><small>${esc(p.host)}</small></span><em>${on ? 'This one' : p.open ? 'Switch' : 'Closed'}</em></button>`;
  const h = '<small>PC</small>' + row(me, true) + pcs.filter(p => p.host !== here).map(p => row(p, false)).join('');
  if (keys.pcs !== h) { $('pcList').innerHTML = h; $('pcList').hidden = false; keys.pcs = h; }
}
$('pcList').onclick = e => { const b = e.target.closest('[data-pc]'); if (b) location.href = 'https://' + b.dataset.pc + '/'; };
function chips(st) {
  const up = st.update || {};
  if (up.result) {
    const rk = `${up.result.t || 0}|${up.result.version || ''}|${up.result.ok ? 1 : 0}`;
    if (updResultKey !== rk) {
      updResultKey = rk;
      toast(up.result.ok ? `<span>Updated to <b>v${esc(up.result.version)}</b></span>`
        : `<span class="bad">The update did not finish: ${esc(up.result.error || 'unknown error')}</span>`, 12000);
    }
  }
  updAuto = up.auto || null;
  updateAutoDraw();
  if (updAuto && !updTick) updTick = setInterval(updateAutoDraw, 500);
  const autoSec = updAuto ? Math.max(0, Math.ceil(updAuto.at - Date.now() / 1000)) : 0;
  const t = {connected: ['ok', 'Tripo'], 'needs-login': ['warn', 'Tripo: sign-in needed'], missing: ['bad', 'Tripo not added'],
             'no-claude': ['bad', 'Claude Code missing'], unknown: ['warn', 'Tripo ?'], null: ['', 'Tripo…']}[st.tripo] || ['', 'Tripo'];
  // quiet when everything is fine: only problems are shown
  const h = [t[0] === 'warn' || t[0] === 'bad' ? `<span class="chip ${t[0]}" title="Check again" id="tripoChip" style="cursor:pointer"><i></i>${t[1]}</span>` : '',
    st.painter ? '' : `<span class="chip bad"><i></i>Painter missing</span>`,
    st.blender ? '' : `<span class="chip bad"><i></i>Blender missing</span>`,
    st.claude_found ? '' : `<span class="chip bad"><i></i>Claude Code missing</span>`,
    (t[0] === 'warn' && st.tripo !== 'unknown') || t[0] === 'bad' || !st.painter || !st.blender || !st.claude_found
      ? `<a class="chip" href="/?setup=1&t=${encodeURIComponent(TOKEN)}" style="text-decoration:none;cursor:pointer" title="Open the setup checklist">Open setup</a>` : '',
    updAuto ? `<span class="chip ok" id="updAutoChip"><i></i>Updating to v${esc(updAuto.version)} in ${autoSec} s <button type="button" class="link" data-upost>Not now</button></span>`
      : up.available ? `<span class="chip ok" id="updChip" style="cursor:pointer" title="${esc(up.notes || 'Update MenaProp')}"><i></i>v${esc(up.latest)} is out</span>` : '',
    prismChip(st)].join('');
  if (keys.chips !== h) {
    $('chips').innerHTML = h; $('chips').hidden = !h; keys.chips = h; $('bellDot').hidden = !h; $('bellQuiet').hidden = !!h;
    if ($('updChip')) $('updChip').onclick = () => updateDialog(LAST_ST && LAST_ST.update);
    if ($('updAutoChip')) $('updAutoChip').onclick = e => { if (e.target.closest('[data-upost]')) updatePostpone(); };
    if ($('prismUpd')) $('prismUpd').onclick = () => prismUpdate(LAST_ST);
    if ($('tripoChip')) $('tripoChip').onclick = async () => { $('tripoChip').lastChild.textContent = 'Tripo…'; try { await api('/api/tripo-check', {}); } catch (e) {} keys.chips = null; refresh(); };
  }
}
function render() {
  renderList(); renderChat(); renderView(); remoteSync();
  const isNew = !$('newv').hidden, back = isNew && JOBS.length > 0;
  document.querySelector('.app').classList.toggle('wide', /^(asset|cmp):/.test(sel || ''));        // these pages have no model to show
  if (!isNew && sel) lastSel = sel;
  document.querySelector('.app').classList.toggle('newmode', isNew);
  $('psub').hidden = !isNew; $('nvBack').hidden = $('nvCancel').hidden = !back;
  $('ptitle').textContent = sel === 'new' ? 'New object' : (sel || '').startsWith('asset:') ? 'Asset' : (sel || '').startsWith('cmp:') ? 'Compare' : 'MenaProp';
}
let lastSel = null;
$('nvBack').onclick = () => select(lastSel && lastSel !== 'new' ? lastSel : 'master');
$('nvCancel').onclick = () => { resetNew(); setMode(mode); $('nvBack').onclick(); };
// viewer: the segmented view control drives the (hidden) view select the viewer listens to
function segDraw() { document.querySelectorAll('#vSeg [data-v]').forEach(b => b.classList.toggle('on', b.dataset.v === $('vMode').value)); }
$('vSeg').onclick = e => { const b = e.target.closest('[data-v]'); if (!b) return; $('vMode').value = b.dataset.v; $('vMode').dispatchEvent(new Event('change', {bubbles: true})); segDraw(); };
segDraw();
// top bar: library on / off, search, status pop-up
$('menuBtn').onclick = () => { if (sheetMode()) { drawer(!document.body.classList.contains('drawer')); return; } document.querySelector('.app').classList.toggle('noside'); };
$('bellBtn').onclick = e => { e.stopPropagation(); $('bellPop').hidden = !$('bellPop').hidden; };
document.addEventListener('click', e => { if (!e.target.closest('.bellwrap')) $('bellPop').hidden = true; });
// the search in the top bar: every object and asset by name or path, from anywhere in the app (Ctrl K)
let topIdx = 0;
function topHits() {
  const q = $('topQ').value.trim().toLowerCase();
  if (!q) return null;
  return entries().filter(e => e.path.toLowerCase().includes(q) || e.jobs.some(j => j.name.toLowerCase().includes(q)))
    .sort((x, y) => (y.jobs.length ? 1 : 0) - (x.jobs.length ? 1 : 0) || x.name.localeCompare(y.name)).slice(0, 12);
}
function drawTop() {
  const hits = topHits(), pop = $('topPop');
  pop.hidden = hits === null;
  if (hits === null) return;
  topIdx = Math.max(0, Math.min(topIdx, hits.length - 1));
  pop.innerHTML = hits.length ? hits.map((e, i) => `<button type="button" data-go="${esc(e.sel)}" class="${i === topIdx ? 'on' : ''}">${e.img ? `<img src="${e.img}" alt="" loading="lazy">` : '<span class="ph"></span>'}
      <span class="t"><b>${esc(e.name)}</b><small>${esc(e.path.split('/').slice(0, -1).join(' / ') || e.sub)}</small></span>${badge(e)}</button>`).join('')
    : `<div class="none">${PLIB.loading && !PLIB.tree ? 'Still reading the Prism project…' : 'Nothing matches'}</div>`;
}
function topGo(id) { $('topQ').value = ''; $('topQ').blur(); drawTop(); document.querySelector('.app').classList.remove('noside'); select(id); }
$('topQ').addEventListener('input', () => { topIdx = 0; drawTop(); });
$('topQ').addEventListener('focus', drawTop);
$('topQ').addEventListener('keydown', e => {
  const hits = topHits() || [];
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); topIdx = (topIdx + (e.key === 'ArrowDown' ? 1 : hits.length - 1)) % Math.max(1, hits.length); drawTop(); const on = $('topPop').querySelector('.on'); if (on) on.scrollIntoView({block: 'nearest'}); }
  else if (e.key === 'Enter' && hits[topIdx]) { e.preventDefault(); topGo(hits[topIdx].sel); }
  else if (e.key === 'Escape') { e.stopPropagation(); $('topQ').value = ''; $('topQ').blur(); drawTop(); }
});
$('topPop').addEventListener('mousedown', e => { const b = e.target.closest('[data-go]'); if (b) { e.preventDefault(); topGo(b.dataset.go); } });
document.addEventListener('click', e => { if (!e.target.closest('.swrap')) $('topPop').hidden = true; });
document.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); $('topQ').focus(); $('topQ').select(); } });
let refreshFails = 0;
async function refresh() {
  try {
    const st = await api('/api/state');
    $('ver').textContent = 'v' + st.version;
    JOBS = st.jobs; loaded = true; MATP = st.material_params || {}; if (st.prices && JSON.stringify(st.prices) !== JSON.stringify(PRICES)) { PRICES = st.prices; setMode(mode); } renderSpend(st.costs_month || {}); renderCredits(st.credits); APP_NOTES = st.app_notes || []; archSet(st.archived); APP_NOTES_SHARED = !!st.app_notes_shared; renderAppNotes(); MASTER = st.master || MASTER; if (st.unity) UNITY = st.unity; if (PRISM !== (st.prism_available !== false)) { PRISM = st.prism_available !== false; keys = {}; } EXPORT_FOLDER = st.export_folder || ''; ZBRUSH = !!st.zbrush; if (st.nomad && JSON.stringify(st.nomad) !== JSON.stringify(NOMAD)) { NOMAD = st.nomad; keys.edit = null; } shareDraw(st.share || {}); if (st.claude) CLAUDE = st.claude; API_KEY_SET = !!st.api_key_set; LOCAL_LLM = !!st.local_llm; CTX_WARN = st.ctx_warn || CTX_WARN; hfDirect(!!st.higgsfield_direct); chips(st); apkOffer(st.companion); pcList(st.companion);
    if (HUNYUAN !== !!st.hunyuan || HUNYUAN_MODEL !== st.hunyuan_model) { HUNYUAN = !!st.hunyuan; HUNYUAN_MODEL = st.hunyuan_model || ''; setMode(mode); }
    if (st.prism_lib && st.prism_lib.rev !== PLIB.rev) loadLibrary(false);
    if (sel !== 'new' && sel !== 'master' && !/^(asset|cmp):/.test(sel || '') && !current()) sel = JOBS.length ? 'master' : 'new';
    render();
    refreshFails = 0;
  } catch (e) {
    // one lost request (a phone on a weak connection) is not "closed": say so only when it keeps failing
    if (++refreshFails < 3 && !updInstalling) return;
    $('chips').hidden = false;
    $('chips').innerHTML = updInstalling ? `<span class="chip ok"><i></i>Updating… MenaProp opens again in a minute</span>`
      : `<span class="chip bad"><i></i>The app is closed: open MenaProp again</span>`;
    keys.chips = null;
  }
}
try { if (localStorage.getItem('mp_fourviews') === '1') { $('fMv').checked = true; setMode(mode); } } catch (e) { /* no storage */ }   // set on the first-run rack
refresh().then(() => { if (location.hash === '#new') { history.replaceState(null, '', location.pathname + location.search); select('new'); } });
setInterval(refresh, 1500);
loadLibrary(false).then(loadPrismList);
loadLooks();
window.MP_OK = true;               // app.js ran to its end: index.html's "could not start" bar stays away
