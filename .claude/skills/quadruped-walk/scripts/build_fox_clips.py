"""The starter kit: build the fox's eight clips from the files that ship with this skill, and optionally set up a
Unity project with them. Plain Python, no packages; it only starts Blender.

  python build_fox_clips.py out_dir [--blender path/to/blender.exe] [--unity path/to/UnityProject] [--only walk,sit]

Reads (all inside the skill):
  assets/fox/rig.blend                              the fox: mesh + 37-bone rig (three neck bones, rigid skull, ears)
  assets/params_fox_reference_match.json            walk      -> walk.py
  assets/params_fox_trot_reference_match.json       trot      -> walk.py
  assets/clip_fox_gallop.json                       gallop, 3 cycles of 39 frames at 72 fps -> pose_clip.py
  assets/clip_fox_lope.json                         lope (between trot and gallop), 3 cycles of 45 frames at 72 fps
  assets/clip_fox_pounce_three_cameras.json         pounce from a stand      -> pose_clip.py
  assets/clip_fox_running_takeoff.json              pounce out of the trot   -> pose_clip.py
  assets/clip_fox_sit.json                          sit (played backwards = get up) -> pose_clip.py
  assets/clip_fox_lie.json                          lie down from sitting (backwards = sit up again) -> pose_clip.py
Writes out_dir/fox_walk, fox_trot, fox_lope, fox_gallop, fox_pounce_stand, fox_pounce_run, fox_sit, fox_lie as .blend and .fbx. The names matter:
the Unity scene builder finds the clips by them (*walk*, *trot*, *lope*, *gallop*, *pounce_stand*, *pounce_run*, *sit*, *lie*).

--unity: copies the eight FBX to <project>/Assets/Fox and assets/unity to <project>/Assets/Quadruped. Then, in the
editor: menu MenaProp > Quadruped > Build chase scene (or Build demo scene), and Play. The project must use the old
Input Manager (Project Settings > Player > Active Input Handling), the ball reads it.

FBX files are not kept in the repository (.gitignore has *.fbx); this script is how they are made again.
The rig itself is rebuilt with build_rig.py from assets/fox/mesh.blend and assets/joints_fox_example.json,
then add_ears.py puts the ear bones on.
The five ref_*.mp4 beside the rig are the clips these were matched against (walk, trot, pounce from the side, pounce
and gallop from four cameras in one 2x2 picture)."""
import os, sys, shutil, subprocess

a = sys.argv[1:]
def opt(n, d=None): return a[a.index(n) + 1] if n in a else d
if not a or a[0].startswith("--"): sys.exit(__doc__)
out = os.path.abspath(a[0]); os.makedirs(out, exist_ok=True)
skill = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S, A = os.path.join(skill, "scripts"), os.path.join(skill, "assets")

def find_blender():
    b = opt("--blender") or os.environ.get("BLENDER") or shutil.which("blender")
    if b: return b
    root = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Blender Foundation")
    if os.path.isdir(root):
        for d in sorted(os.listdir(root), reverse=True):                    # newest version first
            p = os.path.join(root, d, "blender.exe")
            if os.path.isfile(p): return p
    sys.exit("FOX no Blender found: give --blender path/to/blender(.exe) or set BLENDER")

CLIPS = [("walk", "fox_walk", "walk.py", "params_fox_reference_match.json"),
         ("trot", "fox_trot", "walk.py", "params_fox_trot_reference_match.json"),
         ("gallop", "fox_gallop", "pose_clip.py", "clip_fox_gallop.json"),
         ("lope", "fox_lope", "pose_clip.py", "clip_fox_lope.json"),
         ("pounce_stand", "fox_pounce_stand", "pose_clip.py", "clip_fox_pounce_three_cameras.json"),
         ("pounce_run", "fox_pounce_run", "pose_clip.py", "clip_fox_running_takeoff.json"),
         ("sit", "fox_sit", "pose_clip.py", "clip_fox_sit.json"),
         ("lie", "fox_lie", "pose_clip.py", "clip_fox_lie.json")]
only = opt("--only"); only = only.split(",") if only else None
blender = find_blender(); rig = os.path.join(A, "fox", "rig.blend"); bad = []
for key, name, script, src in CLIPS:
    if only and key not in only: continue
    r = subprocess.run([blender, "--background", "--factory-startup", "--python", os.path.join(S, script), "--",
                        rig, out, name, os.path.join(A, src)], capture_output=True, text=True, errors="replace")
    fbx = os.path.join(out, name + ".fbx"); ok = r.returncode == 0 and os.path.isfile(fbx) and "Traceback" not in r.stdout + r.stderr
    said = [l for l in r.stdout.splitlines() if l[:5] in ("WALK ", "CLIP ", "POSE ") or "miss" in l][:4]
    print("FOX %-13s %s  %s" % (key, "ok  " if ok else "FAILED", fbx if ok else ""))
    for l in said: print("FOX     " + l[:200])
    if not ok:
        bad.append(key); open(os.path.join(out, name + ".log"), "w", encoding="utf-8").write(r.stdout + "\n" + r.stderr)
        print("FOX     log: " + os.path.join(out, name + ".log"))
if bad: sys.exit("FOX failed: " + ", ".join(bad))

proj = opt("--unity")
if proj:
    assets = os.path.join(os.path.abspath(proj), "Assets")
    if not os.path.isdir(assets): sys.exit("FOX %s has no Assets folder: not a Unity project" % proj)
    fox = os.path.join(assets, "Fox"); os.makedirs(fox, exist_ok=True); n = 0
    for key, name, _, _ in CLIPS:
        f = os.path.join(out, name + ".fbx")
        if os.path.isfile(f): shutil.copy2(f, os.path.join(fox, name + ".fbx")); n += 1
    shutil.copytree(os.path.join(A, "unity"), os.path.join(assets, "Quadruped"), dirs_exist_ok=True)
    print("FOX Unity: %d FBX -> %s, scripts -> %s" % (n, fox, os.path.join(assets, "Quadruped")))
    print("FOX in the editor: MenaProp > Quadruped > Build chase scene, then Play (left mouse in the Game view moves the ball)")
print("FOX DONE")
