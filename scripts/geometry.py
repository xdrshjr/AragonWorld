"""Low-poly modelling helpers. Metres, Z up, local front faces -Y."""
import bpy,bmesh,json,os,sys
from math import *
from mathutils import Vector, Matrix, Euler
from functools import lru_cache
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
cream='fff1d6'; white='fff9ed'; coral='ed7156'; red='c94b42'; aqua='65b9c8'; mint='92cfa4'
teal='267e80'; dark='264653'; gold='ffbe48'; wood='b17d55'; oak='784b3d'; brown='4a3031'
green='469753'; lime='a6ce55'; rose='ff94a0'; glass='397288'; sky='83cad2'; blue='498bc0'
def rgb(s):
    return [int(s[i:i+2],16)/255 for i in (0,2,4)]+[1]
def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version=0
    scene=bpy.context.scene
    scene.render.fps=30
    scene.frame_start=1
    scene.frame_end=91
    scene.view_settings.view_transform='Standard'
    scene.world=bpy.data.worlds.new('Daylight')
    scene.world.color=(.7,.81,.88)
def group(name):
    global col
    col=bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col
def save(name,scale=14):
    for a in bpy.context.screen.areas:
        if a.type=='VIEW_3D':
            v=a.spaces.active
            v.shading.color_type='VERTEX'
            v.shading.show_cavity=True
            v.overlay.show_overlays=False
            v.region_3d.view_distance=scale
            v.region_3d.view_rotation=Vector((-.4,1,-.68)).to_track_quat('-Z','Y')
    bpy.ops.wm.save_as_mainfile(filepath=str(ROOT/'blender'/(name+'.blend')),compress=True)
def export(cat,name,animated=False):
    folder=ROOT/'assets'/cat
    folder.mkdir(exist_ok=True)
    bpy.context.view_layer.update()
    bpy.ops.object.select_all(action='DESELECT')
    for o in col.objects:o.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(folder/(name+'.glb')),use_selection=True,export_animations=animated,export_animation_mode='NLA_TRACKS',export_extras=True,export_yup=True,export_vertex_color='ACTIVE',export_force_sampling=True,export_anim_slide_to_zero=True)
    if cat=='characters':normalize_skin_roots(folder/(name+'.glb'))
def normalize_skin_roots(file):
    """Keep skinned primitives at scene level, per glTF skinning semantics."""
    import struct
    blob=file.read_bytes()
    end=20+struct.unpack_from('<I',blob,12)[0]
    gltf=json.loads(blob[20:end])
    roots=gltf['scenes'][0]['nodes']
    for idx in list(roots):
        parent=gltf['nodes'][idx]
        for child in list(parent.get('children',[])):
            if 'skin' in gltf['nodes'][child]:
                assert not {'translation','rotation','scale','matrix'}.intersection(parent)
                parent['children'].remove(child)
                roots.append(child)
    data=json.dumps(gltf,separators=(',',':')).encode()
    data+=b' '*(-len(data)%4)
    file.write_bytes(blob[:8]+struct.pack('<II',20+len(data)+len(blob)-end,len(data))+b'JSON'+data+blob[end:])
def paint():
    m=bpy.data.materials.get('Bay pigment')
    if m:return m
    m=bpy.data.materials.new('Bay pigment')
    m.use_nodes=True
    nt=m.node_tree
    v=nt.nodes.new('ShaderNodeVertexColor')
    v.layer_name='Tint'
    p=nt.nodes.get('Principled BSDF')
    nt.links.new(v.outputs[0],p.inputs[0])
    p.inputs['Roughness'].default_value=.85
    return m
@lru_cache(None)
def cube(w,d,h,r):
    bm=bmesh.new()
    bmesh.ops.create_cube(bm,size=1)
    bmesh.ops.scale(bm,vec=(w,d,h),verts=bm.verts[:])
    if r:bmesh.ops.bevel(bm,geom=bm.edges[:],offset=min(r,min(w,d,h)*.47),segments=2,affect='EDGES',profile=.5)
    bm.verts.index_update()
    out=([v.co.copy() for v in bm.verts],[[v.index for v in f.verts] for f in bm.faces])
    bm.free()
    return out
def mat(rot):
    if isinstance(rot,Matrix):return rot
    return Euler(rot).to_matrix()
I=Matrix.Identity(3)
def at(p=(0,0,0),rot=(0,0,0)):
    global shift,orient
    shift=Vector(p);orient=mat(rot)
def begin(name):
    global verts,faces,colors,smoothed,weights,part,joint
    verts=[];faces=[];colors=[];smoothed=[];weights={};part=name;joint=None
    at()
def bone(name):
    global joint
    joint=name
def geo(p,V,F,c,rot=I,smooth=False):
    n=len(verts)
    A=orient@mat(rot)
    t=shift+orient@Vector(p)
    verts.extend(t+A@Vector(v) for v in V)
    faces.extend([[n+i for i in f] for f in F])
    colors.extend([rgb(c)]*len(V))
    smoothed.extend([smooth]*len(F))
    if joint:weights.setdefault(joint,[]).extend(range(n,len(verts)))
def end(rig=None):
    me=bpy.data.meshes.new(part)
    me.from_pydata(verts,[],faces)
    me.update()
    me.polygons.foreach_set('use_smooth',smoothed)
    ca=me.color_attributes.new(name='Tint',type='BYTE_COLOR',domain='POINT')
    ca.data.foreach_set('color_srgb',[x for c in colors for x in c])
    me.materials.append(paint())
    ob=bpy.data.objects.new(part,me)
    col.objects.link(ob)
    ob['part']=part
    if rig:
        for name,ids in weights.items():ob.vertex_groups.new(name=name).add(ids,1.,'REPLACE')
        ob.parent=rig
        ob.modifiers.new('Skin','ARMATURE').object=rig
    return ob
def box(x,y,z,w,d,h,c,r=0,rot=I):
    geo((x,y,z),*cube(w,d,h,r),c,rot)
def lathe(p,rings,c,n=12,rot=I,smooth=True):
    V=[];F=[]
    for k,(z,a,b) in enumerate(rings):
        for j in range(n):
            t=tau*j/n
            V.append((a*cos(t),b*sin(t),z))
            if k:
                u=k*n+j;v=k*n+(j+1)%n
                F.append((u-n,v-n,v,u))
    F.extend([list(reversed(range(n))),list(range(len(V)-n,len(V)))])
    geo(p,V,F,c,rot,smooth)
def ball(x,y,z,a,b,h,c,n=12,rot=I,smooth=True):
    m=max(4,n//2)
    lathe((x,y,z),[(h*sin(t),a*cos(t),b*cos(t)) for t in [-1.51+3.02*i/m for i in range(m+1)]],c,n,rot,smooth)
def cyl(x,y,z,r,h,c,n=12,top=None,rot=I):
    t=r if top is None else top
    lathe((x,y,z),[(-h/2,r,r),(h/2,t,t)],c,n,rot,False)
def rod(a,b,r,c,n=8,top=None):
    a,b=Vector(a),Vector(b)
    cyl(*((a+b)*.5),r,(a-b).length,c,n,top,(b-a).to_track_quat('Z','Y').to_matrix())
def path(points,r,c,n=7):
    for a,b in zip(points,points[1:]):rod(a,b,r,c,n)
def disc(x,y,z,r,h,c,n=16):
    cyl(x,y,z,r,h,c,n,rot=(pi/2,0,0))
def prism(points,z,h,c):
    N=len(points)
    geo((0,0,z),[(x,y,t) for t in (0,h) for x,y in points],[list(reversed(range(N))),list(range(N,2*N))]+[(i,(i+1)%N,(i+1)%N+N,i+N) for i in range(N)],c)
def letters(txt,x,y,z,size,c):
    font=bpy.data.curves.new('Sign','FONT')
    font.body=txt;font.align_x='CENTER';font.align_y='CENTER'
    font.size=size;font.extrude=.009;font.resolution_u=3
    o=bpy.data.objects.new('lettering',font)
    col.objects.link(o)
    dg=bpy.context.evaluated_depsgraph_get()
    mesh=o.evaluated_get(dg).to_mesh()
    geo((x,y,z),[v.co.copy() for v in mesh.vertices],[f.vertices[:] for f in mesh.polygons],c,(pi/2,0,0))
    o.evaluated_get(dg).to_mesh_clear()
    bpy.data.objects.remove(o,do_unlink=True)
    bpy.data.curves.remove(font)
