import bpy, collections
r=bpy.data.objects['LionRig']; s=bpy.context.scene; P={}
a=r.animation_data.action; n0,n1=int(a.frame_range[0]),int(a.frame_range[1])
for f in range(n0,n1+1):
    s.frame_set(f); P[f]={n:(r.matrix_world@r.pose.bones[n].head).copy() for n in ('arm_left_c','arm_right_c','leg_left_c','leg_right_c','hips')}
by=collections.defaultdict(list)
for f in range(n0+1,n1):
    for n in P[f]:
        j=(P[f+1][n]-2*P[f][n]+P[f-1][n]).length
        if j>0.04: by[n].append(f)
print('JERK', {k:v for k,v in by.items()}, 'worst', round(max((P[f+1][n]-2*P[f][n]+P[f-1][n]).length for f in range(n0+1,n1) for n in P[f]),3))
