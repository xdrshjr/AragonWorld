from geometry import *
from actors import names
from buildings import spec
from environment import props,roads
import random
def write(p,data):
    (ROOT/p).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
def catalog():
    registry={}
    styles=json.loads((ROOT/'assets/characters/styles.json').read_text())
    labels='海风咖啡馆 阳光便利店 蓝湾住宅 海鸥邮局 花语花店'.split()+ '直路 中线直路 弯道 十字路口 丁字路口 斑马线 道路尽头 人行小径 转角小径 广场砖 草坪 花草地'.split()+ '果树 松树 棕榈 灌木 花丛 草簇 街灯 长椅 垃圾桶 信箱 消防栓 巴士站 信号灯 指路牌 限速牌 路桩 遮阳伞 圆桌 椅子 菜单牌 花箱 木栅栏 岩石 井盖'.split()+names
    for cat,items in [('buildings',spec),('roads',roads),('props',props),('characters',names)]:
        for id in items:
            file=f'assets/{cat}/{id}.glb'
            data=(ROOT/file).read_bytes()
            g=json.loads(data[20:20+int.from_bytes(data[12:16],'little')])
            prim=[p for m in g['meshes'] for p in m['primitives']]
            xyz=[g['accessors'][p['attributes']['POSITION']] for p in prim]
            low=[round(min(v['min'][i] for v in xyz),4) for i in range(3)]
            high=[round(max(v['max'][i] for v in xyz),4) for i in range(3)]
            a=registry[id]=dict(id=id,label=labels.pop(0),type=cat,file=file,triangles=sum(g['accessors'][p['indices']]['count']//3 for p in prim),bounds=[low,high],size=[round(b-c,4) for b,c in zip(high,low)],origin=[0,0,0],collider=None)
            if cat=='buildings':
                w,d=spec[id][:2]
                a.update(collider=dict(box=[w-.8,high[1],d-.95]),interaction=dict(action={'cafe':'socialize','market':'shop','florist':'trade','post':'mail','house':'visit'}[id],point=[0,0,d/2+.42]))
            if cat=='props' and id not in ('cover','grass','blossoms'):
                a['collider']=dict(box=a['size']) if id not in ('palm','oak','pine') else dict(radius=.34)
                if id in ['bench','chair','mailbox','menu','stop','bin','table']:
                    a['interaction']=dict(action=dict(bench='sit',chair='sit',mailbox='mail',menu='read',stop='wait',bin='discard',table='eat')[id],point=[0,0,high[2]+.52])
            if cat=='roads':
                a['links']=list(roads[id])
                a['surface']='road' if id in list(roads)[:7] else 'footpath'
                a['walkPoints']=[[x,.11,z] for x in [-4,4] for z in [-4,4]] if a['surface']=='road' else [[0,.11,0]]
                if id=='zebra':a['walkPoints']+=[[0,.11,-4],[0,.11,4]]
            if cat=='characters':
                a.update(collider=dict(radius=.3),style=styles['presets'][id],animations=[v['name'] for v in g['animations']])
    write('assets/manifest.json',dict(units='metres',axes='Y up, +Z front, north -Z, yaw in degrees about Y',wardrobe='assets/characters/Wardrobe.glb',styles='assets/characters/styles.json',assets=registry))
def layout():
    world=[]
    def put(id,x,y,angle=0,z=.112,scale=1,**opts):
        world.append(dict(id=id,position=[round(x,4),z,round(-y,4)],yaw=angle,scale=scale,**opts))
    for x in range(-25,26,10):
        for y in [-20,-10,0,10,20]:
            a=0
            if y==20:t='meadow'
            elif y==10:t='plaza'
            elif y in (-20,0):
                t='zebra' if x in [-5,15] else 'street'
                if abs(x)==25:
                    t='bend';a={(-25,0):-90,(25,0):180,(-25,-20):0,(25,-20):90}[x,y]
            elif abs(x)==25:t='lane';a=90
            else:t='plaza' if abs(x)==5 else 'lawn'
            put(t,x,y,a,0)
    for x,id in zip([-20,-10,0,10,20],['house','florist','cafe','post','market']):
        put(id,x,10.65)
    for x in [-24,-14.65,-5.21,5.25,15.01,25.35]:
        put('lamp',x,3.49)
        put('planter',x,5.33,90)
    for x in [-24.59,-15.74,-4.66,4.39,15.49,25.62]:
        put('palm' if x>0 else 'oak',x,10.12,scale=.83)
    for item in [('mailbox',-18.32,5.79),('menu',-1.69,5.65),('bin',-6.62,5.54),('arrow',6.32,4.91),('mailbox',12.02,5.62),('stop',23.69,4.63),('hydrant',-12.99,3.51),('speed',-21,3.62),('bench',17.51,5.31)]:
        put(*item)
    for x in [-12.32,-7.8]:
        put('blossoms',x,5.81);put('planter',x,6.43)
    for x in [-24.8,-15.66,-4.59,4.35,15.355,25.55]:
        put('oak',x,7.238,scale=.664)
        put('shrub',x,6.855,scale=.864)
    for x in [-2.856,2.874]:
        put('planter',x,6.51,scale=.93)
    for x in [-5,15]:
        put('signal',x+1.914,-3.485,90)
        put('signal',x-1.914,3.486,-90)
    for x in [-23,-21,-17]:put('fence',x,6.25)
    for x in [-15,15]:
        for i in [-1,1]:
            put('lamp',x+i*3,-3.62,180)
            put('bench',x+i*1.81,-6.231)
            put('palm',x+i*3.55,-7.12)
            put('oak',x+i*2.138,-11.64,scale=1.25)
            put('shrub',x+i*3.513,-12.73)
            put('blossoms',x+i*2.317,-13.875)
            put('rock',x+i*3.87,-10.23)
        put('arrow',x,-14.49,180)
    for x in [-6.7,-2.2,2.2,6.7]:
        for y in [-7.65,-12.65]:
            put('table',x,y);put('parasol',x,y,scale=.94)
            for s in [-1,1]:put('chair',x+s*.942,y,-90*s)
        put('bollard',x,-5.575)
    for x in [-20,-10,0,10,20]:
        put('cover',x,-1.464,0,.012)
        put('lamp',x,-16.41,180)
        for k in [-3,0,3]:put('fence',x+k,-24.365,180)
    for s in [-1,1]:
        for y in [-18,-12,-6,0,6,12,18]:put('palm',s*29.117,y)
    rng=random.Random(5)
    for j in range(18):
        x=-27.43+3.2*j
        put('pine' if j%3 else 'palm',x,21+rng.uniform(-.56,.65),scale=round(rng.uniform(.8,1.44),2))
        put('oak',x,16.97+rng.uniform(-.59,.68),scale=round(rng.uniform(.7,1.042),2))
        put('grass',x,15.94)
        put('shrub',x+1,15.66)
    for id,x,y,a,r in [('Mia',1.35,4.61,21,0),('Coco',-3.26,4.42,26,0),('Pip',-9.751,4.63,-17,0),('Kai',9.118,4.19,90,2.413),('Leo',-1,-4.44,90,4.68),('Mochi',-1.26,4.384,38,0)]:
        put(id,x,y,a,walkRadius=r)
    write('scenes/breeze_bay.json',dict(name='Breeze Bay',instances=world))
    return world
def build():
    reset();catalog();world=layout()
    sources={}
    for name in ['buildings','characters','roads','props']:
        with bpy.data.libraries.load(str(ROOT/'blender'/(name+'.blend')),link=False) as (src,dst):
            dst.collections=[n for n in src.collections if n!='Wardrobe']
        for cl in dst.collections:sources[cl.name]=cl
    for item in world:
        key=item['id'];x,z,y=item['position'];s=item['scale'];angle=radians(item['yaw'])
        src=sources[key]
        if key in names:
            bpy.context.scene.collection.children.link(src)
            rig=next(o for o in src.objects if o.type=='ARMATURE')
            rig.location=(x,-y,z);rig.rotation_euler.z=angle
            for tr in rig.animation_data.nla_tracks:tr.mute=tr.name!=('Walk' if item.get('walkRadius') else 'Idle')
        else:
            dst=group(key+' lot')
            for o in src.objects:
                obj=o.copy();obj.location=(x,-y,z);obj.rotation_euler.z=angle;obj.scale=(s,)*3
                dst.objects.link(obj)
    group('Seaside')
    begin('Coast')
    box(0,0,-.579,60.42,50.42,.987,'cb9567',.258)
    box(0,0,-1.004,61,51,.358,'f6d694',.134)
    box(0,0,-1.497,300,300,.5,'61c9d2')
    end()
    bpy.ops.object.light_add(type='SUN',location=(0,0,30),rotation=(.524,-.48,-.21))
    bpy.context.object.data.energy=2
    bpy.ops.object.camera_add(location=(14,-35,25))
    cam=bpy.context.object
    cam.rotation_euler=(Vector((0,5,2))-cam.location).to_track_quat('-Z','Y').to_euler()
    bpy.context.scene.camera=cam
    save('breeze_bay',39)
