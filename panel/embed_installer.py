# Re-embed setup/MenaProp-Kur.cmd into panel/index.html (the panel offers it as MenaProp-Kur.zip).
# Run from the package root after editing the installer:   python panel/embed_installer.py
# Then republish the artifact and copy the page to wherever the package is used.
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
page = os.path.join(ROOT, 'panel', 'index.html')
src = os.path.join(ROOT, 'setup', 'MenaProp-Kur.cmd')

with open(src, encoding='utf8') as f:
    installer = f.read().replace('\r\n', '\n')
with open(page, encoding='utf8') as f:
    html = f.read()

literal = json.dumps(installer, ensure_ascii=False).replace('<', '\\u003c')      # never a raw "<" inside the script tag
new, n = re.subn(r'const INSTALLER = .*;\n', lambda m: 'const INSTALLER = ' + literal + ';\n', html, count=1)
if n != 1:
    raise SystemExit('const INSTALLER line not found in panel/index.html')
with open(page, 'w', encoding='utf8', newline='\n') as f:
    f.write(new)
print('embedded %d characters of installer into %s' % (len(installer), page))
