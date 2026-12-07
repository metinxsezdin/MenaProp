"""Builds the MenaProp companion APK (android/) without Gradle or Android Studio, 2026-12-07.

    python android/build_apk.py                -> dist/MenaProp-Companion.apk

Needs (under %LOCALAPPDATA%/PropPipeline/android, set up once): jdk/<jdk-17>, sdk/platforms/android-35,
sdk/build-tools/35.0.0. Steps: launcher icons from app/logos/menaprop.png (Pillow) -> aapt2 compile + link (manifest,
resources, R.java) -> javac -> d8 (dex) -> classes.dex into the APK -> zipalign -> apksigner. The signing key is made
once (keytool) in that folder with a random password next to it; it never goes into the repository. Keep the same key:
Android installs an update over the app only when it is signed with the key the app was installed with.
"""
import glob
import os
import secrets
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASE = os.path.join(os.environ['LOCALAPPDATA'], 'PropPipeline', 'android')
JDK = sorted(glob.glob(os.path.join(BASE, 'jdk', 'jdk-17*')))[-1]
SDK = os.path.join(BASE, 'sdk')
BT = os.path.join(SDK, 'build-tools', '35.0.0')
JAR = os.path.join(SDK, 'platforms', 'android-35', 'android.jar')
WORK = os.path.join(BASE, 'build')
KEY = os.path.join(BASE, 'menaprop-companion.keystore')
KEYPASS = os.path.join(BASE, 'menaprop-companion.keystore.pass')
OUT = os.path.join(ROOT, 'dist', 'MenaProp-Companion.apk')
ICONS = {'mdpi': 48, 'hdpi': 72, 'xhdpi': 96, 'xxhdpi': 144, 'xxxhdpi': 192}


def run(*cmd, **kw):
    p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)
    if p.returncode != 0:
        raise SystemExit('%s failed:\n%s' % (os.path.basename(str(cmd[0])), (p.stdout + p.stderr)[-2000:]))
    return p.stdout


def icons(res):
    from PIL import Image
    logo = Image.open(os.path.join(ROOT, 'app', 'logos', 'menaprop.png')).convert('RGBA')
    for d, n in ICONS.items():
        bg = Image.new('RGBA', (n, n), (0, 0, 0, 0))
        circle = Image.new('L', (n * 4, n * 4), 0)
        from PIL import ImageDraw
        ImageDraw.Draw(circle).ellipse((0, 0, n * 4 - 1, n * 4 - 1), fill=255)
        disc = Image.new('RGBA', (n, n), (236, 236, 236, 255))
        bg.paste(disc, (0, 0), circle.resize((n, n), Image.LANCZOS))
        k = int(n * 0.86)
        bg.alpha_composite(logo.resize((k, k), Image.LANCZOS), ((n - k) // 2, (n - k) // 2))
        os.makedirs(os.path.join(res, 'mipmap-' + d), exist_ok=True)
        bg.save(os.path.join(res, 'mipmap-' + d, 'ic_launcher.png'))


def keystore():
    if not os.path.isfile(KEY):
        pw = secrets.token_urlsafe(24)
        run(os.path.join(JDK, 'bin', 'keytool.exe'), '-genkeypair', '-keystore', KEY, '-alias', 'menaprop', '-keyalg', 'RSA',
            '-keysize', '3072', '-validity', '10000', '-storepass', pw, '-keypass', pw,
            '-dname', 'CN=MenaProp Companion, O=MenaWorks')
        with open(KEYPASS, 'w', encoding='utf-8') as f:
            f.write(pw)
    with open(KEYPASS, encoding='utf-8') as f:
        return f.read().strip()


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    res, comp, gen, cls = (os.path.join(WORK, x) for x in ('res', 'compiled', 'gen', 'classes'))
    for d in (res, comp, gen, cls):
        os.makedirs(d)
    icons(res)
    aapt2 = os.path.join(BT, 'aapt2.exe')
    run(aapt2, 'compile', '--dir', res, '-o', os.path.join(comp, 'res.zip'))
    base = os.path.join(WORK, 'base.apk')
    run(aapt2, 'link', '-I', JAR, '--manifest', os.path.join(HERE, 'AndroidManifest.xml'), '-o', base,
        '--java', gen, '--auto-add-overlay', os.path.join(comp, 'res.zip'))
    sources = glob.glob(os.path.join(HERE, 'src', '**', '*.java'), recursive=True) + glob.glob(os.path.join(gen, '**', '*.java'), recursive=True)
    run(os.path.join(JDK, 'bin', 'javac.exe'), '--release', '11', '-classpath', JAR, '-d', cls, '-Xlint:-options', *sources)
    classes = glob.glob(os.path.join(cls, '**', '*.class'), recursive=True)
    env = dict(os.environ, JAVA_HOME=JDK)
    run(os.path.join(BT, 'd8.bat'), '--lib', JAR, '--min-api', '30', '--output', WORK, *classes, env=env)
    with zipfile.ZipFile(base, 'a', zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(WORK, 'classes.dex'), 'classes.dex')
    aligned = os.path.join(WORK, 'aligned.apk')
    run(os.path.join(BT, 'zipalign.exe'), '-f', '-p', '4', base, aligned)
    pw = keystore()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    run(os.path.join(BT, 'apksigner.bat'), 'sign', '--ks', KEY, '--ks-key-alias', 'menaprop', '--ks-pass', 'env:MP_KS',
        '--key-pass', 'env:MP_KS', '--out', OUT, aligned, env=dict(env, MP_KS=pw))
    print(run(os.path.join(BT, 'apksigner.bat'), 'verify', '--print-certs', OUT, env=env).splitlines()[0])
    # the version file the app checks for an update (served with the APK at /MenaProp-Companion.json)
    import hashlib
    import json
    import re
    man = open(os.path.join(HERE, 'AndroidManifest.xml'), encoding='utf-8').read()
    info = {'versionCode': int(re.search(r'versionCode="(\d+)"', man).group(1)),
            'versionName': re.search(r'versionName="([^"]+)"', man).group(1),
            'sha256': hashlib.sha256(open(OUT, 'rb').read()).hexdigest(), 'size': os.path.getsize(OUT)}
    with open(OUT[:-4] + '.json', 'w', encoding='utf-8') as f:
        json.dump(info, f, indent=1)
    print('built', OUT, os.path.getsize(OUT), 'bytes, version', info['versionName'], '(%d)' % info['versionCode'])


if __name__ == '__main__':
    sys.exit(main())
