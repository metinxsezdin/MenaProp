// MenaProp 3D viewer (served as /viewer.js, an ES module; three.js comes from /vendor through the import map).
// Embedded 3D view of the selected prop: its preview GLB (low-poly + the Unity maps) in a studio environment.
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

const stage = document.getElementById('stage'), msg = document.getElementById('vMsg');
const original = new Map();
let model = null, home = null, loadId = 0;

const renderer = new THREE.WebGLRenderer({antialias: true});
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.setClearColor(0x1a1a1a);
stage.prepend(renderer.domElement);
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x1a1a1a);
scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture;
const key = new THREE.DirectionalLight(0xffffff, 1.4); key.position.set(2, 3, 2.5); scene.add(key);
const camera = new THREE.PerspectiveCamera(35, 1, 0.001, 1000);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true; controls.autoRotate = true; controls.autoRotateSpeed = 1.2;

function resize() {
  const w = stage.clientWidth, h = stage.clientHeight;
  if (!w || !h) return;
  renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(stage);
window.addEventListener('resize', resize);
function frame(obj) {
  // Fit height into the vertical and width into the horizontal field of view (the panel is often taller than wide),
  // from the front of the box, with a margin for the 3/4 view and the toolbar.
  const b = new THREE.Box3().setFromObject(obj), c = b.getCenter(new THREE.Vector3()), s = b.getSize(new THREE.Vector3());
  const vfov = THREE.MathUtils.degToRad(camera.fov), hfov = 2 * Math.atan(Math.tan(vfov / 2) * camera.aspect);
  const wide = Math.max(s.x, s.z);
  const d = (Math.max((s.y / 2) / Math.tan(vfov / 2), (wide / 2) / Math.tan(hfov / 2)) + wide / 2) * 1.12;
  camera.near = d / 100; camera.far = d * 100; camera.updateProjectionMatrix();
  home = {pos: c.clone().add(new THREE.Vector3(0.35, 0.25, 1).normalize().multiplyScalar(d)), target: c};
  camera.position.copy(home.pos); controls.target.copy(c); controls.update();
}
function applyMode(mode) {
  if (!model) return;
  model.traverse(o => {
    if (!o.isMesh) return;
    if (!original.has(o)) original.set(o, o.material);
    const m = original.get(o);
    if (mode === 'pbr') o.material = m;
    else if (mode === 'basecolor') o.material = new THREE.MeshBasicMaterial({map: m.map});
    else if (mode === 'normal') o.material = new THREE.MeshNormalMaterial({normalMap: m.normalMap});
    else o.material = new THREE.MeshStandardMaterial({color: 0xbdbab5, roughness: 0.65, metalness: 0, normalMap: m.normalMap});
    o.material.wireframe = document.getElementById('vWire').classList.contains('on');
  });
}
function drop() { if (model) { scene.remove(model); original.clear(); model = null; } }
renderer.setAnimationLoop(() => { if (model && stage.clientWidth) { controls.update(); renderer.render(scene, camera); } });

window.viewer = {
  show(url) {
    const id = ++loadId;
    msg.textContent = 'Loading…'; msg.style.display = 'flex';
    new GLTFLoader().load(url, gltf => {
      if (id !== loadId) return;
      drop(); model = gltf.scene; scene.add(model); resize(); frame(model);
      applyMode(document.getElementById('vMode').value);
      msg.style.display = 'none';
    }, undefined, err => { if (id === loadId) msg.textContent = 'Could not load the model: ' + (err && err.message || err); });
  },
  clear(text) { loadId++; drop(); renderer.clear(); msg.textContent = text; msg.style.display = 'flex'; },
};
document.getElementById('vSpin').onclick = e => { controls.autoRotate = !controls.autoRotate; e.target.classList.toggle('on', controls.autoRotate); };
document.getElementById('vWire').onclick = e => { e.target.classList.toggle('on'); applyMode(document.getElementById('vMode').value); };
const modeSel = document.getElementById('vMode');
modeSel.onchange = () => { modeSel.dataset.mode = modeSel.value; applyMode(modeSel.value); };
const bgBtn = document.getElementById('vBg');
function setBg(light) {
  stage.classList.toggle('light', light);
  const col = light ? 0xeeedeb : 0x1a1a1a;
  scene.background = new THREE.Color(col); renderer.setClearColor(col);
  bgBtn.textContent = light ? 'Dark' : 'Light';
  localStorage.setItem('mp.bg2', light ? 'light' : 'dark');
}
bgBtn.onclick = () => setBg(!stage.classList.contains('light'));
setBg(localStorage.getItem('mp.bg2') !== 'dark');          // light unless the user chose dark
document.getElementById('vReset').onclick = () => { if (model) { resize(); frame(model); } };
window.dispatchEvent(new Event('viewer-ready'));
