from geometry import *
props='oak pine palm shrub blossoms grass lamp bench bin mailbox hydrant stop signal arrow speed bollard parasol table chair menu planter fence rock cover'.split()
roads={'street':'EW','lane':'EW','bend':'NE','cross':'NESW','tee':'NEW','zebra':'EW','end':'E','walk':'EW','corner':'NE','plaza':'NESW','lawn':'','meadow':''}
def bloom(x,y,z,c,a=.07):
    for i in range(5):
        t=tau*i/5
        ball(x+a*cos(t),y+a*sin(t),z,a*.78,a*.76,a*.7,c,6)
    ball(x,y,z+a*.45,a*.65,a*.65,a*.53,gold,6)
def prop(name):
    if name in props[:3]:
        cyl(0,0,1.22,.247,2.44,oak,10,.136)
        cyl(0,0,.217,.367,.434,wood,10,.204)
        if name=='oak':
            for j in range(5):
                a=j*tau/5
                x=.739*cos(a);y=.739*sin(a)
                rod((0,0,1.125),(x,y,2.43),.132,wood)
                ball(x,y,2.541+.151*cos(j*2),.978,.932,.944,['72b956','61ad5a','85bf57'][j%3],10,smooth=False)
            ball(0,0,3.219,1.19,1.11,1.058,'8ec957',12,smooth=False)
            for j in range(9):
                a=tau*j/9
                ball(1.476*cos(a),1.476*sin(a),2.493+.341*sin(j*4),.126,.12,.139,coral,6)
        if name=='pine':
            for j in range(4):cyl(0,0,1.864+j*.74,1.314-j*.214,1.986,['287565','358771','479e76','78b767'][j],10,.038)
        if name=='palm':
            for j in range(9):
                cyl(0,0,.392+j*.247,.245-j*.009,.241,wood,9,.2-j*.009)
            for j in range(10):
                at((0,0,2.536),(0,0,j*2.4))
                q=1 if j%2 else .656
                V=[(0,0,0),(.92*q,-.373,.401),(1.495*q,-.297,.311),(2.01*q,0,-.18 if q==1 else .28),(1.495*q,.297,.311),(.92*q,.373,.401),(1.16*q,0,.598 if q==1 else .863)]
                geo((0,0,0),V,[(i,(i+1)%6,6) for i in range(6)],lime if j%2 else green)
            at()
            for j in range(3):ball(.261*cos(j*2),.261*sin(j*2),2.422,.175,.185,.216,oak,8)
    if name in ['shrub','blossoms','planter']:
        z=.41 if name=='planter' else 0
        if z:
            box(0,0,.211,1.533,.601,.424,wood,.045)
            box(0,0,.41,1.597,.668,.091,oak,.027)
        for j in range(3):
            x=(j-1)*.401
            ball(x,0,z+.207,.359,.341,.347 if name=='shrub' else .229,[green,'6fb051',green][j],9)
            if name!='shrub':
                bloom(x,-.088,z+.412,[rose,coral,white][j],.102)
    if name=='grass':
        for j in range(8):
            cyl(.184*cos(2*j),.157*sin(2*j),.111,.046,.261,lime,5,.005,(.5*sin(j),.45*cos(j),0))
    if name=='lamp':
        cyl(0,0,1.521,.085,3.04,dark,10,.059)
        cyl(0,0,.287,.185,.576,dark,10,.131)
        for h in [.48,2.83,3.07]:cyl(0,0,h,.146,.081,gold)
        cyl(0,0,3.123,.218,.191,dark,8,.343)
        cyl(0,0,3.499,.277,.617,'fff2b3',8,.36)
        for j in range(4):
            at((0,0,0),(0,0,j*pi/2))
            rod((.284,0,3.186),(.367,0,3.81),.029,dark)
        at()
        cyl(0,0,3.928,.49,.301,dark,8,.089)
        ball(0,0,4.113,.087,.086,.106,gold,8)
    if name in ['bench','chair']:
        w=2 if name=='bench' else .57
        for j in range(4):box(0,-.233+.151*j,.477,w,.14,.075,wood,.022)
        for j in range(2):box(0,.267,.757+j*.178,w,.082,.151,wood,.023)
        for s in [-1,1]:
            x=s*(w*.5-.083)
            for j in [-1,1]:rod((x,j*.233,.035),(x,j*.191,.459),.045,dark)
            rod((x,.212,.41),(x,.3,1.015),.047,dark)
            box(x,0,.4,.097,.574,.081,dark)
    if name=='bin':
        cyl(0,0,.477,.342,.936,teal)
        cyl(0,0,.878,.37,.161,dark)
        cyl(0,0,1,.371,.138,mint,12,.292)
        box(0,-.326,.766,.339,.046,.163,dark,.02)
        for j in range(9):
            a=j*tau/9
            cyl(.338*cos(a),.338*sin(a),.372,.023,.631,mint,6)
    if name=='mailbox':
        cyl(0,0,.537,.092,1.071,oak)
        box(0,0,1.198,.541,.741,.467,red,.092)
        box(0,-.369,1.201,.446,.042,.354,coral,.02)
        box(0,-.401,1.269,.286,.019,.049,brown)
        box(.292,0,1.462,.058,.061,.418,cream)
        box(.292,-.091,1.641,.062,.207,.119,gold)
    if name=='hydrant':
        cyl(0,0,.399,.169,.795,red)
        for h in [.096,.707]:cyl(0,0,h,.218,.081,coral)
        ball(0,0,.79,.166,.169,.126,red,10)
        rod((-.318,0,.451),(.318,0,.451),.12,red)
        for s in [-1,1]:rod((s*.254,0,.451),(s*.341,0,.451),.14,gold)
    if name in ['stop','signal','arrow','speed']:
        cyl(0,0,1.225,.049,2.45,dark)
        cyl(0,0,.101,.136,.202,dark)
        if name=='signal':
            box(0,0,2.451,.43,.32,1.131,dark,.068)
            for j,c in enumerate([mint,gold,red]):disc(0,-.171,2.129+.319*j,.13,.056,c)
        elif name=='arrow':
            for j in [-1,1]:
                box(.13*j,-.081,2.209+.207*j,1.252,.101,.35,teal,.029)
                letters('PIER >' if j==1 else '< BAY',.13*j,-.144,2.208+.207*j,.255,cream)
        else:
            disc(0,0,2.312,.423,.105,red if name=='speed' else teal,20)
            disc(0,-.059,2.312,.334,.032,white,20)
            letters('20' if name=='speed' else 'BUS',0,-.083,2.312,.392 if name=='speed' else .277,dark)
            if name=='stop':
                box(0,-.067,1.373,.571,.108,.829,cream,.042)
                for j in range(5):box(0,-.136,1.622-j*.104,.428-.044*j,.02,.028,teal)
    if name=='bollard':
        cyl(0,0,.389,.096,.778,dark)
        for h in [.56,.698]:cyl(0,0,h,.102,.068,gold)
        ball(0,0,.771,.096,.096,.098,dark)
    if name=='parasol':
        cyl(0,0,1.318,.045,2.636,wood)
        cyl(0,0,.079,.252,.158,cream)
        for j in range(12):
            a=j*pi/6;b=a+pi/6
            V=[(r*cos(t),r*sin(t),z) for r,z in [(.026,2.754),(.761,2.593),(1.336,2.297),(1.336,2.115)] for t in [a,b]]
            geo((0,0,0),V,[(0,2,3,1),(2,4,5,3),(4,6,7,5)],coral if j%2 else cream)
            rod((0,0,2.727),V[4],.021,cream)
        ball(0,0,2.776,.072,.072,.067,gold)
    if name=='table':
        for h,r,d,c in [(.073,.341,.145,dark),(.417,.065,.715,dark),(.808,.648,.095,wood),(.862,.561,.031,'d89c60')]:cyl(0,0,h,r,d,c,20)
    if name=='menu':
        for s in [-1,1]:
            for k in [-1,1]:rod((s*.416,k*.396,.025),(s*.416,0,1.318),.058,wood)
        at((0,-.204,.72),(.3,0,0))
        box(0,0,0,.916,.118,1.227,wood,.034)
        box(0,-.071,0,.777,.041,1.098,dark)
        letters('MENU',0,-.102,.331,.203,cream)
        for j in range(4):box(0,-.109,.117-j*.147,.518-.032*j,.021,.028,cream)
    if name=='fence':
        for j in range(6):
            x=(j-2.5)*.328
            box(x,0,.499,.213,.129,.96,cream,.026)
            cyl(x,0,1.02,.147,.151,cream,4,.012,(0,0,pi/4))
        for z in [.245,.71]:box(0,.079,z,2,.101,.122,wood)
    if name=='rock':
        for j in range(2):ball(.499*j,0,.172,.527-j*.234,.399-j*.14,.456-j*.221,'a0ada9',7,smooth=False)
    if name=='cover':
        cyl(0,0,.007,.382,.014,dark,20)
        cyl(0,0,.016,.341,.008,'697682',20)
        for j in range(-2,3):box(.104*j,0,.022,.047,.449-.067*abs(j),.007,dark)
def road(name):
    links=roads[name]
    if name in ['meadow','lawn']:
        box(0,0,.009,10,10,.202,'9bce70')
        if name=='meadow':
            for j in range(18):
                x=4.53*sin(j*2.943);y=4.6*cos(j*3.68)
                cyl(x,y,.198,.042,.186,green,5)
                cyl(x,y,.286,.129,.056,white if j%2 else gold,7,.091)
                cyl(x,y,.322,.053,.02,coral,4)
        else:
            for j in range(9):box(4*sin(j*7),4*cos(j*3),.111,.18,.08,.003,'a5d579')
        return
    if name=='plaza':
        box(0,0,0,10,10,.191,'c3a98b')
        for j in range(8):
            for k in range(8):box(j*1.25-4.375,k*1.25-4.375,.101,1.235,1.235,.022,'e8cfaa' if (j+k)%3 else 'f3dbb7')
        return
    if name in ['walk','corner']:
        box(0,0,.04,10,10,.13,'9bce70')
        for j in range(-5,5):
            for k in range(-5,5):
                if (-1<=k<1 and (j>=-1 or name=='walk')) or (name=='corner' and -1<=j<1 and k>=1):
                    box(j+.5,k+.5,.111,.993,.993,.018,'f0d9b7')
        return
    box(0,0,-.091,10,10,.182,'717f8e')
    # Tile each corner separately so all four connection seams coincide.
    for s in [-1,1]:
        for t in [-1,1]:
            box(s*4,t*4,.055,2,2,.11,'efd3ad')
    for j,k in enumerate('ENWS'):
        at((0,0,0),(0,0,j*pi/2))
        if k not in links:
            box(4,0,.055,2,6,.11,'efd3ad')
            for a in range(6):box(3.055,a-2.5,.066,.11,.981,.132,cream)
        else:
            for s in [-1,1]:
                for a in range(2):box(3.5+a,s*3.058,.066,.985,.116,.132,cream)
                box(4,s*2.82,.006,2,.079,.012,cream)
            if name!='zebra':box(4,0,.007,1.343,.111,.014,gold if name=='lane' else white)
    at()
    if links=='EW':
        for s in [-1,1]:
            box(0,s*2.82,.006,6,.079,.012,cream)
        if name=='zebra':
            for j in range(10):box(0,(j-4.5)*.55,.008,3.571,.295,.016,white)
            for s in [-1,1]:box(s*2.396,0,.006,.176,5.2,.012,white)
        else:
            for j in [-1,0,1]:box(j*2,0,.006,1.33,.111,.012,gold if name=='lane' else white)
    elif name=='bend':
        # Outer pavement follows a six-metre arc between both straight tiles.
        for j in range(12):
            a=j*pi/24;b=(j+1)*pi/24
            def pt(t,r):return (3-r*cos(t),3-r*sin(t))
            prism([(-3,-3),pt(b,6),pt(a,6)],0,.11,'efd3ad')
            for r,depth,level,hue in [(6,.11,.11,cream),(5.82,.079,0,cream)]:
                prism([pt(a,r),pt(a,r+depth),pt(b,r+depth),pt(b,r)],level,.014,hue)
        for j in range(4):
            u=(j+.5)*pi/8
            box(3-3*cos(u),3-3*sin(u),.007,.772,.121,.014,white,0,(0,0,u-pi/2))
    else:
        for j,k in enumerate('ENWS'):
            if k in links:
                at((0,0,0),(0,0,j*pi/2))
                box(2.741,1.412,.009,.184,2.57,.018,white)
def build():
    for category,assets,fn,spacing in [('roads',roads,road,11),('props',props,prop,4.5)]:
        reset()
        for i,name in enumerate(assets):
            col=group(name)
            begin(name);fn(name);obj=end()
            export(category,name)
            obj.location=((i%4-1.5)*spacing,(len(assets)/8-.5-i//4)*spacing,0)
        save(category,spacing*2.95)
