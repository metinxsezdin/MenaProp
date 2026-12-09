// MenaProp 3D viewer (served as /viewer.js, an ES module; three.js comes from /vendor through the import map).
// One renderer for two places: the small view of the selected prop in the right panel (#stage), and the full viewer
// over the whole window (#fv, design "MenaProp — Fullscreen 3D Viewer"). The model is its preview GLB (low-poly + the
// Unity maps). Object facts and actions come from app.js through window.mpViewInfo() and window.mpView.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const stage = $('stage'), msg = $('vMsg'), fv = $('fv'), fvStage = $('fvStage');
const original = new Map();                 // mesh -> its own material (the view modes swap in others)
let model = null, home = null, loadId = 0, box = null, full = false, note = 'Select an object';
let MATS = [], BASE = new Map(), STATS = null, info = null, infoKey = '', infoId = null;

const renderer = new THREE.WebGLRenderer({antialias: true, alpha: true});
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
stage.prepend(renderer.domElement);
const scene = new THREE.Scene();
scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture;
const key = new THREE.DirectionalLight(0xffffff, 1.4); scene.add(key, key.target);
// ground shadow: the key light casts a soft shadow onto an invisible floor under the object (only the shadow shows,
// so it works on every background); it follows the light when it is moved
renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.VSMShadowMap;      // VSM: a really blurred edge
key.castShadow = true; key.shadow.mapSize.set(1024, 1024); key.shadow.radius = 12; key.shadow.blurSamples = 25;     // more blur fades thin parts away
const floor = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShadowMaterial({opacity: 0.42, depthWrite: false}));
floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; floor.visible = false; scene.add(floor);
const camera = new THREE.PerspectiveCamera(35, 1, 0.001, 1000);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true; controls.autoRotate = true; controls.autoRotateSpeed = 1.2;

// helpers of the full viewer: floor grid, axes, size box
const grid = new THREE.GridHelper(1, 24, 0xffffff, 0xffffff);
grid.material.transparent = true; grid.material.opacity = 0.55; grid.material.depthWrite = false; grid.visible = false; scene.add(grid);
const axes = new THREE.AxesHelper(1); axes.material.depthTest = false; axes.renderOrder = 2; axes.visible = false; scene.add(axes);
const sizeBox = new THREE.Box3Helper(new THREE.Box3(), 0xe86a3e); sizeBox.visible = false; scene.add(sizeBox);

// light: the key light around the object (angle and height), the studio environment, exposure
const LIGHT0 = {az: 0.675, el: 0.753, key: 1.4, env: 1, exposure: 1};
const LIGHT = Object.assign({}, LIGHT0);
function placeLight() {
  const r = home ? home.dist : 3, c = home ? home.target : new THREE.Vector3();
  key.target.position.copy(c);
  key.position.set(Math.sin(LIGHT.az) * Math.cos(LIGHT.el), Math.sin(LIGHT.el), Math.cos(LIGHT.az) * Math.cos(LIGHT.el)).multiplyScalar(r).add(c);
  key.intensity = LIGHT.key; scene.environmentIntensity = LIGHT.env; renderer.toneMappingExposure = LIGHT.exposure;
  if (box) {                            // the shadow camera covers the object and its shadow, also with a low light
    const s = box.getSize(new THREE.Vector3()), big = Math.max(s.x, s.y, s.z), sc = key.shadow.camera;
    sc.left = sc.bottom = -big * 2; sc.right = sc.top = big * 2;
    sc.near = Math.max(r - big * 3, r * 0.01); sc.far = r + big * 3; sc.updateProjectionMatrix();
    key.shadow.bias = -0.0001; key.shadow.normalBias = big * 0.004;
  }
}

const host = () => full ? fvStage : stage;
function resize() {
  const h = host(), w = h.clientWidth, hh = h.clientHeight;
  if (!w || !hh) return;
  renderer.setSize(w, hh, false); camera.aspect = w / hh; camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(stage);
new ResizeObserver(resize).observe(fvStage);
window.addEventListener('resize', resize);
function frame(obj) {
  // Fit height into the vertical and width into the horizontal field of view (the panel is often taller than wide),
  // from the front of the box, with a margin for the 3/4 view and the toolbars.
  const b = obj.isBox3 ? obj : new THREE.Box3().setFromObject(obj), c = b.getCenter(new THREE.Vector3()), s = b.getSize(new THREE.Vector3());
  const vfov = THREE.MathUtils.degToRad(camera.fov), hfov = 2 * Math.atan(Math.tan(vfov / 2) * camera.aspect);
  const wide = Math.max(s.x, s.z);
  const d = (Math.max((s.y / 2) / Math.tan(vfov / 2), (wide / 2) / Math.tan(hfov / 2)) + wide / 2) * (full ? 1.3 : 1.12);
  camera.near = d / 100; camera.far = d * 100; camera.updateProjectionMatrix();
  home = {pos: c.clone().add(new THREE.Vector3(0.35, 0.25, 1).normalize().multiplyScalar(d)), target: c, dist: d};
  camera.position.copy(home.pos); controls.target.copy(c); controls.update();
  anim = null; placeLight();
}

// ---------------------------------------------------------------- view modes
const VS = 'varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }';
const FS = 'uniform sampler2D t; uniform int ch; varying vec2 vUv; void main() { vec4 c = texture2D(t, vUv);'
         + ' float v = ch == 0 ? c.r : ch == 1 ? c.g : c.b; gl_FragColor = ch == 3 ? vec4(c.rgb, 1.0) : vec4(vec3(v), 1.0); }';
function chan(tex, ch, k) {     // one channel of a data map (roughness G, metal B, AO R) or a map's raw colours, unconverted
  if (!tex) return new THREE.MeshBasicMaterial({color: new THREE.Color().setScalar(k ?? 0.5)});
  return new THREE.ShaderMaterial({uniforms: {t: {value: tex}, ch: {value: ch}}, vertexShader: VS, fragmentShader: FS});
}
let CHECKER = null;
function checker() {
  if (CHECKER) return CHECKER;
  const c = document.createElement('canvas'); c.width = c.height = 512;
  const g = c.getContext('2d');
  g.textAlign = 'center'; g.textBaseline = 'middle'; g.font = '600 17px Manrope, sans-serif';
  for (let y = 0; y < 8; y++) for (let x = 0; x < 8; x++) {
    const odd = (x + y) % 2;
    g.fillStyle = odd ? `hsl(${14 + x * 42} 52% 60%)` : '#f4efe9'; g.fillRect(x * 64, y * 64, 64, 64);
    g.fillStyle = odd ? '#fff' : '#1f1d1b'; g.fillText(String.fromCharCode(65 + x) + (y + 1), x * 64 + 32, y * 64 + 32);
  }
  CHECKER = new THREE.CanvasTexture(c); CHECKER.colorSpace = THREE.SRGBColorSpace; CHECKER.flipY = false;
  CHECKER.wrapS = CHECKER.wrapT = THREE.RepeatWrapping; CHECKER.repeat.set(2, 2);
  return CHECKER;
}
function derived(mode, m) {
  const d = derive(mode, m);
  if (d !== m) d.side = m.side;                           // double-sided parts stay visible in every mode
  return d;
}
function derive(mode, m) {
  switch (mode) {
    case 'pbr': case 'lit': return m;
    case 'basecolor': case 'map:base': return new THREE.MeshBasicMaterial({map: m.map, color: m.map ? 0xffffff : m.color});
    case 'normal': case 'normals': return new THREE.MeshNormalMaterial({normalMap: m.normalMap, normalScale: m.normalScale});
    case 'uv': return new THREE.MeshBasicMaterial({map: checker()});
    case 'map:rough': return chan(m.roughnessMap, 1, m.roughness);
    case 'map:metal': return chan(m.metalnessMap, 2, m.metalness);
    case 'map:ao': return chan(m.aoMap, 0, 1);
    case 'map:normal': return chan(m.normalMap, 3, 0.5);
    default: return new THREE.MeshStandardMaterial({color: 0xbdbab5, roughness: 0.65, metalness: 0, normalMap: m.normalMap});   // clay, wire
  }
}
const wireMat = new THREE.MeshBasicMaterial({color: 0x1f1d1b, wireframe: true, transparent: true, opacity: 0.32});
function wires(on) {
  model.traverse(o => {
    if (!o.isMesh || o.userData.overlay) return;
    let w = o.userData.wire;
    if (on && !w) { w = new THREE.Mesh(o.geometry, wireMat); w.userData.overlay = true; o.add(w); o.userData.wire = w; }
    if (w) w.visible = on;
  });
}
// Fur cards (meshes named Fur*): seen from both sides, but the normal is NEVER flipped on the back face. The normals were
// transferred from the smooth body so the coat shades as one volume; three.js' DoubleSide flips them on every card seen
// from behind, and the coat looks like broken glass (the groom notes; FurCards.shader in Unity does the same).
const NOFLIP = THREE.ShaderChunk.normal_fragment_begin.replace('normal *= faceDirection;', '');
// the tips thin out like FurCards.shader's _TIPFADE: past 55 % of the card (vertex alpha, root 0, tip 1) pixels drop in a
// fixed screen pattern, so a coat ends soft instead of in hard points
const TIPFADE = `#ifdef USE_COLOR_ALPHA
  float furT = clamp((vColor.a - 0.55) / 0.45, 0.0, 1.0);
  if (fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715)))) < furT * 0.98) discard;
#endif`;
const furFixed = new WeakSet();
function furFix(o) {
  if (!o.isMesh || !/^Fur/.test(o.name)) return;
  for (const m of [].concat(o.material)) {
    if (!m || furFixed.has(m)) continue;
    furFixed.add(m); m.side = THREE.DoubleSide;
    const prev = m.onBeforeCompile;
    m.onBeforeCompile = (sh, r) => {
      if (prev) prev(sh, r);
      sh.fragmentShader = sh.fragmentShader.replace('#include <normal_fragment_begin>', NOFLIP)
        .replace('#include <clipping_planes_fragment>', '#include <clipping_planes_fragment>\n' + TIPFADE);
    };
    m.customProgramCacheKey = () => 'fur-noflip'; m.needsUpdate = true;
  }
}
let shade = 'lit', mapView = null;
function applyMode() {
  if (!model) return;
  const mode = full ? (mapView ? 'map:' + mapView : shade) : $('vMode').value;
  const wire = !full && $('vWire').classList.contains('on');
  model.traverse(o => {
    if (!o.isMesh || o.userData.overlay) return;
    if (!original.has(o)) original.set(o, o.material);
    const m = original.get(o);
    if (o.material !== m) o.material.dispose();
    o.material = derived(mode, m);
    m.wireframe = wire && o.material === m;
    if (o.material !== m) o.material.wireframe = wire;
    furFix(o);
  });
  wires(full && mode === 'wire');
}
// Designer slider preview: the maps sbsrender made from values not applied yet go on the model in place of its own
// (base colour; grey roughness and metallic maps read through G and B, as glTF does); previewClear puts them back.
const SAVED = new Map();               // material -> its own maps and factors while a preview is shown
let PREVIEW_TEX = [], previewId = 0;
function loadTex(url) { return new Promise((res, rej) => new THREE.TextureLoader().load(url, res, undefined, rej)); }
async function previewMaps(urls) {
  if (!model) return false;
  const id = ++previewId, owner = model;
  const [bc, r, mt] = await Promise.all([loadTex(urls.basecolor), loadTex(urls.roughness), loadTex(urls.metallic)]);
  if (id !== previewId || model !== owner) { [bc, r, mt].forEach(t => t.dispose()); return false; }
  bc.colorSpace = THREE.SRGBColorSpace;
  [bc, r, mt].forEach(t => { t.flipY = false; t.needsUpdate = true; });        // glTF's UV orientation
  MATS.forEach(m => {
    if (!SAVED.has(m)) SAVED.set(m, {map: m.map, roughnessMap: m.roughnessMap, metalnessMap: m.metalnessMap, roughness: m.roughness, metalness: m.metalness});
    m.map = bc; m.roughnessMap = r; m.metalnessMap = mt; m.roughness = 1; m.metalness = 1; m.needsUpdate = true;
  });
  PREVIEW_TEX.forEach(t => t.dispose()); PREVIEW_TEX = [bc, r, mt];
  THUMBS.clear(); applyMode(); renderPane();
  return true;
}
function previewClear() {
  previewId++;
  SAVED.forEach((s, m) => { Object.assign(m, s); m.needsUpdate = true; });
  SAVED.clear(); PREVIEW_TEX.forEach(t => t.dispose()); PREVIEW_TEX = [];
  if (model) { THUMBS.clear(); applyMode(); renderPane(); }
}
// comparing two versions: the other one stands beside the object in the same scene (same light, shadow and turntable)
let cmp = null, cmpId = 0, shown = Promise.resolve();
function cmpDrop() {
  cmpId++;
  if (!cmp) return;
  scene.remove(cmp);
  cmp.traverse(o => { if (o.isMesh) { o.geometry.dispose(); [].concat(o.material).forEach(m => m.dispose()); } });
  cmp = null;
}
function frameAll() {
  const b = new THREE.Box3().setFromObject(model);
  if (cmp) b.union(new THREE.Box3().setFromObject(cmp));
  frame(b);
}
// ---------------------------------------------------------------- animation (2026-12-07): a rigged GLB's clips
// (rigging/rig_build.py writes rig/<name>_rigged.glb next to the FBX, one glTF animation per clip)
let mixer = null, clips = [], action = null, clipIdx = 0, playing = false, lastNow = 0;
function animReset() {
  if (mixer) { mixer.stopAllAction(); mixer.uncacheRoot(mixer.getRoot()); }
  mixer = null; clips = []; action = null; clipIdx = 0; playing = false;
  animDraw();
}
function animSetup(gltf) {
  animReset();
  if (!gltf.animations || !gltf.animations.length) return;
  mixer = new THREE.AnimationMixer(gltf.scene);
  clips = gltf.animations;
  clipPick(0, true);
}
function clipPick(i, play) {
  if (!mixer || !clips[i]) return;
  if (action) action.stop();
  clipIdx = i; action = mixer.clipAction(clips[i]);
  action.reset(); action.setLoop(LOOP ? THREE.LoopRepeat : THREE.LoopOnce, Infinity); action.clampWhenFinished = true;
  action.timeScale = ASPEED; action.play(); playing = !!play; action.paused = !playing;
  if (!playing) mixer.update(0);
  animDraw();
}
let LOOP = localStorage.getItem('mp.animloop') !== '0', ASPEED = +localStorage.getItem('mp.animspeed') || 1;
const ASPEEDS = [0.25, 0.5, 1, 2];
function animStep(now) {
  const dt = lastNow ? Math.min(0.1, (now - lastNow) / 1000) : 0; lastNow = now;
  if (!mixer || !action) return;
  if (playing) mixer.update(dt);
  if (playing && !LOOP && action.time >= clips[clipIdx].duration - 1e-3) { playing = false; animDraw(); }
  animTimeDraw();
}
// the clip bar: under the small view and in the full viewer (the same element moves with the renderer)
const abar = document.createElement('div');
abar.className = 'animbar'; abar.id = 'animBar'; abar.hidden = true;
abar.innerHTML = '<button type="button" data-an="play" title="Play / pause (Space in the full viewer)"></button>'
  + '<select data-an="clip" title="Clip" data-native></select><input type="range" data-an="scrub" min="0" max="1000" value="0" title="Scrub">'
  + '<span class="atime"></span><button type="button" data-an="loop" title="Loop the clip">Loop</button>'
  + '<button type="button" data-an="speed" title="Playback speed"></button>';
function animDraw() {
  abar.hidden = !clips.length;
  if (abar.parentNode !== host()) host().appendChild(abar);
  if (!clips.length) return;
  const sel = abar.querySelector('[data-an="clip"]');
  const opts = clips.map((c, i) => `<option value="${i}">${esc(c.name || 'Clip ' + (i + 1))} · ${c.duration.toFixed(1)} s</option>`).join('');
  if (sel.dataset.k !== opts) { sel.innerHTML = opts; sel.dataset.k = opts; }
  sel.value = String(clipIdx);
  abar.querySelector('[data-an="play"]').textContent = playing ? '❚❚' : '▶';
  abar.querySelector('[data-an="loop"]').classList.toggle('on', LOOP);
  abar.querySelector('[data-an="speed"]').textContent = ASPEED + '×';
  animTimeDraw();
}
function animTimeDraw() {
  if (!action || abar.hidden) return;
  const d = clips[clipIdx].duration || 1, t = action.time % (d + 1e-6);
  const sc = abar.querySelector('[data-an="scrub"]');
  if (document.activeElement !== sc) sc.value = String(Math.round(t / d * 1000));
  abar.querySelector('.atime').textContent = `${t.toFixed(2)} / ${d.toFixed(2)} s`;
}
function animToggle() {
  if (!action) return;
  if (!playing && !LOOP && action.time >= clips[clipIdx].duration - 1e-3) action.time = 0;
  playing = !playing; action.paused = !playing; animDraw();
}
abar.addEventListener('click', e => {
  const b = e.target.closest('button[data-an]'); if (!b) return;
  if (b.dataset.an === 'play') animToggle();
  if (b.dataset.an === 'loop') { LOOP = !LOOP; localStorage.setItem('mp.animloop', LOOP ? '1' : '0'); clipPick(clipIdx, playing); }
  if (b.dataset.an === 'speed') { ASPEED = ASPEEDS[(ASPEEDS.indexOf(ASPEED) + 1) % ASPEEDS.length]; localStorage.setItem('mp.animspeed', ASPEED); if (action) action.timeScale = ASPEED; animDraw(); }
});
abar.addEventListener('change', e => { if (e.target.dataset.an === 'clip') clipPick(+e.target.value, true); });
abar.addEventListener('input', e => {
  if (e.target.dataset.an !== 'scrub' || !action) return;
  playing = false; action.paused = true; action.time = +e.target.value / 1000 * clips[clipIdx].duration; mixer.update(0); animDraw();
});
document.addEventListener('keydown', e => {
  if (full && e.code === 'Space' && clips.length && !e.target.closest('input,textarea,select')) { e.preventDefault(); animToggle(); }
});
// for the turntable: put the clip at a time (seconds) and show it, whatever the playing state
function animAt(t) { if (action) { action.paused = true; action.time = t; mixer.update(0); } }

function drop() {
  cmpDrop(); animReset();
  SAVED.clear(); PREVIEW_TEX.forEach(t => t.dispose()); PREVIEW_TEX = []; previewId++;
  if (!model) return;
  scene.remove(model);
  model.traverse(o => { if (o.isMesh && !o.userData.overlay && original.has(o) && o.material !== original.get(o)) o.material.dispose(); });
  original.clear(); model = null; box = null; MATS = []; BASE = new Map(); STATS = null; mapView = null; pin = null;
}
function collect() {             // what the stats and the inspector show: triangles, vertices, materials, maps
  let tris = 0, verts = 0, meshes = 0;
  const geos = new Set(), tex = new Set();
  model.traverse(o => {
    if (!o.isMesh || o.userData.overlay) return;
    meshes++;
    const g = o.geometry;
    if (!geos.has(g)) { geos.add(g); verts += g.attributes.position.count; tris += (g.index ? g.index.count : g.attributes.position.count) / 3; }
    const m = original.get(o) || o.material;
    if (!MATS.includes(m)) {
      MATS.push(m);
      BASE.set(m, {roughness: m.roughness, metalness: m.metalness, env: m.envMapIntensity ?? 1, ns: m.normalScale ? m.normalScale.clone() : null});
    }
    ['map', 'roughnessMap', 'metalnessMap', 'normalMap', 'aoMap', 'emissiveMap'].forEach(k => { if (m[k]) tex.add(m[k]); });
  });
  const s = box.getSize(new THREE.Vector3());
  STATS = {tris: Math.round(tris), verts, meshes, mats: MATS.length, maps: tex.size,
           px: Math.max(0, ...[...tex].map(t => (t.image && t.image.width) || 0)), size: s};
  Object.assign(STATS, texelArea());
}
// texture budget: the surface of the object (m²) and how much of the UV square it uses; texel density = map size x
// sqrt(uv / surface) pixels per metre. Only the textured main mesh counts (not glass or other separate parts).
function texelArea() {
  let world = 0, uv = 0;
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3();
  model.updateMatrixWorld(true);
  model.traverse(o => {
    if (!o.isMesh || o.userData.overlay || o.userData.part) return;
    const g = o.geometry, p = g.attributes.position, t = g.attributes.uv, m = original.get(o) || o.material;
    if (!t || !m || !m.map) return;
    const n = g.index ? g.index.count : p.count, idx = i => g.index ? g.index.getX(i) : i;
    for (let i = 0; i < n; i += 3) {
      const i0 = idx(i), i1 = idx(i + 1), i2 = idx(i + 2);
      a.fromBufferAttribute(p, i0).applyMatrix4(o.matrixWorld); b.fromBufferAttribute(p, i1).applyMatrix4(o.matrixWorld);
      c.fromBufferAttribute(p, i2).applyMatrix4(o.matrixWorld);
      world += b.sub(a).cross(c.sub(a)).length() / 2;
      const u0 = t.getX(i0), v0 = t.getY(i0);
      uv += Math.abs((t.getX(i1) - u0) * (t.getY(i2) - v0) - (t.getX(i2) - u0) * (t.getY(i1) - v0)) / 2;
    }
  });
  return {surface: world, uvArea: Math.min(uv, 1)};
}
const TEXEL_TARGETS = [256, 512, 1024, 2048];
let texelTarget = +(localStorage.getItem('mp.texel') || 512); if (!TEXEL_TARGETS.includes(texelTarget)) texelTarget = 512;
function texelBudget() {
  if (!STATS || !STATS.px || !(STATS.surface > 0) || !(STATS.uvArea > 0)) return '';
  const k = Math.sqrt(STATS.uvArea / STATS.surface), now = Math.round(STATS.px * k);         // px per metre
  const need = texelTarget / k, fit = [1024, 2048, 4096].find(x => x >= need * 0.9) || 4096;  // 10% slack
  const cur = STATS.px, label = x => x / 1024 + 'K', log2 = Math.round(Math.log2(fit));
  let verdict, cls = 'ok';
  if (fit < cur) { verdict = `${label(fit)} is enough for ${texelTarget} px/m: ${(cur / fit) ** 2}× less texture memory.`; cls = 'warn'; }
  else if (need > cur * 1.1) { verdict = need > 4096 ? `Even 4K gives only ${Math.round(4096 * k)} px/m here: the object is large for one texture set.` : `${label(fit)} would reach ${texelTarget} px/m.`; cls = 'warn'; }
  else verdict = `${label(cur)} fits ${texelTarget} px/m.`;
  const act = fit !== cur && fit <= 4096 && info && !info.busy ? `<button class="fvbtn" data-texsize="${log2}">Make it ${label(fit)}</button>` : '';
  return `<div class="fvlbl">TEXTURE BUDGET</div><div class="fvkv"><span>Texel density</span><b>${now.toLocaleString('en-US')} px/m</b>
    <span>Target</span><b><select id="fvTexel">${TEXEL_TARGETS.map(x => `<option value="${x}"${x === texelTarget ? ' selected' : ''}>${x} px/m</option>`).join('')}</select></b>
    <span>UV space used</span><b>${Math.round(STATS.uvArea * 100)}%</b></div><div class="fvbudget ${cls}">${esc(verdict)} ${act}</div>`;
}
function helpers() {
  const c = box.getCenter(new THREE.Vector3()), s = box.getSize(new THREE.Vector3()), big = Math.max(s.x, s.y, s.z);
  grid.scale.setScalar(Math.max(s.x, s.z) * 3); grid.position.set(c.x, box.min.y, c.z);
  floor.scale.setScalar(big * 6); floor.position.set(c.x, box.min.y - big * 0.001, c.z);
  axes.scale.setScalar(big * 0.7);
  sizeBox.box.copy(box);
}

// ---------------------------------------------------------------- full viewer: state
const TOG = Object.assign({ruler: false, grid: true, axes: false, shadow: true},JSON.parse(localStorage.getItem('mp.fvtog') || '{}'));
let tool = 'orbit', pane = localStorage.getItem('mp.fvpane') || 'mat', selMat = 0, desDraft = {}, pin = null, anim = null;
let bgMode = localStorage.getItem('mp.fvbg') || 'blur';
const SPEEDS = [0.25, 0.5, 1, 2];
let speed = +(localStorage.getItem('mp.fvspeed') || 1); if (!SPEEDS.includes(speed)) speed = 1;
const CAMS = {front: [0, Math.PI / 2], side: [Math.PI / 2, Math.PI / 2], back: [Math.PI, Math.PI / 2], q: [0.337, 1.341], top: [0, 0.0001]};
const fmtLen = v => v < 1 ? (v * 100).toFixed(1) + ' cm' : v.toFixed(2) + ' m';
const kpx = px => !px ? '' : px >= 1024 ? Math.round(px / 1024) + 'K' : px + ' px';

function paintBg() {
  if (full) { scene.background = null; renderer.setClearColor(0x000000, 0); }
  else { const col = stage.classList.contains('light') ? 0xeeedeb : 0x1a1a1a; scene.background = new THREE.Color(col); renderer.setClearColor(col, 1); }
  fv.dataset.look = bgMode;            // not data-bg: that is the attribute of the background buttons
  grid.material.opacity = bgMode === 'dark' ? 0.16 : 0.55;
}
function visuals() {
  floor.visible = key.castShadow = !!model && (!full || TOG.shadow);       // the small view always has it
  grid.visible = full && TOG.grid && !!model; axes.visible = full && TOG.axes && !!model; sizeBox.visible = full && TOG.ruler && !!model;
  $('fvLabels').querySelectorAll('.fvdim').forEach(d => d.hidden = !sizeBox.visible);
}
function toolDraw() {
  document.querySelectorAll('#fvRail [data-t]').forEach(b => b.classList.toggle('on', b.dataset.t in TOG ? TOG[b.dataset.t] : b.dataset.t === tool));
}
function setTool(t) {
  if (t in TOG) { TOG[t] = !TOG[t]; localStorage.setItem('mp.fvtog', JSON.stringify(TOG)); visuals(); }
  else {
    tool = t;
    controls.mouseButtons.LEFT = t === 'pan' ? THREE.MOUSE.PAN : t === 'zoom' ? THREE.MOUSE.DOLLY : THREE.MOUSE.ROTATE;
    fvStage.dataset.tool = t;
    if (t === 'light') showPane('light');
  }
  toolDraw();
}
function shadeDraw() { document.querySelectorAll('#fvShade [data-s]').forEach(b => b.classList.toggle('on', !mapView && b.dataset.s === shade)); }

// camera: presets and the turntable
function camTo(az, polar) {
  const s = new THREE.Spherical().setFromVector3(camera.position.clone().sub(controls.target));
  let da = az - s.theta; da = Math.atan2(Math.sin(da), Math.cos(da));
  anim = {t0: performance.now(), th: s.theta, ph: s.phi, da, dp: polar - s.phi, r: s.radius};
}
function stepAnim(now) {
  if (!anim) return;
  const k = Math.min(1, (now - anim.t0) / 450), e = k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
  const sp = new THREE.Spherical(anim.r, anim.ph + anim.dp * e, anim.th + anim.da * e);
  camera.position.setFromSpherical(sp).add(controls.target); camera.lookAt(controls.target);
  if (k >= 1) anim = null;
}
function setAz(a) {
  const s = new THREE.Spherical().setFromVector3(camera.position.clone().sub(controls.target));
  s.theta = a; camera.position.setFromSpherical(s).add(controls.target); camera.lookAt(controls.target);
}
const ICON_PLAY = '<path d="M6 3l14 9-14 9z"/>', ICON_PAUSE = '<rect x="14" y="4" width="4" height="16" rx="1"/><rect x="6" y="4" width="4" height="16" rx="1"/>';
function playDraw() { $('fvPlay').firstElementChild.innerHTML = controls.autoRotate ? ICON_PAUSE : ICON_PLAY; $('fvPlay').classList.toggle('on', controls.autoRotate); }
function camsDraw(c) { document.querySelectorAll('#fvCams [data-c]').forEach(b => b.classList.toggle('on', b.dataset.c === c)); }
let lastFrame = -1;
function scrubTick() {
  let a = controls.getAzimuthalAngle() / (2 * Math.PI); a = ((a % 1) + 1) % 1;
  const f = Math.round(a * 120) % 120;
  if (f === lastFrame) return;
  lastFrame = f;
  const sc = $('fvScrub'); sc.value = f; sc.style.setProperty('--p', (f / 119 * 100) + '%');
  $('fvFrame').textContent = String(f).padStart(3, '0') + ' / 120';
}

// ---------------------------------------------------------------- full viewer: overlays (stats, size labels, pin, gizmo)
let fpsN = 0, fpsT = 0, fps = 0;
function statsDraw() {
  const el = $('fvStats');
  if (!STATS) { el.innerHTML = ''; return; }
  el.innerHTML = [`${STATS.tris.toLocaleString('en-US')} tris`, `${STATS.verts.toLocaleString('en-US')} verts`,
    `${STATS.mats} material${STATS.mats === 1 ? '' : 's'}`, STATS.maps ? `${kpx(STATS.px)} · ${STATS.maps} map${STATS.maps === 1 ? '' : 's'}` : 'no maps',
    `${fps} fps`].map(t => `<span>${t}</span>`).join('');
}
function project(p) {
  const v = p.clone().project(camera);
  return [(v.x + 1) / 2 * fvStage.clientWidth, (1 - v.y) / 2 * fvStage.clientHeight, v.z < 1];
}
function place(el, p) { const [x, y, ok] = project(p); el.style.transform = `translate(${x}px,${y}px)`; el.style.visibility = ok ? '' : 'hidden'; }
function labelsTick() {
  const L = $('fvLabels');
  if (sizeBox.visible && box) {
    const b = box, c = b.getCenter(new THREE.Vector3()), s = b.getSize(new THREE.Vector3()), d = L.querySelectorAll('.fvdim');
    place(d[0], new THREE.Vector3(c.x, b.min.y, b.max.z)); d[0].textContent = 'W ' + fmtLen(s.x);
    place(d[1], new THREE.Vector3(b.max.x, c.y, b.max.z)); d[1].textContent = 'H ' + fmtLen(s.y);
    place(d[2], new THREE.Vector3(b.max.x, b.min.y, c.z)); d[2].textContent = 'D ' + fmtLen(s.z);
  }
  const pe = L.querySelector('.fvpin');
  pe.hidden = !pin; if (pin) place(pe, pin.p);
}
const GZ = [['x', '#B85C4A', new THREE.Vector3(1, 0, 0)], ['y', '#5F8A63', new THREE.Vector3(0, 1, 0)], ['z', '#4F6F95', new THREE.Vector3(0, 0, 1)]];
const gsvg = $('fvGizmoSvg');
gsvg.innerHTML = GZ.map(([n, c]) => `<g data-ax="${n}"><line x1="32" y1="32" stroke="${c}" stroke-width="2" stroke-linecap="round"/><circle r="6" fill="${c}"/><text fill="#fff" font-size="7.5" font-weight="700" text-anchor="middle" dominant-baseline="central">${n.toUpperCase()}</text></g>`).join('');
let gq = '';
function gizmoTick() {
  const q = camera.quaternion, k = [q.x, q.y, q.z, q.w].map(v => v.toFixed(3)).join();
  if (k === gq) return;
  gq = k;
  const inv = q.clone().invert();
  GZ.map(([n, , v]) => [n, v.clone().applyQuaternion(inv)]).sort((a, b) => a[1].z - b[1].z).forEach(([n, v]) => {
    const g = gsvg.querySelector(`[data-ax="${n}"]`), x = 32 + v.x * 20, y = 32 - v.y * 20;
    const l = g.firstChild; l.setAttribute('x2', x); l.setAttribute('y2', y);
    g.children[1].setAttribute('cx', x); g.children[1].setAttribute('cy', y);
    g.children[2].setAttribute('x', x); g.children[2].setAttribute('y', y + 0.5);
    g.style.opacity = v.z < -0.2 ? 0.55 : 1;
    gsvg.appendChild(g);                                  // the nearest axis drawn last
  });
}

// ---------------------------------------------------------------- full viewer: inspector
// try-outs in this view only (they scale the maps' values; nothing is written until "Ask for this look")
const PREV = [['roughness', 'Roughness', 0, 1, 0.01, 'Higher = more matte, lower = glossier. Scales the roughness map, in this view only.'],
              ['metalness', 'Metallic', 0, 1, 0.01, 'How metal the surface reads. Scales the metallic map, in this view only.'],
              ['normal', 'Normal strength', 0, 2, 0.01, 'How deep the engraving and small details look. Scales the normal map, in this view only.'],
              ['env', 'Studio reflection', 0, 2, 0.01, "How strongly the studio around the object shows in the surface (the shine you see on metal). Only this viewer's lighting: it is not in the maps and does not reach Unity."]];
const DES = [['polish_amount', 'Wear (polished edges)'], ['oxide_amount', 'Patina (oxide)']];
const LROWS = [['exposure', 'Exposure', 0.2, 2, 0.01], ['env', 'Studio light', 0, 2, 0.01], ['key', 'Key light', 0, 4, 0.01],
               ['az', 'Light angle', -Math.PI, Math.PI, 0.01], ['el', 'Light height', 0.05, 1.5, 0.01]];
function matVal(m, k) { return k === 'normal' ? (m.normalScale ? Math.abs(m.normalScale.x) : 1) : k === 'env' ? (m.envMapIntensity ?? 1) : m[k]; }
function matBase(m, k) { const b = BASE.get(m); return k === 'normal' ? (b.ns ? Math.abs(b.ns.x) : 1) : b[k]; }
function setMatVal(m, k, v) {
  if (k === 'normal') { const b = BASE.get(m).ns; if (m.normalScale && b) m.normalScale.set(Math.sign(b.x || 1) * v, Math.sign(b.y || 1) * v); }
  else if (k === 'env') m.envMapIntensity = v;
  else m[k] = v;
}
const previewChanged = () => MATS.filter(m => PREV.some(([k]) => Math.abs(matVal(m, k) - matBase(m, k)) > 0.001));
function resetPreview() { MATS.forEach(m => PREV.forEach(([k]) => setMatVal(m, k, matBase(m, k)))); }
const fmtVal = (k, v) => k === 'az' ? Math.round(THREE.MathUtils.radToDeg(v)) + '°' : k === 'el' ? Math.round(THREE.MathUtils.radToDeg(v)) + '°' : (+v).toFixed(2);
const slider = (attr, k, label, a, b, st, v, changed, tip) => `<div class="fvsl${changed ? ' changed' : ''}"${tip ? ` title="${esc(tip)}"` : ''}><div class="fvslh"><span>${esc(label)}</span><b data-o="${k}">${fmtVal(k, v)}</b></div>
  <input type="range" ${attr}="${k}" min="${a}" max="${b}" step="${st}" value="${v}" style="--p:${((v - a) / (b - a) * 100).toFixed(1)}%"></div>`;
function thumb(tex, ch) {           // a small picture of a map; for data maps only the channel that matters
  const c = document.createElement('canvas'); c.width = 128; c.height = 96;
  const g = c.getContext('2d', {willReadFrequently: true}), img = tex && tex.image;
  if (!img || !img.width) { g.fillStyle = '#e9e2de'; g.fillRect(0, 0, 128, 96); return c.toDataURL(); }
  g.drawImage(img, 0, (img.height - img.width * 0.75) / 2, img.width, img.width * 0.75, 0, 0, 128, 96);
  if (ch >= 0 && ch <= 2) {
    const d = g.getImageData(0, 0, 128, 96), p = d.data;
    for (let i = 0; i < p.length; i += 4) { const v = p[i + ch]; p[i] = p[i + 1] = p[i + 2] = v; }
    g.putImageData(d, 0, 0);
  }
  return c.toDataURL('image/jpeg', 0.85);
}
const THUMBS = new Map();
function maps(m) {
  if (THUMBS.has(m)) return THUMBS.get(m);
  const list = [['base', 'Base', m.map, -1], ['rough', 'Rough', m.roughnessMap, 1], ['metal', 'Metal', m.metalnessMap, 2],
                ['normal', 'Normal', m.normalMap, -1], ['ao', 'AO', m.aoMap, 0]].filter(x => x[2]).map(([k, l, t, ch]) => ({k, l, src: thumb(t, ch)}));
  THUMBS.set(m, list);
  return list;
}
function swatch(m) {
  if (m.map && m.map.image && m.map.image.width) {
    const c = document.createElement('canvas'); c.width = c.height = 1;
    const g = c.getContext('2d'); g.drawImage(m.map.image, 0, 0, 1, 1);
    const d = g.getImageData(0, 0, 1, 1).data;
    return `rgb(${d[0]},${d[1]},${d[2]})`;
  }
  return '#' + m.color.getHexString(THREE.SRGBColorSpace);
}
function showPane(p) {
  pane = p; localStorage.setItem('mp.fvpane', p);
  document.querySelectorAll('#fvTabs [data-p]').forEach(b => b.classList.toggle('on', b.dataset.p === p));
  document.querySelectorAll('#fvInsp .fvpane').forEach(el => el.hidden = el.dataset.p !== p);
  renderPane();
}
function renderPane() {
  if (!full) return;
  if (pane === 'mat') renderMat(); else if (pane === 'light') renderLight(); else renderInfo();
}
function matFoot() {
  const des = Object.keys(desDraft).length, prev = previewChanged().length, busy = info && info.busy;
  const [act, label, tip] = des ? ['save', 'Save · make the maps again', 'The Designer material with these values (free, seconds)']
    : prev ? ['ask', 'Ask for this look', "Sends these values to the object's chat: Claude changes the material to match"]
    : ['none', 'Preview only', 'Move a slider: the view changes at once'];
  return `<div class="fvfoot"><button class="fvreset" data-mact="reset"${des || prev ? '' : ' disabled'}>Reset</button><button class="fvsave" data-mact="${act}" title="${esc(tip)}"${act === 'none' || (act === 'save' && busy) ? ' disabled' : ''}>${esc(label)}</button></div>`;
}
function renderMat() {
  const el = $('fvMat');
  if (!model || !MATS.length) { el.innerHTML = `<div class="fvempty">${esc(note)}</div>`; return; }
  if (selMat >= MATS.length) selMat = 0;
  const m = MATS[selMat], how = info ? `<div class="fvhow">${esc(info.engineLabel)}${info.look ? ` · ${esc(info.look)}` : ''}</div>` : '';
  const pills = `<div class="fvmats">${MATS.map((x, i) => `<button class="fvpill${i === selMat ? ' on' : ''}" data-m="${i}"><i style="background:${swatch(x)}"></i>${esc(x.name || 'Material ' + (i + 1))}</button>`).join('')}</div>`;
  const prev = PREV.map(([k, l, a, b, st, tip]) => slider('data-pk', k, l, a, b, st, matVal(m, k), Math.abs(matVal(m, k) - matBase(m, k)) > 0.001, tip)).join('');
  const des = info && info.engine === 'designer' && info.mat
    ? `<div class="fvlbl">DESIGNER MATERIAL</div>` + DES.filter(([k]) => k in info.mat).map(([k, l]) => slider('data-dk', k, l, 0, 1, 0.01, k in desDraft ? desDraft[k] : info.mat[k], k in desDraft, 'Made again by Substance Designer when you save')).join('') : '';
  const tiles = maps(m);
  const mp = tiles.length ? `<div class="fvlbl">TEXTURE MAPS · ${kpx(Math.max(...[m.map, m.roughnessMap, m.normalMap].filter(Boolean).map(t => (t.image && t.image.width) || 0)))}</div>
    <div class="fvmaps">${tiles.map(t => `<button class="fvmap${mapView === t.k ? ' on' : ''}" data-map="${t.k}" title="Show the ${t.l.toLowerCase()} map on the model (click again for the full material)"><img src="${t.src}" alt=""><span>${t.l}</span></button>`).join('')}</div>` : '';
  el.innerHTML = how + pills + `<div class="fvlbl" title="Try a look here; to make it real, press &quot;Ask for this look&quot;">TRY IN THIS VIEW · NOT SAVED</div>` + prev + des + mp + matFoot();
}
function renderLight() {
  $('fvLight').innerHTML = `<div class="fvlbl">BACKGROUND</div><div class="fvseg">${[['blur', 'Blurred'], ['light', 'Light'], ['dark', 'Dark']].map(([k, l]) => `<button data-bg="${k}" class="${bgMode === k ? 'on' : ''}">${l}</button>`).join('')}</div>
    <div class="fvlbl">LIGHT</div>${LROWS.map(([k, l, a, b, st]) => slider('data-lk', k, l, a, b, st, LIGHT[k], Math.abs(LIGHT[k] - LIGHT0[k]) > 0.001)).join('')}
    <p class="fvhint">Or pick the sun on the left and drag on the view to move the light. The view only: nothing in the files changes.</p>
    <div class="fvfoot"><button class="fvreset" data-lact="reset">Reset light</button></div>`;
}
function renderInfo() {
  const rows = STATS ? [['Triangles', STATS.tris.toLocaleString('en-US')], ['Vertices', STATS.verts.toLocaleString('en-US')], ['Meshes', STATS.meshes],
    ['Materials', STATS.mats], ['Maps', STATS.maps ? `${STATS.maps} · ${kpx(STATS.px)}` : 'none'],
    ['Size', `${fmtLen(STATS.size.x)} × ${fmtLen(STATS.size.y)} × ${fmtLen(STATS.size.z)}`]] : [];
  const kv = rows.length ? `<div class="fvkv">${rows.map(([a, b]) => `<span>${a}</span><b>${esc(b)}</b>`).join('')}</div>` : `<div class="fvempty">${esc(note)}</div>`;
  const pipe = info && info.stats && info.stats.length ? `<div class="fvlbl">PIPELINE</div><div class="fvpipe">${info.stats.map(s => `<span>${s}</span>`).join('')}</div>` : '';
  $('fvInfo').innerHTML = `<div class="fvlbl">THIS MODEL</div>` + kv + texelBudget() + pipe;
}
$('fvInfo').addEventListener('change', e => {
  if (e.target.id !== 'fvTexel') return;
  texelTarget = +e.target.value; localStorage.setItem('mp.texel', texelTarget); renderInfo();
});
$('fvInfo').addEventListener('click', async e => {
  const b = e.target.closest('[data-texsize]'); if (!b || !info) return;
  b.disabled = true;
  try { if (!await window.mpView.texsize(info.id, +b.dataset.texsize)) b.disabled = false; } catch (err) { alert(err.message); b.disabled = false; }
});
function sliderOut(input) {
  const o = input.closest('.fvsl').querySelector('[data-o]'), k = o.dataset.o;
  o.textContent = fmtVal(k, +input.value);
}
$('fvInsp').addEventListener('input', e => {
  const t = e.target, m = MATS[selMat];
  if (t.dataset.pk && m) { setMatVal(m, t.dataset.pk, +t.value); sliderOut(t); t.closest('.fvsl').classList.toggle('changed', Math.abs(+t.value - matBase(m, t.dataset.pk)) > 0.001); footSync(); }
  else if (t.dataset.dk && info) {
    const k = t.dataset.dk; if (Math.abs(+t.value - info.mat[k]) > 0.001) desDraft[k] = +t.value; else delete desDraft[k];
    sliderOut(t); t.closest('.fvsl').classList.toggle('changed', k in desDraft); footSync();
    window.mpView.preview(info.id, Object.assign({}, desDraft));      // the real Designer, small: the model follows
  }
  else if (t.dataset.lk) { LIGHT[t.dataset.lk] = +t.value; placeLight(); sliderOut(t); }
});
function footSync() { const f = $('fvMat').querySelector('.fvfoot'); if (f) f.outerHTML = matFoot(); }
$('fvInsp').addEventListener('click', async e => {
  const tb = e.target.closest('#fvTabs [data-p]'); if (tb) { showPane(tb.dataset.p); return; }
  const pl = e.target.closest('[data-m]'); if (pl) { selMat = +pl.dataset.m; mapView = null; applyMode(); shadeDraw(); renderMat(); return; }
  const mp = e.target.closest('[data-map]'); if (mp) { mapView = mapView === mp.dataset.map ? null : mp.dataset.map; applyMode(); shadeDraw(); renderMat(); return; }
  const bg = e.target.closest('#fvLight [data-bg]'); if (bg) { bgMode = bg.dataset.bg; localStorage.setItem('mp.fvbg', bgMode); paintBg(); renderLight(); return; }
  if (e.target.closest('[data-lact="reset"]')) { Object.assign(LIGHT, LIGHT0); placeLight(); renderLight(); return; }
  const ma = e.target.closest('[data-mact]'); if (!ma || ma.disabled) return;
  if (ma.dataset.mact === 'reset') { if (Object.keys(desDraft).length) window.mpView.previewStop(); resetPreview(); desDraft = {}; renderMat(); return; }
  if (ma.dataset.mact === 'save' && info) {
    ma.disabled = true;
    try { await window.mpView.material(info.id, desDraft); desDraft = {}; toast('Saved. The maps are made again: the model reloads when they are ready.'); }
    catch (err) { toast(err.message); }
    renderMat(); return;
  }
  if (ma.dataset.mact === 'ask' && info) {
    const lines = previewChanged().map(m => `"${m.name || 'material'}": ` + PREV.filter(([k]) => Math.abs(matVal(m, k) - matBase(m, k)) > 0.001)
      .map(([k, l]) => `${l.toLowerCase()} ${matVal(m, k).toFixed(2)} (now ${matBase(m, k).toFixed(2)})`).join(', '));
    const text = `In the 3D viewer it looked better with these material values: ${lines.join('; ')}. Change the material so it looks like that.`;
    ma.disabled = true;
    try { await window.mpView.ask(text); toast("Sent to the object's chat: Claude answers there."); } catch (err) { toast(err.message); ma.disabled = false; }
  }
});

// ---------------------------------------------------------------- full viewer: top bar, rail, turntable, ask
let toastH = 0;
function toast(text, folder) {
  const t = $('fvToast');
  t.innerHTML = esc(text) + (folder ? ' <button data-folder>Open folder</button>' : ''); t.hidden = false;
  clearTimeout(toastH); toastH = setTimeout(() => { t.hidden = true; }, 6000);
}
$('fvToast').addEventListener('click', async e => { if (e.target.closest('[data-folder]') && info) { try { await window.mpView.folder(info.id); } catch (err) { toast(err.message); } } });
function infoSync() {
  const i = window.mpViewInfo ? window.mpViewInfo() : null, k = JSON.stringify(i);
  if (k === infoKey) return;
  infoKey = k; info = i;
  if ((i && i.id) !== infoId) { infoId = i && i.id; desDraft = {}; selMat = 0; }
  $('fvName').textContent = i ? i.name : 'No object';
  $('fvPath').textContent = i ? i.path : '';
  $('fvThumb').hidden = !(i && i.thumb); if (i && i.thumb) $('fvThumb').src = i.thumb;
  $('fvVer').hidden = !(i && i.engineLabel); $('fvVerTxt').textContent = i ? i.engineLabel : '';
  $('fvBg').style.backgroundImage = i && i.backdrop ? `url("${i.backdrop}")` : 'none';
  $('fvShare').hidden = !(i && i.canPrism);
  $('fvAsk').hidden = !i;
  renderPane();
}
function menu(on) {
  const mm = $('fvMenu');
  if (!on || !info) { mm.hidden = true; return; }
  const E = [['auto', 'Claude decides', 'Claude picks the material from the look (asks you first)'], ['painter', "Naci's silver", 'His smart material in Painter'],
             ['designer', 'Designer sliders', 'Substance Designer, tuned with sliders']];
  mm.innerHTML = `<div class="fvmh">Material</div>` + E.map(([k, l, d]) => `<button data-eng="${k}"${info.engine === k ? ' class="on"' : ''}${info.busy ? ' disabled' : ''}><b>${l}</b><small>${d}</small></button>`).join('')
    + (info.busy ? '<div class="fvmh">Running: change it when the run is over</div>' : '');
  mm.hidden = false;
}
$('fvVer').onclick = e => { e.stopPropagation(); menu($('fvMenu').hidden); };
$('fvMenu').addEventListener('click', async e => {
  const b = e.target.closest('[data-eng]'); if (!b || b.disabled) return;
  menu(false);
  if (b.classList.contains('on')) return;
  try { await window.mpView.engine(b.dataset.eng); } catch (err) { toast(err.message); }
});
document.addEventListener('click', e => { if (!e.target.closest('#fvMenu,#fvVer')) menu(false); });
$('fvShade').onclick = e => { const b = e.target.closest('[data-s]'); if (!b) return; shade = b.dataset.s; mapView = null; applyMode(); shadeDraw(); if (pane === 'mat') renderMat(); };
$('fvRail').onclick = e => { const b = e.target.closest('[data-t]'); if (b) setTool(b.dataset.t); };
$('fvBack').onclick = $('fvMin').onclick = () => open(false);
$('fvShare').onclick = () => { open(false); window.mpView.prism(); };
$('fvShot').onclick = async () => {
  if (!model || !info) return;
  const keep = [grid.visible, axes.visible, sizeBox.visible];
  grid.visible = axes.visible = sizeBox.visible = false;
  renderer.render(scene, camera);
  const url = renderer.domElement.toDataURL('image/png');
  [grid.visible, axes.visible, sizeBox.visible] = keep;
  try { const r = await window.mpView.shot(info.id, url); toast('Saved: ' + r.file, true); } catch (err) { toast(err.message); }
};
// turntable: one full turn around the object, recorded on a plain background (the view's light / dark), no helpers
let recording = false;
$('fvTurn').onclick = e => { e.stopPropagation(); if (!recording) $('fvTurnMenu').hidden = !$('fvTurnMenu').hidden; };
document.addEventListener('click', e => { if (!e.target.closest('#fvTurnMenu,#fvTurn')) $('fvTurnMenu').hidden = true; });
$('fvTurnMenu').onclick = e => { const b = e.target.closest('[data-tt]'); if (b) { $('fvTurnMenu').hidden = true; turntable(b.dataset.tt); } };
async function turntable(kind) {
  if (!model || !info || recording) return;
  recording = true; $('fvTurn').classList.add('on');
  const rot = controls.autoRotate, keep = [grid.visible, axes.visible, sizeBox.visible, scene.background];
  controls.autoRotate = false; anim = null; playDraw();
  grid.visible = axes.visible = sizeBox.visible = false;
  scene.background = new THREE.Color(bgMode === 'dark' ? 0x1a1a1a : 0xeeedeb);
  const a0 = controls.getAzimuthalAngle(), id = info.id;
  try {
    let data;
    // with a clip (animation): it plays during the turn, so one recording shows the prop from every side AND moving.
    // Over the 8 s of the turn the clip runs as often as it fits whole (at least once), then holds its last frame.
    const clipLen = clips.length && action ? clips[clipIdx].duration : 0;
    const clipT = k => !clipLen ? 0 : Math.min(clipLen, (k * Math.max(1, Math.floor(8 / clipLen)) * clipLen) % (clipLen + 1e-6));
    if (kind === 'gif') {
      const N = 48, W = 480, src = renderer.domElement, cv = document.createElement('canvas');
      cv.width = W; cv.height = Math.round(W * src.height / src.width);
      const g = cv.getContext('2d');
      data = [];
      for (let i = 0; i < N; i++) {
        setAz(a0 + i / N * 2 * Math.PI); if (clipLen) animAt(clipT(i / N)); renderer.render(scene, camera);
        g.drawImage(src, 0, 0, cv.width, cv.height); data.push(cv.toDataURL('image/png'));
        if (i % 6 === 0) { toast(`Turntable: frame ${i + 1} of ${N}…`); await new Promise(r => setTimeout(r, 0)); }
      }
      toast('Making the GIF…');
    } else {
      const type = ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm'].find(t => window.MediaRecorder && MediaRecorder.isTypeSupported(t));
      if (!type) throw new Error('This window cannot record video; make a GIF instead.');
      const rec = new MediaRecorder(renderer.domElement.captureStream(30), {mimeType: type, videoBitsPerSecond: 8e6}), parts = [];
      rec.ondataavailable = ev => { if (ev.data.size) parts.push(ev.data); };
      const stopped = new Promise(r => { rec.onstop = r; });
      toast('Recording the turn (8 s)…');
      rec.start();
      await new Promise(res => {
        const t0 = performance.now();
        const step = now => { const k = Math.min(1, (now - t0) / 8000); setAz(a0 + k * 2 * Math.PI); if (clipLen) animAt(clipT(k)); if (k < 1) requestAnimationFrame(step); else res(); };
        requestAnimationFrame(step);
      });
      rec.stop(); await stopped;
      data = await new Promise((res, rej) => { const fr = new FileReader(); fr.onload = () => res(fr.result); fr.onerror = rej; fr.readAsDataURL(new Blob(parts, {type: 'video/webm'})); });
      toast('Saving the video…');
    }
    const r = await window.mpView.turntable(id, kind, data);
    toast('Saved: ' + r.file, true);
  } catch (err) { toast(err.message || String(err)); }
  [grid.visible, axes.visible, sizeBox.visible, scene.background] = keep;
  setAz(a0); controls.autoRotate = rot; playDraw();
  if (action) { action.paused = !playing; }                  // the clip goes on as it was before the recording
  recording = false; $('fvTurn').classList.remove('on');
}
$('fvPlay').onclick = () => { controls.autoRotate = !controls.autoRotate; playDraw(); };
$('fvScrub').addEventListener('input', e => { controls.autoRotate = false; anim = null; playDraw(); camsDraw(null); setAz(+e.target.value / 120 * 2 * Math.PI); });
$('fvCams').onclick = e => { const b = e.target.closest('[data-c]'); if (!b || !model) return; controls.autoRotate = false; playDraw(); camTo(...CAMS[b.dataset.c]); camsDraw(b.dataset.c); };
function speedDraw() { $('fvSpeedTxt').textContent = speed + '×'; if (full) controls.autoRotateSpeed = 1.2 * speed; }
$('fvSpeed').onclick = () => { speed = SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length]; localStorage.setItem('mp.fvspeed', speed); speedDraw(); };
gsvg.addEventListener('click', e => {
  const g = e.target.closest('[data-ax]'); if (!g || !model) return;
  controls.autoRotate = false; playDraw();
  camTo(...{x: CAMS.side, y: CAMS.top, z: CAMS.front}[g.dataset.ax]); camsDraw({x: 'side', y: 'top', z: 'front'}[g.dataset.ax]);
});
controls.addEventListener('start', () => { anim = null; camsDraw(null); });

// pointer on the view: Alt + click pins a spot; with the sun tool a drag moves the light (both before OrbitControls)
const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
let ldrag = null;
function where(p) {
  const s = box.getSize(new THREE.Vector3()), r = p.clone().sub(box.min).divide(s);
  const pick = (x, a) => x < 0.34 ? a[0] : x > 0.66 ? a[2] : a[1];
  const parts = [pick(r.y, ['bottom', 'middle', 'top']), pick(r.x, ['left', '', 'right']), pick(r.z, ['back', '', 'front'])].filter(Boolean);
  return parts.join(' ') + (parts.length === 1 && parts[0] === 'middle' ? ' (centre)' : '');
}
function pinDraw() {
  const sub = $('fvAskSub');
  sub.classList.toggle('pinned', !!pin);
  sub.textContent = pin ? `Pinned: ${pin.where}, on "${pin.mat}" ×` : 'Alt + click to pin a spot';
  sub.title = pin ? 'Remove the pin' : '';
}
$('fvAskSub').onclick = () => { if (pin) { pin = null; pinDraw(); } };
fvStage.addEventListener('pointerdown', e => {
  if (e.button !== 0 || !model) return;
  if (e.altKey) {
    e.stopPropagation(); e.preventDefault();
    const r = renderer.domElement.getBoundingClientRect();
    ndc.set((e.clientX - r.left) / r.width * 2 - 1, -(e.clientY - r.top) / r.height * 2 + 1);
    ray.setFromCamera(ndc, camera);
    const hit = ray.intersectObject(model, true).find(h => h.object.isMesh && !h.object.userData.overlay);
    if (hit) { const m = original.get(hit.object) || hit.object.material; pin = {p: hit.point.clone(), mat: m.name || 'material', where: where(hit.point)}; $('fvAskIn').focus(); }
    else pin = null;
    pinDraw(); return;
  }
  if (tool === 'light') { e.stopPropagation(); ldrag = {x: e.clientX, y: e.clientY, az: LIGHT.az, el: LIGHT.el}; fvStage.setPointerCapture(e.pointerId); }
}, true);
fvStage.addEventListener('pointermove', e => {
  if (!ldrag) return;
  LIGHT.az = ldrag.az - (e.clientX - ldrag.x) * 0.01; LIGHT.az = Math.atan2(Math.sin(LIGHT.az), Math.cos(LIGHT.az));
  LIGHT.el = clamp(ldrag.el - (e.clientY - ldrag.y) * 0.01, 0.05, 1.5);       // drag up: the light goes up
  placeLight(); if (pane === 'light') renderLight();
});
fvStage.addEventListener('pointerup', () => { ldrag = null; });
$('fvAsk').addEventListener('submit', async e => {
  e.preventDefault();
  const inp = $('fvAskIn'), t = inp.value.trim(); if (!t || !info) return;
  let text = t;
  if (pin) text += `\n\n(The spot I pinned in the 3D viewer: the ${pin.where} of the object, on the "${pin.mat}" material, at x ${pin.p.x.toFixed(3)}, y ${pin.p.y.toFixed(3)}, z ${pin.p.z.toFixed(3)} m. Left and right as seen from the front.)`;
  inp.disabled = true;
  try { await window.mpView.ask(text); inp.value = ''; pin = null; pinDraw(); toast("Sent to the object's chat: Claude answers there."); }
  catch (err) { toast(err.message); }
  inp.disabled = false; inp.focus();
});
document.addEventListener('keydown', e => {
  if (!full || e.key !== 'Escape' || document.querySelector('.dlg')) return;
  if (!$('fvMenu').hidden) { menu(false); return; }
  open(false);
});

function open(on) {
  if (on === full) return;
  full = on; fv.hidden = !on;
  (on ? fvStage : stage).prepend(renderer.domElement);
  animDraw();                                              // the clip bar follows the view
  if (on) { infoKey = ''; infoSync(); speedDraw(); }
  else {
    if (Object.keys(desDraft).length) window.mpView.previewStop();       // unsaved Designer values: the model goes back
    resetPreview(); Object.assign(LIGHT, LIGHT0); desDraft = {}; mapView = null; pin = null; menu(false);
    controls.autoRotateSpeed = 1.2; controls.mouseButtons.LEFT = THREE.MOUSE.ROTATE; tool = 'orbit';
    $('vSpin').classList.toggle('on', controls.autoRotate);
  }
  paintBg(); visuals(); resize();
  if (model) frameAll();
  applyMode(); shadeDraw(); toolDraw(); playDraw(); camsDraw(on ? 'q' : null); pinDraw(); showPane(pane);
  $('fvMsg').hidden = !!model; $('fvMsg').textContent = note;
  window.dispatchEvent(new Event('resize'));
}

renderer.setAnimationLoop(now => {
  if (!model || !host().clientWidth) return;
  controls.update(); stepAnim(now); if (!recording) animStep(now);
  renderer.render(scene, camera);
  if (!full) return;
  fpsN++;
  if (now - fpsT > 500) { fps = Math.round(fpsN * 1000 / (now - fpsT)); fpsN = 0; fpsT = now; statsDraw(); }
  scrubTick(); labelsTick(); gizmoTick();                 // each returns early when nothing moved
});

// a character's fur cards (Fur_LOD0, ...): shown or hidden, the same for every model this page loads (2026-12-09)
let furShown = localStorage.getItem('mp.fur') !== '0';
function furApply() { if (model) model.traverse(o => { if (o.isMesh && /^Fur/.test(o.name)) o.visible = furShown; }); }
function furCount() { let n = 0; if (model) model.traverse(o => { if (o.isMesh && /^Fur/.test(o.name)) n++; }); return n; }
window.viewer = {
  // url: the object's preview GLB; partUrls: its separate parts (glass, ...; app/parts.py), each a GLB with its own
  // material, placed in the same space as the low. A part that fails to load is left out, the object still shows.
  show(url, partUrls = []) {
    const id = ++loadId;
    msg.textContent = 'Loading…'; msg.style.display = 'flex';
    note = 'Loading…'; $('fvMsg').textContent = note; $('fvMsg').hidden = false;
    const load = u => new Promise((res, rej) => new GLTFLoader().load(u, res, undefined, rej));
    shown = Promise.all([load(url)].concat(partUrls.map(u => load(u).catch(() => null)))).then(([gltf, ...extra]) => {
      if (id !== loadId) return;
      drop(); THUMBS.clear();
      model = gltf.scene;
      extra.filter(Boolean).forEach(p => { p.scene.traverse(o => { o.userData.part = true; }); model.add(p.scene); });
      scene.add(model);
      box = new THREE.Box3().setFromObject(model);
      model.traverse(o => {
        if (!o.isMesh) return;
        furFix(o);
        original.set(o, o.material);
        const m = o.material;                // see-through parts (glass) cast no shadow
        o.castShadow = !(m.transmission > 0 || (m.transparent && m.opacity < 0.6));
      });
      collect(); helpers(); resize(); frame(model); applyMode(); visuals(); animSetup(gltf); furApply();
      window.dispatchEvent(new CustomEvent('viewer-loaded', {detail: {fur: furCount()}}));
      msg.style.display = 'none'; $('fvMsg').hidden = true; lastFrame = -1;
      statsDraw(); renderPane();
    }).catch(err => {
      if (id !== loadId) return;
      msg.textContent = note = 'Could not load the model: ' + (err && err.message || err);
      $('fvMsg').textContent = note;
    });
  },
  // another version beside the object (History: Compare); null takes it away. Resolves false when it was superseded.
  async compare(url, partUrls = []) {
    if (!url) { cmpDrop(); if (model) frameAll(); return true; }
    const id = ++cmpId;
    await shown.catch(() => null);
    const load = u => new Promise((res, rej) => new GLTFLoader().load(u, res, undefined, rej));
    const [gltf, ...extra] = await Promise.all([load(url)].concat(partUrls.map(u => load(u).catch(() => null))));
    if (id !== cmpId || !model) return false;
    const keep = cmpId; cmpDrop(); cmpId = keep;
    cmp = gltf.scene;
    extra.filter(Boolean).forEach(p => cmp.add(p.scene));
    cmp.traverse(o => { if (o.isMesh) { const m = o.material; o.castShadow = !(m.transmission > 0 || (m.transparent && m.opacity < 0.6)); } });
    const s = box.getSize(new THREE.Vector3());
    cmp.position.x = Math.max(s.x, s.z) * 1.35;                // to the right of the object, on the same floor
    scene.add(cmp);
    frameAll();
    return true;
  },
  clear(text) {
    loadId++; drop(); renderer.clear(); visuals();
    msg.textContent = note = text; msg.style.display = 'flex';
    $('fvMsg').textContent = text; $('fvMsg').hidden = false; statsDraw(); renderPane();
    window.dispatchEvent(new CustomEvent('viewer-loaded', {detail: {fur: 0}}));
  },
  full: open,
  isFull: () => full,
  previewMaps,
  previewClear,
  info() { if (full) infoSync(); },
  fur(on) { if (on !== undefined) { furShown = !!on; localStorage.setItem('mp.fur', furShown ? '1' : '0'); furApply(); } return furShown; },
  hasFur: () => furCount() > 0,
};

// ---------------------------------------------------------------- small viewer controls (right panel)
document.getElementById('vSpin').onclick = e => { controls.autoRotate = !controls.autoRotate; e.target.classList.toggle('on', controls.autoRotate); };
document.getElementById('vWire').onclick = e => { e.target.classList.toggle('on'); applyMode(); };
const modeSel = document.getElementById('vMode');
modeSel.onchange = () => { modeSel.dataset.mode = modeSel.value; applyMode(); };
const bgBtn = document.getElementById('vBg');
function setBg(light) {
  stage.classList.toggle('light', light);
  paintBg();
  bgBtn.textContent = light ? 'Dark' : 'Light';
  localStorage.setItem('mp.bg2', light ? 'light' : 'dark');
}
bgBtn.onclick = () => setBg(!stage.classList.contains('light'));
setBg(localStorage.getItem('mp.bg2') !== 'dark');          // light unless the user chose dark
document.getElementById('vReset').onclick = () => { if (model) { resize(); frameAll(); } };
$('fvLabels').innerHTML = '<span class="fvdim" hidden></span><span class="fvdim" hidden></span><span class="fvdim" hidden></span><span class="fvpin" hidden></span>';
setTool('orbit'); speedDraw(); shadeDraw(); showPane(pane);
window.dispatchEvent(new Event('viewer-ready'));
