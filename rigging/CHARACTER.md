# Rigging a MenaProp character (four-legged animal or creature)

The app sent you here from the rig step of a character object. The message gave you the exact paths: the skill
folder, Blender, the checked mesh (`mesh.blend`), its CHECK / PROF lines (`inspect.txt`), its pictures, and the four
files to write. Nothing here spends credits. Work only in the object's `char/rig` folder; do not change the checked
mesh or anything else.

The quadruped-walk skill does the work. Its `SKILL.md` and `references/workflow.md` ("Joints" and the rig sections)
say how each joint is placed; read the parts you need, not the whole file. The mesh is already normalised by
`inspect_mesh.py`: Z up, facing +X, nose at x = +1, tail tip at x = -1, feet on z = 0, left side = +Y.

## Steps

1. **Read** `inspect.txt` (PROF F = front leg, PROF H = hind leg, PROF M = midline outlines) and LOOK at the side,
   three-quarter, front and top pictures.
2. **Write the joints JSON** to the joints path. The format is at the top of `scripts/build_rig.py`; the fox's
   `assets/joints_fox_example.json` is a finished example for a similar build. Start from it and move every point to
   this animal: a different animal has a different elbow, hock, neck and tail. Give `neck_base` and a neck of three
   pieces (two mid-neck points) and `"tail_helpers": 2`, like the fox: the clips need them (sit, lie, sniffing).
3. **Build**: `"<blender>" --background --factory-startup --python <skill>/scripts/build_rig.py -- <mesh.blend> <joints.json> <char/rig folder> <name>_body`
   (the last argument is the file name of the rig without ears, without `.blend`). It writes
   `<name>_body.blend` and four check pictures (`<name>_body_bones_side/top.jpg`, `<name>_body_pose_side/top.jpg`).
4. **Look at the four pictures.** Every joint inside the limb at the place the limb bends; the test pose bends the
   legs, neck and tail without tearing or stretching the skin. Fix the JSON and build again until it holds (a build
   takes about half a minute).
5. **Ears.** If the animal has ears that stand up, write the ears JSON (`{"base": [x,y,z], "mid": [...], "tip": [...]}`
   of the LEFT ear, y > 0, read off the head pictures); without upright ears write `{"none": true}`. Then
   `"<blender>" --background --factory-startup --python <skill>/scripts/add_ears.py -- <name>_body.blend <name>_rig.blend <ears.json>`.
   It prints `EARS verts {...}`: each ear must have vertices.
6. **Answer** in plain words, in the user's language: where you put the joints, what you are not sure about (a guess
   about a hidden elbow, a fused tail), and that the clips come after the user's OK. Do not claim anything you did not
   see in a picture.

## Rules

- Bone and object names come from the scripts (`Lion`, `LionRig`, `hips`, `arm_left_a` ...): do not rename them; the
  clips and the Unity scripts find the bones by these names.
- If the model cannot be rigged (CHECK lines failed and the pictures show why: a walking pose, a turned head, the tail
  on a leg), say so and stop: a new model is the fix, and that is the user's paid decision.
- Never start the clips, the videos or Unity from here: the app does those after the user's OK.
