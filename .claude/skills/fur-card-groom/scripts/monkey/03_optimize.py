# Fur only: score cards by how much of them can be seen, cull, rebuild survivors with fewer tris, measure against the source.
# usage: blender -b --factory-startup -P 03_optimize.py -- <groom> <src ver> <out ver> 
import bpy,sys,os,time
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
out,src,ver=sys.argv[sys.argv.index("--")+1:]
assert not os.path.exists(f"{out}/monkey_groom_{ver}.blend")
bpy.ops.wm.open_mainfile(filepath=f"{out}/monkey_groom_{src}.blend")
fo=bpy.data.objects["Monkey_Fur_Cards"]; bo=bpy.data.objects["Monkey_Body"]; go=bpy.data.objects["Monkey_Guides"]; fm=fo.data
def get(m,n,w,at="value"): a=np.empty(len(m)*w,np.float32); m.foreach_get(n,a); return a.reshape(-1,w)
V=get(fm.vertices,"co",3).astype(float); C=get(fm.color_attributes["Col"].data,"color_srgb",4); NN=get(fm.attributes["fur_n"].data,"vector",3)
K=len(V)//7; H=K//2; assert len(V)==K*7 and len(fm.polygons)==K*5
V=V.reshape(K,7,3);C=C.reshape(K,7,4);NN=NN.reshape(K,7,3)
norm=lambda a:a/np.maximum(np.linalg.norm(a,axis=-1,keepdims=True),1e-9)
T=np.array([(0,1,3),(0,3,2),(2,3,5),(2,5,4),(4,5,6)])
bv=get(bo.data.vertices,"co",3).astype(float); bo.data.calc_loop_triangles(); bf=np.empty(len(bo.data.loop_triangles)*3,np.int32); bo.data.loop_triangles.foreach_get("vertices",bf); bf=bf.reshape(-1,3)
F=(T[None]+7*np.arange(K)[:,None,None]).reshape(-1,3)
# visibility: parallel rays from many view directions, count which card each ray hits first
cache=f"{out}/vis_{src}.npy"
if os.path.exists(cache): vis=np.load(cache)
else:
    t0=time.time(); bvh=BVHTree.FromPolygons(np.r_[V.reshape(-1,3),bv].tolist(),np.r_[F,bf+K*7].tolist()); vis=np.zeros(K)
    i=np.arange(40); z=1-1.45*(i+.5)/40; ph=i*2.399963; D=np.stack([np.sqrt(1-z*z)*np.cos(ph),np.sqrt(1-z*z)*np.sin(ph),z],1); step=.0030
    for d in D:
        a=norm(np.cross(d,[0,0,1.])); b=np.cross(d,a); P=V.reshape(-1,3); u,w=P@a,P@b
        for x in np.arange(u.min(),u.max(),step):
            for y in np.arange(w.min(),w.max(),step):
                h=bvh.ray_cast(Vector(a*x+b*y+d*2),Vector(-d))[2]
                if h is not None and h<len(F): vis[h//5]+=1
    np.save(cache,vis); print("OPT rays s",round(time.time()-t0))
vs=vis[:H]+vis[H:]; 
from mathutils.kdtree import KDTree
import heapq
ctr=V[:H].mean(1); kd=KDTree(H); [kd.insert(x,i) for i,x in enumerate(ctr)]; kd.balance()
nb=[[j for _,j,_ in kd.find_n(x,60)] for x in ctr]
w=(vs+.5)/np.array([vs[b].mean()+.5 for b in nb])**.9   # compare a card with its own region, so short fur is not shaved off
alive=np.ones(H,bool); hq=[(w[i],i) for i in range(H)]; heapq.heapify(hq); order=[]
while hq:                                                 # a removed card hands its weight to its neighbours: even thinning
    a,i=heapq.heappop(hq)
    if not alive[i] or a<w[i]-1e-12: continue
    alive[i]=False; order.append(i); k=[j for j in nb[i][1:] if alive[j]][:4]
    for j in k: w[j]+=a/len(k); heapq.heappush(hq,(w[j],j))
order=np.array(order); cum=np.cumsum(vs[order])/vs.sum()
print("OPT cards",K,"never seen",int((vis==0).sum()),"| share of visible pixels lost when culling 20/30/40/50/60%:",[round(float(cum[int(H*q)]),3) for q in (.2,.3,.4,.5,.6)])
Cf=bo.data.color_attributes["Col"]
def build(name,keepq,widen,tris):
    keep=np.sort(order[int(H*keepq):]); v=V[keep]; c=C[keep]; n=NN[keep]
    if tris==5: idx=None
    L,R=[0,2,4],[1,3,5]
    mid=(v[:,L]+v[:,R])/2; hw=(v[:,R]-v[:,L])/2*widen
    if tris==3:   # root pair, one pair at 45%, tip
        f=.35; m1=mid[:,1]*(1-f)+mid[:,2]*f; h1=(hw[:,1]*(1-f)+hw[:,2]*f)*1.08; h0=hw[:,0]
        nv=np.stack([mid[:,0]-h0,mid[:,0]+h0,m1-h1,m1+h1,v[:,6]],1); cc=np.stack([c[:,0],c[:,1],c[:,2]*(1-f)+c[:,4]*f,c[:,3]*(1-f)+c[:,5]*f,c[:,6]],1)
        nn=np.stack([n[:,0],n[:,1],norm(n[:,2]+n[:,4]),norm(n[:,3]+n[:,5]),n[:,6]],1); t=[(0,1,3),(0,3,2),(2,3,4)]; us=[(0,0),(1,0),(0,.45),(1,.45),(.5,1)]
    else:         # single triangle for far LOD
        nv=np.stack([mid[:,0]-hw[:,1]*1.15,mid[:,0]+hw[:,1]*1.15,v[:,6]],1); cc=np.stack([c[:,2],c[:,3],c[:,6]],1); nn=np.stack([n[:,0],n[:,1],n[:,6]],1); t=[(0,1,2)]; us=[(0,0),(1,0),(.5,1)]
    k,s=nv.shape[:2]; m=np.array([1,-1,1]); tt=(np.array(t)[None]+s*np.arange(k)[:,None,None]).reshape(-1,3)
    P=nv.reshape(-1,3);P=np.r_[P,P*m];N=nn.reshape(-1,3);N=np.r_[N,N*m];Q=np.tile(cc.reshape(-1,4),(2,1));tt=np.r_[tt,tt[:,::-1]+k*s]
    me=bpy.data.meshes.new(name);me.from_pydata(P.tolist(),[],tt.tolist()); o=bpy.data.objects.new(name,me);bpy.context.scene.collection.objects.link(o)
    ul=me.uv_layers.new(name="UVMap");ul.data.foreach_set("uv",np.tile(np.array(us),(2*k,1))[tt.ravel()].astype(np.float32).ravel())
    a=me.color_attributes.new("Col","BYTE_COLOR","POINT");a.data.foreach_set("color_srgb",np.clip(Q,0,1).astype(np.float32).ravel());me.color_attributes.active_color=a
    a=me.attributes.new("fur_n","FLOAT_VECTOR","POINT");a.data.foreach_set("vector",N.astype(np.float32).ravel())
    me.polygons.foreach_set("use_smooth",[True]*len(tt));me.normals_split_custom_set_from_vertices(N.tolist());me.materials.append(fm.materials[0])
    print("OPT",name,"cards",2*k,"tris",len(tt),"verts",len(P)); return o
L0=build("Monkey_Fur_LOD0",.50,1.27,3); L1=build("Monkey_Fur_LOD1",.75,1.75,3); L2=build("Monkey_Fur_LOD2",.78,2.2,1)
lods=[L0,L1,L2]; s=bpy.context.scene; s.world=bpy.data.worlds.new("w"); s.world.use_nodes=True; s.world.node_tree.nodes["Background"].inputs[0].default_value=(.80,.81,.84,1)
cam=bpy.data.cameras.new("c");cam.type="ORTHO";co=bpy.data.objects.new("c",cam);s.collection.objects.link(co);s.camera=co;go.hide_render=True
sun=fm.materials[0].node_tree.nodes["SUN"]; sets=[("src",fo)]+[(f"lod{i}",o) for i,o in enumerate(lods)]
views=dict(q=((1,.75,.25),1.2,(0,0,0),(.45,.55,.75)),side=((0,1,0),1.12,(0,0,0),(.45,.55,.75)),back=((-1,.3,.3),1.2,(0,0,0),(-.5,.5,.75)),head=((1,.7,.15),.5,(.33,0,.2),(.45,.55,.75)),rim=((0,1,.05),1.12,(0,0,0),(.2,-1,.45)))
def px(p): im=bpy.data.images.load(p); a=np.empty(im.size[0]*im.size[1]*4,np.float32); im.pixels.foreach_get(a); r=a.reshape(im.size[1],im.size[0],4)[...,:3].copy(); bpy.data.images.remove(im); return r
bg=None
for vn,(d,sc,tg,sd) in views.items():
    q=norm(np.array(sd,float)); [setattr(sun.inputs[i],"default_value",q[i]) for i in range(3)]; base=None
    for n,o in sets:
        for _,x in sets: x.hide_render=x is not o
        s.render.resolution_x,s.render.resolution_y=1200,900
        dv=Vector(d).normalized();cam.ortho_scale=sc;co.location=Vector(tg)+dv*4;co.rotation_euler=dv.to_track_quat("Z","Y").to_euler()
        p=f"{out}/renders/{ver}_{n}_{vn}.png";s.render.filepath=p;bpy.ops.render.render(write_still=True); a=px(p)
        if base is None: base=a; mk=(abs(a-a[0,0]).max(2)>.02)
        else:
            m2=abs(a-a[0,0]).max(2)>.02; un=mk|m2; print("OPT diff",vn,n,"mean abs /255:",round(float(abs(a-base)[un].mean()*255),2),"silhouette overlap:",round(float((mk&m2).sum()/un.sum()),4))
for i,x in enumerate(norm(np.array([.45,.55,.75]))): sun.inputs[i].default_value=x
bpy.data.objects.remove(co); bpy.data.objects.remove(fo)
for o in (L1,L2): o.hide_set(True)
for o in lods: o.hide_render=o is not L0
bpy.ops.wm.save_as_mainfile(filepath=f"{out}/monkey_groom_{ver}.blend")
for o in (L1,L2): o.hide_set(False)
bpy.ops.object.select_all(action="DESELECT")
for o in lods: o.select_set(True)
p=f"{out}/Monkey_Fur_{ver}_furonly.fbx"
bpy.ops.export_scene.fbx(filepath=p,use_selection=True,object_types={"MESH"},mesh_smooth_type="OFF",colors_type="SRGB",axis_forward="-Z",axis_up="Y",bake_anim=False,use_tspace=False,apply_scale_options="FBX_SCALE_ALL")
bpy.ops.import_scene.fbx(filepath=p)
for q in bpy.context.selected_objects:
    o=bpy.data.objects[q.name.split(".")[0]]; R=np.array(q.matrix_world.to_3x3().normalized()); cn=np.array([x.vector[:] for x in q.data.corner_normals])@R.T; li=np.array([l.vertex_index for l in q.data.loops]); ref=get(o.data.attributes["fur_n"].data,"vector",3)[li]
    print("OPT fbx",q.name,"normal min dot",round(float((cn*ref).sum(1).min()),4))
