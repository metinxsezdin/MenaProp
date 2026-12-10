#!/bin/bash
# params -> climb clip with every fix: gen_run, pose_clip (rig_p2w: wrist weights + digit joints), paws from the hand pose
# (AYARLA_climb.blend frame 1), hands turned 45 deg in, wrists straight, FBX.   bash make_climb.sh v15
set -e; V=$1; W="P:/My Drive/Nameless_Gate/03_Production/Assets/Characters/Blue_Monkey/Work"; C="$W/climb"
B="/c/Program Files/Blender Foundation/Blender 5.2/blender.exe"; S=C:/Users/Ecembik/Downloads/MenaProp/.claude/skills/quadruped-walk/scripts
python "$W/run/gen_run.py" "$C/p_climb_$V.json" "$C/clip_climb_$V.json"
"$B" --background --factory-startup --python $S/pose_clip.py -- "$W/rig/rig_p2w.blend" "$C/clips" climb_$V "$C/clip_climb_$V.json" 2>&1 | grep "POSE frames"
"$B" -b "$C/clips/climb_$V.blend" --python "$C/wrap_from_pose.py" -- "$C/clips/climb_${V}_1.blend" "$C/AYARLA_climb.blend" 1 >/dev/null 2>&1
"$B" -b "$C/clips/climb_${V}_1.blend" --python "$C/twist_hands.py" -- "$C/clips/climb_${V}_2.blend" -45 >/dev/null 2>&1
"$B" -b "$C/clips/climb_${V}_2.blend" --python "$C/straight_wrists.py" -- "$C/clips/climb_${V}_final.blend" >/dev/null 2>&1
"$B" -b "$C/clips/climb_${V}_final.blend" --python-expr "
import bpy
r=bpy.data.objects['LionRig']; bpy.ops.object.select_all(action='DESELECT'); r.select_set(True); bpy.data.objects['Lion'].select_set(True)
bpy.ops.export_scene.fbx(filepath=r'$C/clips/climb_p2.fbx', use_selection=True, add_leaf_bones=False, object_types={'ARMATURE','MESH'}, bake_anim=True, bake_anim_use_nla_strips=False, bake_anim_use_all_actions=False)" >/dev/null 2>&1
cp "$C/clips/climb_${V}_final.blend" "$C/clips/climb.blend"; cp "$C/clips/climb_p2.fbx" /d/mocapanything_test/unity/sandbox_primate/Assets/MonkeyP2/climb_p2.fbx
echo "MAKE done $V"
