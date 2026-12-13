from geometry import *
skins=['ffcea5','f1ac78','bd7956','814d3a']
haircolors=['6c392b','b45636','352a31','f4bc5b','8c5266','45302c']
fur=[*skins[:3],'fff1d6','d99154','fffaf0']
names=['Leo','Mia','Kai','Mochi','Coco','Pip']
tops=['447fc5','ffc441','478672','f98994','f7b348','6ec6ae']
def preset(i):
    return dict(head=max(0,i-2),hair=i if i<3 else -1,eyes=0,mouth=0,top=i,bottom=[0,2,1,3,0,2][i],shoe=i%3,extra=[-1,0,1,2,3,4][i],skin=fur[i],hairColor=haircolors[i],cloth=tops[i])
def armature():
    ar=bpy.data.armatures.new('Breeze')
    ob=bpy.data.objects.new('Breeze',ar)
    bpy.context.scene.collection.children[-1].objects.link(ob)
    bpy.context.view_layer.objects.active=ob
    bpy.ops.object.mode_set(mode='EDIT')
    def add(name,a,b,parent=None):
        t=ar.edit_bones.new(name);t.head=a;t.tail=b
        if parent:t.parent=ar.edit_bones[parent]
    add('Root',(0,0,0),(0,0,.15))
    add('Body',(0,0,.37),(0,0,.8),'Root')
    add('Head',(0,0,.81),(0,0,1.35),'Body')
    add('Tail',(0,.14,.42),(0,.36,.5),'Body')
    for s,k in [(-1,'L'),(1,'R')]:
        add('Ear'+k,(s*.21,0,1.31),(s*.28,0,1.59),'Head')
        add('Arm'+k,(s*.185,0,.715),(s*.258,0,.56),'Body')
        add('Hand'+k,(s*.258,0,.56),(s*.285,0,.42),'Arm'+k)
        add('Leg'+k,(s*.099,0,.39),(s*.099,0,.23),'Body')
        add('Foot'+k,(s*.099,0,.23),(s*.099,0,.073),'Leg'+k)
    bpy.ops.object.mode_set(mode='OBJECT')
    return ob
def animate(rig):
    ad=rig.animation_data_create()
    for name,count in [('Idle',90),('Walk',30),('Run',21),('Wave',60)]:
        act=bpy.data.actions.get(name)
        if not act:
            act=bpy.data.actions.new(name)
            ad.action=act
            def turn(b,x=0,y=0,z=0):
                p=rig.pose.bones[b]
                A=p.bone.matrix_local.to_3x3()
                p.rotation_quaternion=(A.inverted()@Euler((x,y,z)).to_matrix()@A).to_quaternion()
                p.keyframe_insert('rotation_quaternion',frame=f)
            for j in range(count+1):
                f=j+1;t=tau*j/count
                speed={'Walk':.48,'Run':.81}.get(name,0)
                wave=sin(t/2)**.65 if name=='Wave' else 0
                root=rig.pose.bones['Root']
                root.location.y=(.01*(1-cos(t)) if not speed else speed*.07*sin(t)**2)
                root.keyframe_insert('location',frame=f)
                turn('Body',speed*.16,.035*sin(t),.14*speed*sin(t))
                turn('Head',-.1*speed,.045*cos(t),-.08*sin(t))
                turn('Tail',.22*sin(t),0,.36*cos(t))
                for s,k in [(-1,'L'),(1,'R')]:
                    a=s*speed*sin(t);w=wave if s==1 else 0
                    turn('Ear'+k,.06*cos(t),s*.075*sin(t))
                    turn('Leg'+k,-a)
                    turn('Foot'+k,.87*speed*max(0,s*cos(t)))
                    turn('Arm'+k,a-.31*w,s*(.075+.04*cos(t))-1.53*w)
                    turn('Hand'+k,-.35*speed,-w*(.74+.4*sin(4*t)))
            ad.action=None
        tr=ad.nla_tracks.new()
        tr.name=name
        st=tr.strips.new(name,1,act)
        st.extrapolation='NOTHING'
        tr.mute=name!='Idle'
    bpy.context.scene.frame_set(1)
def face(i,tone=skins[0]):
    c=fur[i+2] if i else tone
    bone('Head')
    ball(0,0,1.12,.361,.317,.343,c,24)
    for s,k in [(-1,'L'),(1,'R')]:
        if not i:
            ball(s*.347,0,1.07,.063,.048,.077,c)
            ball(s*.368,-.036,1.07,.032,.018,.046,'ed987b')
        if i==1:
            bone('Ear'+k)
            for a,y,b,h,co in [(.156,.002,.094,.304,c),(.099,-.044,.06,.213,rose)]:
                lathe((s*.248,y,1.315),[(-.04,a,b),(h*.45,a*.68,b*.66),(h*.93,a*.19,b*.26),(h,.014,.013)],co,10,(0,s*.24,0))
        if i==2:
            bone('Ear'+k)
            ball(.355*s,-.022,1.196,.111,.154,.226,'8f5037',14,(0,-s*.24,0))
        if i==3:
            bone('Ear'+k)
            ball(.175*s,.026,1.52,.104,.093,.286,c,14,(0,s*.17,0))
            ball(.181*s,-.048,1.548,.06,.028,.204,rose,12,(0,s*.17,0))
        bone('Head')
        ball(s*.208,-.242,1.033,.054,.012,.025,'ff9682',10,(0,0,s*.54))
        if i:
            ball(s*.055,-.286,1.031,.09,.049,.07,white,12)
        if i==1:
            for a in [-1,1]:rod((s*.256,-.226,1.034+a*.018),(s*.381,-.204,1.019+a*.05),.006,oak)
    if i:
        ball(0,-.333,1.063,.038,.024,.023,brown)
        bone('Tail')
        if i==3:ball(0,.216,.421,.102,.092,.103,c)
        else:
            pts=[(0,.13,.43),(.05,.286,.43),(.164,.35,.493),(.206,.356,.626),(.176,.354,.71)]
            path(pts,.056,c)
            for p in pts[1:-1]:ball(*p,.058,.059,.061,c,8)
            ball(*pts[-1],.063,.061,.079,white,10)
    else:ball(0,-.312,1.065,.025,.023,.019,'f5a777')
def eyes(i):
    bone('Head')
    for s in [-1,1]:
        x=s*.136
        if i==1:
            path([(x+d,-.312+s*d*.33,1.096+.032*cos(d*38)) for d in [-.04,-.02,0,.02,.04]],.011,brown)
        else:
            ball(x,-.293,1.109,.043,.029,.064 if i==0 else .052,'32262d',16)
            ball(x-.012,-.32,1.135,.014,.006,.016,white,10)
            ball(x+.01,-.318,1.089,.009,.005,.007,wood,8)
            if i==2:rod((x+s*.026,-.305,1.13),(x+s*.06,-.288,1.16),.009,brown)
        ball(x,-.275,1.211,.042,.012,.011,oak,10,(0,s*.13,s*.32))
def mouth(i):
    bone('Head')
    if i==1:
        ball(0,-.329,1.006,.041,.013,.035,brown)
        ball(0,-.34,.994,.029,.009,.016,coral)
    else:path([(x,-.333,1.004+(0 if i else 9*x*x)) for x in [-.049,-.026,0,.026,.049]],.007,brown)
def hair(i):
    bone('Head')
    c=haircolors[i]
    lathe((0,0,1.12),[(.119,.363,.321),(.213,.324,.298),(.312,.227,.209),(.366,.09,.086),(.375,.026,.025)],c,20)
    ball(0,.116,1.203,.373,.248,.272,c,18)
    for s in [-1,1]:
        ball(s*.309,-.103,1.23,.059,.11,.136,c,12,(0,s*.22,0))
        if i==1:
            ball(s*.35,.093,1.142,.129,.141,.221,c,14,(0,-s*.3,0))
            ball(s*.321,.08,1.29,.093,.098,.066,gold)
        if i==4:ball(s*.2,.135,1.03,.161,.187,.262,c)
    if i==2:
        for k in range(11):
            t=tau*k/11
            ball(.269*cos(t),.246*sin(t),1.337+.036*cos(3*t),.126,.127,.128,c,10)
    else:
        for j in range(5):
            t=(j-2)*.505
            ball(.281*sin(t),-.26*cos(t),1.309+.022*sin(j*2),.104,.08,.123 if i!=3 else .086,c,12,(0,.56 if i!=4 else -t,t))
    if i==3:ball(.06,0,1.47,.111,.134,.128,c)
    if i==5:ball(0,.195,1.45,.178,.174,.155,c)
def torso(i):
    bone('Body')
    c=tops[i]
    lathe((0,0,0),[(.402,.224,.171),(.442,.225,.175),(.663,.214,.166),(.734,.179,.145),(.78,.109,.11)],c,16)
    cyl(0,0,.785,.113,.098,cream)
    if i in [0,3]:
        ball(0,.091,.724,.244,.17,.116,c,16)
        box(0,-.168,.494,.224,.027,.089,c,.012)
        for s in [-1,1]:rod((s*.039,-.151,.734),(s*.057,-.183,.591),.008,cream)
    if i in [1,4,5]:
        for s in [-1,1]:
            box(s*.106,-.14,.655,.051,.037,.18,blue if i==4 else cream,.012)
            disc(s*.103,-.169,.622,.018,.017,gold)
        if i==4:box(0,-.166,.519,.25,.024,.189,blue,.01)
        else:
            disc(0,-.183,.545,.046,.016,white)
            disc(0,-.195,.545,.023,.01,gold)
    if i==2:
        box(0,-.17,.554,.042,.02,.286,cream)
        for j in range(3):disc(0,-.189,.49+.071*j,.013,.017,oak)
    for s,k in [(-1,'L'),(1,'R')]:
        bone('Arm'+k)
        a=(s*.171,0,.687);b=(s*.26,0,.55)
        ball(*a,.091,.1,.083,c)
        rod(a,b,.092,c,12,.073)
        bone('Hand'+k)
        rod((s*.254,0,.58),(s*.291,0,.458),.073,c,12,.064)
        ball(s*.284,0,.473,.07,.074,.042,cream)
def lower(i):
    c=[blue,'394358',gold,'764e54'][i]
    bone('Body')
    if i==2:
        lathe((0,0,0),[(.298,.277,.215),(.32,.277,.215),(.426,.207,.148)],gold,20)
        lathe((0,0,0),[(.313,.281,.217),(.328,.276,.214)],white,20)
    else:ball(0,0,.39,.201,.147,.086,c)
    for s,k in [(-1,'L'),(1,'R')]:
        bone('Leg'+k)
        cyl(s*.099,0,.319,.088,.18,cream if i==2 else c,12,.102)
        bone('Foot'+k)
        cyl(s*.099,0,.184,.077,.145,c if i in [0,1] else white)
        cyl(s*.099,0,.236,.086,.038,c if i!=2 else white)
def shoe(i):
    for s,k in [(-1,'L'),(1,'R')]:
        bone('Foot'+k)
        x=s*.1
        box(x,-.036,.038,.184,.267,.07,cream,.033)
        ball(x,-.039,.088,.094,.132,.071,[coral,oak,teal][i])
        for j in range(i+1):
            y=-.105+.024*j
            box(x,y,.156+.201*(y+.07),.079,.014,.012,white,.004,(.235,0,0))
def extra(i):
    bone('Head')
    if i==0:
        bone('Body')
        rod((-.155,-.15,.715),(.199,-.196,.388),.019,oak)
        box(.158,-.177,.423,.177,.09,.142,oak,.03)
        box(.158,-.223,.451,.17,.022,.077,wood,.01)
        disc(.158,-.237,.425,.018,.012,gold)
    if i==1:
        lathe((0,0,0),[(1.334,.428,.397),(1.448,.421,.391),(1.52,.345,.318),(1.597,.211,.194),(1.62,.068,.061)],teal,20)
        ball(0,-.339,1.347,.347,.224,.029,dark,16)
        disc(0,-.404,1.434,.053,.017,gold)
        ball(0,0,1.622,.038,.038,.025,cream)
    if i==2:
        for s in [-1,1]:ball(.249+s*.056,-.197,1.39,.076,.043,.056,red)
        ball(.249,-.229,1.39,.039,.034,.04,gold)
    if i==3:
        for s in [-1,1]:
            path([(.136*s+.094*cos(t*pi/10),-.334,1.115+.092*sin(t*pi/10)) for t in range(21)],.01,dark)
            rod((s*.23,-.334,1.12),(s*.354,0,1.12),.009,dark)
        rod((-.043,-.334,1.12),(.043,-.334,1.12),.009,dark)
    if i==4:
        for j in range(6):ball(-.197+.047*cos(tau*j/6),-.214,1.372+.047*sin(tau*j/6),.034,.032,.035,white,8)
        ball(-.197,-.249,1.372,.034,.035,.035,gold)
def build():
    reset()
    layout=[]
    for i,name in enumerate(names+['Wardrobe']):
        collection=group(name)
        rig=armature()
        defaults=preset(i%6)
        for key,fun,count in [('head',face,4),('hair',hair,6),('eyes',eyes,3),('mouth',mouth,3),('top',torso,6),('bottom',lower,4),('shoe',shoe,3),('extra',extra,5)]:
            for j in (range(count) if i==6 else [defaults[key]]):
                if j<0:continue
                begin(key+'_'+str(j))
                if key=='head':face(j,defaults['skin'])
                else:fun(j)
                if key=='head':
                    for s,k in [(-1,'L'),(1,'R')]:
                        bone('Hand'+k)
                        ball(s*.297,-.002,.417,.061,.074,.069,fur[j+2] if j else defaults['skin'])
                ob=end(rig)
        if i!=6:
            animate(rig)
            for tr in rig.animation_data.nla_tracks:tr.mute=False
        export('characters',name,i!=6)
        if i!=6:
            for tr in rig.animation_data.nla_tracks:tr.mute=tr.name!='Idle'
            rig.location.x=(i-2.5)*1.35
        else:collection.hide_viewport=True;collection.hide_render=True
    save('characters',5)
    (ROOT/'assets/characters/styles.json').write_text(json.dumps(dict(presets={n:preset(i) for i,n in enumerate(names)},skins=skins,colors=dict(head=[skins[0]]+fur[3:],hair=haircolors,top=tops)),indent=2))
