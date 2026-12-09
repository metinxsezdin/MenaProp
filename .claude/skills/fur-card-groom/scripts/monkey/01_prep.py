# Import the Tripo HD monkey, build a light groom body, render orthographic checks.
import bpy, sys, os, math
import numpy as np
from mathutils import Vector
from mathutils.kdtree import KDTree
src, out = sys.argv[sys.argv.index("--")+1:]
for o in list(bpy.data.objects): bpy.data.objects.remove(o, do_unlink=True)
bpy.ops.import_scene.gltf(filepath=src)
ms=[o for o in bpy.data.objects if o.type=="MESH"]
for o in ms: print("MESH",o.name,len(o.data.vertices),len(o.data.polygons),[u.name for u in o.data.uv_layers],[m.name for m in o.data.materials if m])
bpy.ops.object.select_all(action="DESELECT")
for o in ms: o.select_set(True)
bpy.context.view_layer.objects.active=ms[0]
if len(ms)>1: bpy.ops.object.join()
o=bpy.context.object
bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
bpy.ops.object.transform_apply(location=True,rotation=True,scale=True)
o.name="Monkey_HD"
bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.remove_doubles(threshold=1e-6); bpy.ops.object.mode_set(mode="OBJECT")
d=o.modifiers.new("dec","DECIMATE"); d.ratio=min(1,60000/len(o.data.polygons))
bpy.ops.object.modifier_apply(modifier="dec")
o.name="Monkey_Groom_Body"
v=np.array([x.co[:] for x in o.data.vertices]); lo,hi=v.min(0),v.max(0)
print("AFTER",len(o.data.vertices),len(o.data.polygons),"BBOX",lo,hi)
import bmesh
bm=bmesh.new(); bm.from_mesh(o.data); print("BOUNDARY",sum(e.is_boundary for e in bm.edges),"NONMANIFOLD",sum(not e.is_manifold for e in bm.edges)); 
seen=set(); isl=[]
for s in bm.verts:
    if s in seen: continue
    st=[s]; seen.add(s); n=0
    while st:
        a=st.pop(); n+=1
        for e in a.link_edges:
            b=e.other_vert(a)
            if b not in seen: seen.add(b); st.append(b)
    isl.append(n)
print("ISLANDS",sorted(isl,reverse=True)[:12]); bm.free()
kd=KDTree(len(v))
for i,c in enumerate(v): kd.insert(c,i)
kd.balance()
for ax in (0,1):
    m=(lo[ax]+hi[ax])/2; ds=[]
    for c in v[::25]:
        q=c.copy(); q[ax]=2*m-q[ax]; ds.append(kd.find(q)[2])
    print("MIRROR axis",ax,"median/95% dist over size",np.median(ds)/max(hi-lo),np.percentile(ds,95)/max(hi-lo))
bpy.ops.object.shade_smooth()
s=bpy.context.scene; s.render.engine="BLENDER_WORKBENCH"; s.display.shading.light="STUDIO"; s.display.shading.color_type="TEXTURE"
s.render.resolution_x=1200; s.render.resolution_y=900
c=bpy.data.cameras.new("c"); c.type="ORTHO"; c.ortho_scale=max(hi-lo)*1.15; c.clip_end=1000
co=bpy.data.objects.new("c",c); s.collection.objects.link(co); s.camera=co
mid=Vector((lo+hi)/2)
for n,dr in dict(xp=(1,0,0),xn=(-1,0,0),yp=(0,1,0),yn=(0,-1,0),q=(1,-1,.35),q2=(-1,-1,.35)).items():
    dv=Vector(dr).normalized(); co.location=mid+dv*max(hi-lo)*4; co.rotation_euler=dv.to_track_quat("Z","Y").to_euler()
    s.render.filepath=f"{out}/renders/prep_{n}.png"; bpy.ops.render.render(write_still=True)
bpy.data.objects.remove(co)
bpy.ops.wm.save_as_mainfile(filepath=f"{out}/monkey_body_v01.blend")
