import json, re
B = chr(92)
p = 'panel/index.html'; s = open(p, encoding='utf8').read()
inst = open('setup/MenaProp-Kur.cmd', encoding='utf8').read().replace('\r\n', '\n')
inst_js = json.dumps(inst, ensure_ascii=False).replace('<', B + 'u003c')

# ---- markup: automatic installer first, manual steps folded
a = s.index('    <h2>Kurulum: ilk kez kuranlar için, adım adım</h2>'); b = s.index('  </section>', a)
s = s[:a] + '''    <h2>Kurulum: yeni bilgisayar</h2>
    <ol class="how" id="auto"></ol>
    <details style="margin-top:12px"><summary>Kurucu çalışmazsa: elle kurulum, adım adım</summary>
      <ol class="how" id="setup" style="margin-top:8px"></ol>
    </details>
''' + s[b:]

# ---- script: installer text, zip writer, download button
if 'const INSTALLER = ' in s:
    s = re.sub(r'const INSTALLER = .*;\n', lambda m: 'const INSTALLER = ' + inst_js + ';\n', s, count=1)
else:
    old = "// ---------- setup card\n"; assert old in s
    js = '''// ---------- automatic installer (built from setup/MenaProp-Kur.cmd; do not edit here)
const INSTALLER = ''' + inst_js + ''';
function crc32(u8){ let crc = ~0; for (let i = 0; i < u8.length; i++){ let c = (crc ^ u8[i]) & 0xff; for (let k = 0; k < 8; k++) c = c & 1 ? (c >>> 1) ^ 0xEDB88320 : c >>> 1; crc = (crc >>> 8) ^ c; } return (~crc) >>> 0; }
function zipOne(name, data){
  const n = new TextEncoder().encode(name), crc = crc32(data);
  const lh = new DataView(new ArrayBuffer(30)); lh.setUint32(0, 0x04034b50, true); lh.setUint16(4, 20, true); lh.setUint16(6, 0x0800, true); lh.setUint16(12, 0x21, true); lh.setUint32(14, crc, true); lh.setUint32(18, data.length, true); lh.setUint32(22, data.length, true); lh.setUint16(26, n.length, true);
  const cd = new DataView(new ArrayBuffer(46)); cd.setUint32(0, 0x02014b50, true); cd.setUint16(4, 20, true); cd.setUint16(6, 20, true); cd.setUint16(8, 0x0800, true); cd.setUint16(14, 0x21, true); cd.setUint32(16, crc, true); cd.setUint32(20, data.length, true); cd.setUint32(24, data.length, true); cd.setUint16(28, n.length, true);
  const end = new DataView(new ArrayBuffer(22)); end.setUint32(0, 0x06054b50, true); end.setUint16(8, 1, true); end.setUint16(10, 1, true); end.setUint32(12, 46 + n.length, true); end.setUint32(16, 30 + n.length + data.length, true);
  return new Blob([lh.buffer, n, data, cd.buffer, n, end.buffer]);
}
let dlCap = null;
async function saveInstaller(note){
  const blob = zipOne("MenaProp-Kur.cmd", new TextEncoder().encode(INSTALLER.replace(/''' + B + '''r?''' + B + '''n/g, "''' + B + 'r' + B + '''n")));
  try {
    if (dlCap){ await dlCap.save({filename: "MenaProp-Kur.zip", data: blob}); note.textContent = "İndirildi. İndirilenler klasörüne bak."; return; }
    if (LOCAL){ const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "MenaProp-Kur.zip"; document.body.append(a); a.click(); a.remove(); note.textContent = "İndirildi. İndirilenler klasörüne bak."; return; }
    note.textContent = "Bu görünümde indirme yapılamıyor. Aşağıdaki elle kurulumu kullan.";
  } catch (e) { note.textContent = e && e.code === "declined" ? "İndirme iptal edildi." : "İndirilemedi (" + (e && e.code ? e.code : "hata") + "). Aşağıdaki elle kurulumu kullan."; }
}
function autoCard(){
  const root = $("auto"); root.replaceChildren();
  const add = (...nodes) => { const e = el("li"); nodes.forEach(n => e.append(typeof n === "string" ? document.createTextNode(n) : n)); root.append(e); return e; };
  const b = t => el("b", "", t);
  const link = (t, u) => { const a = el("a", "", t); a.href = u; a.rel = "noopener noreferrer"; return a; };
  add(b("GitHub davetini kabul et."), " E-postana \\"invited you to collaborate\\" diye bir mesaj geldi. Aç, yeşil \\"Accept invitation\\" düğmesine bas.");
  add(b("Substance 3D Painter'ı kur."), " Bunu otomatik kuramıyoruz: ", link("Adobe'den", "https://www.adobe.com/products/substance3d/apps/painter.html"), " kendi hesabınla kur, bir kere aç ve kapat.");
  const li = add(b("Kurucuyu indir."), " ");
  const btn = el("button", "go", "Kurucuyu indir"); const note = el("span", "note", ""); const row = el("div", "row"); row.style.marginTop = "6px"; row.append(btn, note); li.append(row);
  btn.addEventListener("click", () => saveInstaller(note));
  add(b("Çalıştır."), " İnen MenaProp-Kur.zip dosyasını aç. İçindeki MenaProp-Kur dosyasını masaüstüne sürükle ve çift tıkla. Windows \\"Bu dosyayı çalıştırmak istiyor musunuz?\\" diye sorarsa \\"Çalıştır\\" de.");
  add(b("Bekle ve sorulanlara \\"Evet\\" de."), " Siyah bir pencere açılır ve gerisini kendisi yapar: eksik programları kurar, MenaProp'u indirir, Tripo'yu bağlar. Arada GitHub ve Tripo giriş pencereleri açılır; giriş yap. Yaklaşık 10 dakika sürer.",
      el("div", "kv", "Sonunda göreceğin şey: yeşil [TAMAM] satırları, sonra kendiliğinden açılan panel ve Claude penceresi, masaüstünde MenaProp kısayolu. Kırmızı [EKSIK] satırı varsa yanında ne yapacağın yazar; onu yap, dosyaya tekrar çift tıkla."));
  add(b("Kullan."), " Görseli panele sürükle, \\"Sıraya ekle\\"ye bas. Sonra Claude penceresine ", b("paneli işle"), " yaz, Enter'a bas. Sonraki günlerde sadece masaüstündeki MenaProp kısayoluna çift tıkla.");
}

'''
    s = s.replace(old, js + old, 1)
old = "  setupCard('');\n"; assert old in s
if 'autoCard();' not in s:
    s = s.replace(old, old + "  autoCard();\n  try { if (window.claude && window.claude.use) window.claude.use('downloads').then(d => { dlCap = d; }); } catch (e) {}\n", 1)
s = s.replace('<p class="note" style="margin-top:8px">Kurulum bir kere yapılır, yaklaşık 20 dakika sürer. Sonraki günlerde sadece 6, 7 ve 8. adımlar.</p>\n', '')
open(p, 'w', encoding='utf8', newline='\n').write(s)
js2 = re.search(r'<script>(.*)</script>', s, re.S).group(1); open('panel/_check.js', 'w', encoding='utf8').write(js2)
print('embedded', len(inst), 'chars')
