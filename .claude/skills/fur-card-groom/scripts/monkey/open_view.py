# Set preview sun and viewport; hide guides. Does not save.
import bpy
from mathutils import Vector
n=bpy.data.materials["Monkey_Fur_Preview"].node_tree.nodes["SUN"]
for i,x in enumerate(Vector((.45,.55,.75)).normalized()): n.inputs[i].default_value=x
bpy.context.scene.render.engine="BLENDER_EEVEE"
bpy.context.scene.view_settings.view_transform="Standard"
bpy.data.objects["Monkey_Guides"].hide_set(True)
def frame():
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type=="VIEW_3D":
                sp=a.spaces.active; sp.shading.type="MATERIAL"; sp.overlay.show_relationship_lines=False; sp.clip_start=.001
                sp.region_3d.view_rotation=Vector((1,.75,.25)).to_track_quat("Z","Y")
                r=next(r for r in a.regions if r.type=="WINDOW")
                with bpy.context.temp_override(window=w,area=a,region=r): bpy.ops.view3d.view_all()
    print("VIEW_READY",flush=True)
bpy.app.timers.register(frame,first_interval=1.5)
