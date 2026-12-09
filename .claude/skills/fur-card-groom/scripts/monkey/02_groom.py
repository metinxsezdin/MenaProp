# Symmetrise body, build flow field, hair cards with transferred smooth normals, guides, FBX, previews.
import bpy, bmesh, sys, math
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
out,ver=sys.argv[sys.argv.index("--")+1:]
rng=np.random.default_rng(7)
bpy.ops.wm.open_mainfile(filepath=f"{out}/monkey_body_v01.blend")
o=bpy.data.objects["Monkey_Groom_Body"]; me=o.data
def arr(m):
    a=np.empty(len(m.vertices)*3); m.vertices.foreach_get("co",a); return a.reshape(-1,3)
ss=lambda a,b,x: (lambda t:t*t*(3-2*t))(np.clip((x-a)/(b-a),0,1))
# ---- straighten the midline, then mirror
v=arr(me); xs=np.linspace(-.5,.5,41); mid=[]
for x in xs:
    s=(abs(v[:,0]-x)<.018)&((v[:,2]>.12)|(v[:,0]<-.24))
    mid.append((v[s,1].min()+v[s,1].max())/2 if s.sum()>5 else np.nan)
mid=np.array(mid); ok=~np.isnan(mid); mid=np.interp(xs,xs[ok],mid[ok])
for _ in range(2): mid=np.convolve(np.pad(mid,1,mode="edge"),[.25,.5,.25],"valid")
low=1-ss(0,.1,v[:,2]); low[v[:,0]<-.2]=0
xq=v[:,0]*(1-low)+np.clip(v[:,0],-.1,.22)*low
v[:,1]-=np.interp(xq,xs,mid)
me.vertices.foreach_set("co",v.ravel()); me.update()
bm=bmesh.new(); bm.from_mesh(me)
bmesh.ops.bisect_plane(bm,geom=bm.verts[:]+bm.edges[:]+bm.faces[:],plane_co=(0,0,0),plane_no=(0,1,0),clear_outer=True,dist=1e-5)
for x in bm.verts:
    if abs(x.co.y)<1e-4: x.co.y=0
bmesh.ops.mirror(bm,geom=bm.verts[:]+bm.edges[:]+bm.faces[:],axis="Y",merge_dist=2e-4)
bmesh.ops.recalc_face_normals(bm,faces=bm.faces[:]); bmesh.ops.triangulate(bm,faces=bm.faces[:])
bm.to_mesh(me); print("SYM nonmanifold",sum(not e.is_manifold for e in bm.edges),"faces",len(bm.faces)); bm.free()
v=arr(me); nv=len(v)
F=np.empty(len(me.loop_triangles)*3,int); me.loop_triangles.foreach_get("vertices",F); F=F.reshape(-1,3)
E=np.empty(len(me.edges)*2,int); me.edges.foreach_get("vertices",E); E=E.reshape(-1,2)
norm=lambda a:a/np.maximum(np.linalg.norm(a,axis=-1,keepdims=True),1e-9)
fn=np.cross(v[F[:,1]]-v[F[:,0]],v[F[:,2]]-v[F[:,0]]); N=np.zeros((nv,3))
for k in range(3): np.add.at(N,F[:,k],fn)
N=norm(N); deg=np.bincount(E.ravel(),minlength=nv)[:,None]
def smooth(a,n,unit=False):
    for _ in range(n):
        b=np.zeros_like(a); np.add.at(b,E[:,0],a[E[:,1]]); np.add.at(b,E[:,1],a[E[:,0]])
        a=.5*a+.5*b/np.maximum(deg,1)
        if unit: a=norm(a)
    return a
SN=smooth(N,60,True)
X,Y,Z=v.T; AY=abs(Y)
# ---- regions (0..1 masks)
head=ss(.255,.30,X+.35*(Z-.2))*ss(.10,.14,Z+ .25*(X-.35)); tail=1-ss(-.25,-.215,X); tail*= (Z<.22)
limb=(1-ss(-.10,-.035,Z))*(1-tail)
front=ss(.12,.2,X); chest=ss(.17,.26,X)*(1-head)*(1-limb)
belly=ss(.35,.8,-SN[:,2])*(1-limb)*(1-head)*(1-tail)
mane=ss(.10,.2,X)*(1-head)*(1-limb)
# ---- bare areas
w=np.interp(Z,[.115,.135,.17,.205,.235,.262,.285,.297],[0,.036,.047,.040,.056,.062,.05,0])
face=(X>.385)&(AY<w); ear=(AY>.080)&(X>.285)&(X<.372)&(Z>.218)&(Z<.33)
bare=np.clip(smooth((face|ear).astype(float)[:,None],3)[:,0],0,1); bare=np.maximum(bare,1-ss(-.318,-.285,Z))
# ---- flow
D=np.zeros((nv,3)); D+=np.array([-1,0,-.18])
side=(1-abs(SN[:,2]))[:,None]; D+=side*np.array([0,0,-.45])
mix=lambda a,b,t: a*(1-t[:,None])+b*t[:,None]
D=mix(D,np.array([-.55,0,-1.]),mane*(1-ss(.5,.9,SN[:,2])))
D=mix(D,np.array([-.25,0,-1.]),chest*ss(0,.6,SN[:,0]))
D=mix(D,np.array([-.12,0,-1.]),limb)
fc=np.array([.50,0,.215]); H=norm(v-fc); H[:,0]-=.55; H[:,2]-=.45*(1-ss(.2,.27,Z)); D=mix(D,H,head)
tb=np.linspace(-.5,-.2,16); tx=[];tz=[]
for b in tb:
    s=(abs(X-b)<.014)&(X<-.2)&(Z<.23); tx.append(X[s].mean() if s.any() else b); tz.append(Z[s].mean() if s.any() else 0)
slope=np.gradient(np.array(tz),tb); T=np.stack([-np.ones(nv),np.zeros(nv),-np.interp(X,tb,slope)],1); D=mix(D,norm(T),tail)
D=norm(D); D=norm(D-N*(D*N).sum(1,keepdims=True)); D=smooth(D,12); D=norm(D-N*(D*N).sum(1,keepdims=True))
# ---- length
L=np.full(nv,.034); L=L*(1-mane)+.050*mane; L=L*(1-head)+.036*head
cheek=head*ss(.05,.075,AY)*(1-ss(.23,.27,Z)); L=L*(1-cheek)+.044*cheek
L=L*(1-limb)+(.018+.014*ss(-.28,-.06,Z))*limb; L=L*(1-tail)+.024*tail
L*=1-.7*smooth(bare[:,None],5)[:,0]
# ---- puff: where the blue reference carries volume (crown, cheeks, nape, shoulders, chest)
nape=ss(.16,.24,X)*(1-ss(.30,.34,X))*ss(.12,.2,Z)
puff=np.clip(np.maximum.reduce([head*.85,cheek,mane,nape,chest,.35*belly,.30*(1-limb)*(1-tail),.35*limb*ss(-.2,-.05,Z),.22*tail]),0,1)
puff=smooth((puff*(1-np.clip(bare*1.5,0,1)))[:,None],10)[:,0]
earD=np.sqrt(((X-.335)/1.)**2+((Z-.27)/1.25)**2); puff*=1-.85*(1-ss(.035,.062,earD))*ss(.05,.07,AY)*head
L*=1+.15*puff
# ---- colour (sRGB, read from the blue reference)
c=lambda *a:np.array(a)/255.
C=np.tile(c(62,98,160),(nv,1)); C=mix(C,c(50,74,130),ss(.5,.95,SN[:,2])*(1-head)); C=mix(C,c(72,118,178),head)
C=mix(C,c(98,142,184),np.maximum(belly,chest*ss(.3,.8,SN[:,0]))); C=mix(C,c(92,134,182),limb*ss(.2,.8,-SN[:,1]*np.sign(Y))*ss(-.28,-.1,Z))
C=mix(C,c(52,66,108),1-ss(-.31,-.18,Z)); C=mix(C,c(40,50,88),tail*(1-ss(-.47,-.32,X)))
C=smooth(C,6)
skin=np.tile(c(150,130,136),(nv,1)); skin=mix(skin,c(104,98,112),ear.astype(float)); skin=mix(skin,c(72,74,94),1-ss(-.33,-.2,Z))
BC=mix(C*.80,skin,np.clip(bare*1.6,0,1))
# ---- body texture keeps the eyes: pull eye pixels into vertex colour
img=next((n.image for m in me.materials if m for n in m.node_tree.nodes if n.type=="TEX_IMAGE" and n.image and n.image.colorspace_settings.name=="sRGB"),None)
if img:
    iw,ih=img.size; px=np.empty(iw*ih*4,np.float32); img.pixels.foreach_get(px); px=px.reshape(ih,iw,4)
    uv=np.empty(len(me.loops)*2); me.uv_layers[0].data.foreach_get("uv",uv); uv=uv.reshape(-1,2)%1
    li=np.empty(len(me.loops),int); me.loops.foreach_get("vertex_index",li)
    vc=np.zeros((nv,3)); vc[li]=px[(uv[:,1]*(ih-1)).astype(int),(uv[:,0]*(iw-1)).astype(int),:3]
    eye=(X>.40)&(Z>.235)&(Z<.272)&(AY>.014)&(AY<.055)&((vc[:,0]-vc[:,2])>.06); 
    for sg in (1,-1):
        e=eye&(Y*sg>0)
        if e.any():
            ce=v[e].mean(0); d=np.sqrt((Y-ce[1])**2+(Z-ce[2])**2); near_=(d<.0125)&(X>.40); BC[near_&eye]=c(176,104,24); BC[near_&(d<.0075)]=c(176,104,24); BC[(d<.0036)&(X>.40)]=c(14,10,10)
    print("EYE verts",eye.sum())
# ---- poisson roots on one half, mirrored afterwards
bvh=BVHTree.FromPolygons(v.tolist(),F.tolist())
tri=v[F]; area=np.linalg.norm(np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]),axis=1)/2
ok=(tri[:,:,1].mean(1)>=0); p=area*ok; print("AREA",area.sum())
n=90000; fi=rng.choice(len(F),n,p=p/p.sum()); r=rng.random((n,2)); s=np.sqrt(r[:,0]); B=np.stack([1-s,s*(1-r[:,1]),s*r[:,1]],1)
at=lambda a:(a[F[fi]]*(B[...,None] if a.ndim>1 else B)).sum(1)
P,PL,PB=at(v),at(L),at(bare)
def poisson(rad):
    cell=.02; grid={}; keep=[]
    for i in range(n):
        if PB[i]>.5: continue
        q=P[i]; k=tuple((q//cell).astype(int)); hit=False
        for a in (-1,0,1):
            for b in (-1,0,1):
                for d in (-1,0,1):
                    for j in grid.get((k[0]+a,k[1]+b,k[2]+d),()):
                        if ((P[j]-q)**2).sum()<rad[i]**2: hit=True;break
                    if hit:break
                if hit:break
            if hit:break
        if not hit: grid.setdefault(k,[]).append(i); keep.append(i)
    return keep
def near(q):
    h=bvh.find_nearest(Vector(q)); f=F[h[2]]; A,Bq,Cq=v[f]; t=np.array(h[0])
    M=np.linalg.lstsq(np.stack([A,Bq,Cq],1),t,rcond=None)[0] if False else None
    d=1/np.maximum(np.linalg.norm(v[f]-t,axis=1),1e-5); d/=d.sum(); return t,f,d
def spine(root,length,ang,lift,seg,dome=0):
    t,f,d=near(root); pts=[];cur=t
    for k in range(seg+1):
        t,f,d=near(cur); nn=norm(d@N[f]); dr=d@D[f]; dr=norm(dr-nn*(dr@nn)); sd=np.cross(nn,dr)
        dr=dr*math.cos(ang)+sd*math.sin(ang); sd=np.cross(nn,dr); u=k/seg
        pts.append((t+nn*(length*(lift*u**1.3)+dome*(1-(1-u)**2.4)-.0015*(k==0)),nn,sd,norm(d@SN[f]))); cur=t+dr*length/seg
    return pts
V=[];NN=[];CC=[];TT=[];UV=[]
def blade(root,length,width,ang,lift,col,sm,dome=0,prof=(.75,1.,.62,0.),lo=.80,hi=1.04):
    sp=spine(root,length,ang,lift,3,dome); b=len(V)
    for k,(q,nn,sd,sn) in enumerate(sp):
        u=k/3; hw=width*prof[k]/2; cl=np.clip(col*(lo+(hi-lo)*u),0,1)
        nrm=norm(.6*sm+.4*sn)
        for e,off in (((-1,0),(1,0)) if k<3 else ((0,0),)):
            V.append(q+sd*hw*e-nn*hw*.35*(abs(e))); NN.append(nrm); CC.append((*cl,u)); UV.append((e*.5+.5,u))
    for k in range(2):
        a=b+2*k; TT.extend([(a,a+1,a+3),(a,a+3,a+2)])
    TT.append((b+4,b+5,b+6))
PP=at(puff); keep=poisson(np.clip(PL*.25,.0062,.0115)*(1+.25*PP)); print("ROOTS half",len(keep))
PC,PSN=at(C),norm(at(SN))
for i in keep:
    l=PL[i]*rng.uniform(.8,1.2); col=PC[i]*rng.uniform(.95,1.05); lf=rng.uniform(.14,.30); dm=.015*PP[i]
    blade(P[i],l*1.1,l*.34,rng.normal(0,.12),lf,col,PSN[i],dm)
    if rng.random()<.30: blade(P[i],l*1.25,l*.17,rng.choice([-1,1])*rng.uniform(.2,.38),lf*1.15,col*1.05,PSN[i],dm)
# big pointed clumps: roots spread sideways, tips meet
big=[i for i in poisson(.0235-.0045*PP) if PP[i]>.36]; print("CLUMPS_HALF",len(big))
for i in big:
    l=(.034+.014*PP[i])*rng.uniform(.85,1.15); W=l*.62; a0=rng.normal(0,.14); lf=rng.uniform(.08,.22); dm=.024*PP[i]*rng.uniform(.88,1.12)
    _,nn0,sd0,_=spine(P[i],l,a0,0,1)[0]; col=PC[i]*rng.uniform(.92,1.10)
    for off in (-.5,0,.5):
        o_=off*W; k=1-.40*abs(off)
        blade(P[i]+sd0*o_,l*k,l*(.40 if off else .52),a0-math.atan2(o_*.62,l*k),lf*(1 if off else 1.2),col*(1.0 if off else 1.04),PSN[i],dm*(1 if off else 1.06),(.8,1.,.80,0.),.60,1.10)
V=np.array(V);NN=np.array(NN);CC=np.array(CC);TT=np.array(TT);UV=np.array(UV);m=np.array([1,-1,1])
nh=len(V); V=np.r_[V,V*m];NN=np.r_[NN,NN*m];CC=np.r_[CC,CC];UV=np.r_[UV,UV];TT=np.r_[TT,TT[:,::-1]+nh]
fm=bpy.data.meshes.new("Monkey_Fur_Cards"); fm.from_pydata(V.tolist(),[],TT.tolist()); fo=bpy.data.objects.new("Monkey_Fur_Cards",fm); bpy.context.collection.objects.link(fo)
print("CARDS tris",len(TT),"verts",len(V))
li=TT.ravel(); ul=fm.uv_layers.new(name="UVMap"); ul.data.foreach_set("uv",UV[li].ravel())
def vcol(m,c):
    while m.color_attributes: m.color_attributes.remove(m.color_attributes[0])
    a=m.color_attributes.new("Col","BYTE_COLOR","POINT"); a.data.foreach_set("color_srgb",np.clip(c,0,1).astype(np.float32).ravel())
    m.color_attributes.active_color=a
def vecattr(m,name,x): a=m.attributes.new(name,"FLOAT_VECTOR","POINT"); a.data.foreach_set("vector",x.astype(np.float32).ravel())
vcol(fm,CC); vecattr(fm,"fur_n",NN); fm.polygons.foreach_set("use_smooth",[True]*len(TT)); fm.normals_split_custom_set_from_vertices(NN.tolist())
vcol(me,np.c_[BC,np.zeros(nv)]); BN=norm(mix(SN,N,np.clip(bare*1.5,0,1))); vecattr(me,"fur_n",BN); o.name="Monkey_Body"
me.normals_split_custom_set_from_vertices(BN.tolist())
# ---- guides, coloured like the sheet
gk=poisson(np.full(n,.0190)); pal=dict(head=(1,.4,0),mane=(1,.9,0),back=(0,.8,1),belly=(0,.9,.1),limb=(.9,0,.9),tail=(.9,0,.05))
ms={k:bpy.data.materials.new("guide_"+k) for k in pal}
gc=bpy.data.curves.new("Monkey_Guides","CURVE"); gc.dimensions="3D"; gc.bevel_depth=.0009
for i,(k,x) in enumerate(pal.items()): ms[k].diffuse_color=(*x,1); gc.materials.append(ms[k])
R=np.stack([head,mane*.9,np.full(nv,.45),belly*.95,limb,tail],1); PR=at(R)
for i in gk:
    sp=[s[0] for s in spine(P[i],PL[i]*1.1,0,.35,4)]
    for sg in (1,-1):
        s=gc.splines.new("POLY"); s.points.add(4); s.points.foreach_set("co",np.array([(*(q*[1,sg,1]),1) for q in sp]).ravel()); s.material_index=int(PR[i].argmax())
go=bpy.data.objects.new("Monkey_Guides",gc); bpy.context.collection.objects.link(go); print("GUIDES",len(gk)*2)
# ---- preview material: same maths as the Unity shader (wrap diffuse + back-light through thin tips)
mt=bpy.data.materials.new("Monkey_Fur_Preview"); mt.use_nodes=True; nt=mt.node_tree; nt.nodes.clear(); nd=nt.nodes.new; lk=nt.links.new
A=nd("ShaderNodeAttribute");A.attribute_name="Col"; NA=nd("ShaderNodeAttribute");NA.attribute_name="fur_n"; G=nd("ShaderNodeNewGeometry")
sun=nd("ShaderNodeCombineXYZ"); sun.name="SUN"
def vm(op,a,b=None):
    q=nd("ShaderNodeVectorMath");q.operation=op
    for i,x in enumerate((a,b)):
        if x is None: continue
        if isinstance(x,tuple): q.inputs[i].default_value=x
        else: lk(x,q.inputs[i])
    return q.outputs["Value" if op=="DOT_PRODUCT" else "Vector"]
def mm(op,a,b=0,cl=False):
    q=nd("ShaderNodeMath");q.operation=op;q.use_clamp=cl
    for i,x in enumerate((a,b)):
        if isinstance(x,(int,float)): q.inputs[i].default_value=x
        else: lk(x,q.inputs[i])
    return q.outputs[0]
def sc(vec,f):
    q=nd("ShaderNodeVectorMath");q.operation="SCALE"
    if isinstance(vec,tuple): q.inputs[0].default_value=vec
    else: lk(vec,q.inputs[0])
    lk(f,q.inputs["Scale"]); return q.outputs[0]
nl=vm("DOT_PRODUCT",NA.outputs["Vector"],sun.outputs[0]); dif=mm("DIVIDE",mm("ADD",nl,.35),1.35,True)
sz=nd("ShaderNodeSeparateXYZ");lk(NA.outputs["Vector"],sz.inputs[0]); up=mm("ADD",mm("MULTIPLY",sz.outputs[2],.5),.5)
amb=vm("ADD",sc((.26,.28,.32),up),(.20,.19,.22)); lit=vm("ADD",amb,sc((.86,.80,.74),dif))
nv_=vm("DOT_PRODUCT",NA.outputs["Vector"],G.outputs["Incoming"]); rim=mm("POWER",mm("SUBTRACT",1,mm("ABSOLUTE",nv_),True),2.5)
bk=mm("POWER",mm("MULTIPLY",vm("DOT_PRODUCT",G.outputs["Incoming"],sun.outputs[0]),-1,True),2.0)
sss=mm("MULTIPLY",mm("MULTIPLY",rim,mm("ADD",mm("MULTIPLY",bk,2.6),.12)),A.outputs["Alpha"])
fin=vm("ADD",vm("MULTIPLY",A.outputs["Color"],lit),sc((.62,.80,1.0),sss))
em=nd("ShaderNodeEmission");lk(fin,em.inputs[0]);om=nd("ShaderNodeOutputMaterial");lk(em.outputs[0],om.inputs[0])
fm.materials.append(mt); me.materials.clear(); me.materials.append(mt)
for i,x in enumerate(norm(np.array([.45,.55,.75]))): sun.inputs[i].default_value=x
bpy.context.scene.render.engine="BLENDER_EEVEE"; bpy.context.scene.view_settings.view_transform="Standard"
bpy.ops.wm.save_as_mainfile(filepath=f"{out}/monkey_groom_{ver}.blend")
# ---- renders
s=bpy.context.scene; s.render.resolution_x=1400;s.render.resolution_y=1050; s.view_settings.view_transform="Standard"
s.render.engine="BLENDER_EEVEE"; wd=bpy.data.worlds.new("w"); s.world=wd; wd.use_nodes=True; wd.node_tree.nodes["Background"].inputs[0].default_value=(.80,.81,.84,1)
cam=bpy.data.cameras.new("c");cam.type="ORTHO";co=bpy.data.objects.new("c",cam);s.collection.objects.link(co);s.camera=co
def shot(name,dr,scale,tgt=(0,0,0),sd=(.45,.55,.75)):
    q=norm(np.array(sd,float)); [setattr(sun.inputs[i],"default_value",q[i]) for i in range(3)]
    dv=Vector(dr).normalized();cam.ortho_scale=scale;co.location=Vector(tgt)+dv*4;co.rotation_euler=dv.to_track_quat("Z","Y").to_euler()
    s.render.filepath=f"{out}/renders/{ver}_{name}.png";bpy.ops.render.render(write_still=True)
go.hide_render=True
shot("q",(1,.75,.25),1.2); shot("side",(0,1,0),1.12); shot("front",(1,0,0),1.1); shot("back",(-1,0,0),1.1,sd=(-.5,.5,.75))
shot("head",(1,.7,.15),.50,(.33,0,.2)); shot("rim",(0,1,.05),1.12,sd=(.2,-1,.45))
fo.hide_render=True; go.hide_render=False
s.render.engine="BLENDER_WORKBENCH"; s.display.shading.color_type="MATERIAL"; mt.diffuse_color=(.35,.35,.37,1); shot("guides",(1,.75,.25),1.2); shot("guides_side",(0,1,0),1.12)
# ---- Unity FBX, then read it back and compare normals
bpy.ops.object.select_all(action="DESELECT"); o.select_set(True); fo.select_set(True)
p=f"{out}/Monkey_Fur_{ver}.fbx"
bpy.ops.export_scene.fbx(filepath=p,use_selection=True,object_types={"MESH"},mesh_smooth_type="OFF",colors_type="SRGB",axis_forward="-Z",axis_up="Y",bake_anim=False,use_tspace=False,apply_scale_options="FBX_SCALE_ALL")
bpy.ops.import_scene.fbx(filepath=p); q=[x for x in bpy.context.selected_objects if "Fur" in x.name][0]; M=np.array(q.matrix_world.to_3x3().normalized())
cn=np.array([x.vector[:] for x in q.data.corner_normals])@M.T; li=np.array([l.vertex_index for l in q.data.loops])
print("FBX normal min/mean dot",(cn*NN[li]).sum(1).min(),(cn*NN[li]).sum(1).mean(),"colors",[a.name for a in q.data.color_attributes])
