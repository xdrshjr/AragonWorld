from geometry import *
spec={
 'cafe':(8,8,'SALT   CAFE',coral,'f8d697',oak),
 'market':(10,8,'BAY   MART',teal,'fbedd4',teal),
 'house':(8,8,'BLUE BAY',blue,'9ccddd','3c6381'),
 'post':(10,8,'POST',red,'f5b17c','285070'),
 'florist':(8,6,'BLOOM',mint,'ffe0d9','35716b')}
def flowers(x,y,z,w):
    box(x,y,z,w,.36,.25,wood,.04)
    box(x,y,z+.105,w+.058,.385,.065,oak)
    for j in range(int(w*4)):
        a=x-w*.5+.13+j*.25
        ball(a,y,z+.227,.17,.183,.157,green,8)
        ball(a,y-.105,z+.345,.085,.082,.103,[coral,gold,white,rose][j%4],6)
def window(x,z,w,h,frame,kind='',side=1):
    box(x,-.04,z,w+.187,.133,h+.172,frame,.034)
    box(x,-.116,z,w,.06,h,glass)
    box(x,-.15,z+.136*h,w-.04,.019,h*.69,'6097a1')
    for d in [-.22,.06]:
        box(x+w*d,-.174,z+.15*h,.071,.018,h*.47,'91c4c7',0,(0,.46,0))
    for t in [-1,1]:
        box(x+t*w*.5,-.213,z,.067,.183,h,cream)
    box(x,-.216,z+.216*h,w,.11,.062,cream)
    box(x,-.228,z,.057,.11,h,cream)
    box(x,-.22,z-h/2-.045,w+.32,.405,.141,cream,.028)
    if kind:
        for j in range(5):
            a=x+w*(j-2)/6
            v=z-h/2+.04
            if kind=='florist':
                cyl(a,-.28,v+.133,.09,.266,coral,8,.138)
                ball(a,-.28,v+.32,.168,.151,.146,green,8)
                ball(a,-.28,v+.457,.1,.1,.083,rose if j%2 else gold,8)
            if kind=='cafe':
                ball(a,-.278,v+.1,.17,.131,.093,'e69846',8)
                for s in [-1,1]:box(a+s*.061,-.299,v+.176,.027,.124,.022,cream)
            if kind in ('market','post'):
                for k in range(1+j%2):
                    box(a,-.267,v+.135+k*.281,.254,.205,.27,[gold,mint,rose,coral,wood][(j+k)%5] if kind=='market' else wood,.022)
                    box(a,-.376,v+.15+k*.281,.131,.017,.081,cream)
    elif side:
        for s in [-1,1]:
            a=x+s*(w*.5+.23)
            box(a,-.114,z,.32,.094,h+.05,frame,.03)
            for j in range(5):box(a,-.17,z+(j-2)*.164*h,.274,.062,.044,cream)
def hip(w,d,z,h,c,trim):
    a,b=w*.5,d*.5
    A,B=a-1.34,b-1.54
    box(0,0,z-.087,w,d,.21,trim,.067)
    box(0,0,z+.022,w+.055,d+.055,.12,cream,.052)
    for j in range(7):
        f=j/7;g=(j+1)/7
        ring=lambda t,p:[(i*(a+(A-a)*t+p),k*(b+(B-b)*t+p),z+h*t) for i,k in [(-1,-1),(1,-1),(1,1),(-1,1)]]
        geo((0,0,0),ring(f,.082)+ring(g,0),[(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)],c)
    for i in [-1,1]:
        for j in [-1,1]:rod((i*a,j*b,z+.023),(i*A,j*B,z+h),.094,c,8)
    box(0,0,z+h,A*2+.15,B*2+.15,.148,c,.07)
    for j in range(-3,4):box(0,j*B/4,z+h+.075,A*2,.039,.028,trim)
def awning(x,z,w,c):
    n=11
    for j in range(n):
        a=x+(j-5)*w/n
        dye=c if j%2==0 else white
        box(a,-.59,z,w/n+.005,1.176,.101,dye,.022,(.32,0,0))
        box(a,-1.121,z-.227,w/n,.105,.203,dye,.028)
        ball(a,-1.12,z-.302,w/n*.5,.056,.095,dye,8)
def build_one(name):
    w,d,label,c,wall,trim=spec[name]
    a=w/2-.48;b=d/2-.56;z=6.22 if name=='house' else 4.29
    begin('Shell')
    box(0,0,z/2,a*2,b*2,z,wall,.107)
    box(0,0,.232,a*2+.21,b*2+.21,.464,trim,.054)
    box(0,0,.473,a*2+.28,b*2+.28,.142,cream,.043)
    box(0,0,3.19,a*2+.215,b*2+.215,.17,cream,.031)
    for i in [-1,1]:
        for j in [-1,1]:
            box(i*(a-.107),j*(b-.106),z*.506,.341,.34,z*.99,cream,.036)
            for k in range(3):box(i*(a-.111),j*(b-.111),.741+.302*k,.388,.388,.22,wall)
    for pos,rot,span in [((a,0,0),pi/2,b),((-a,0,0),-pi/2,b),((0,b,0),pi,a)]:
        at(pos,(0,0,rot))
        for j in [-1,1]:
            x=j*span*.49
            window(x,1.89,1.42 if span>3 else 1.1,1.54,trim,side=name=='house')
            if name=='house':window(x,4.738,1.463,1.49,trim)
        if name!='house':
            for k in range(3):box((k-1)*.265,-.069,3.656,.123,.17,.465,trim,.03)
    end()
    begin('Shopfront')
    at((0,-b,0))
    for s in [-1,1]:
        x=s*(a+.721)*.5
        window(x,1.65,a-1.39,1.968,trim,name if name!='house' else '',side=0)
        if name in ['house','florist']:flowers(x,-.404,.544,a-1.39)
        if name=='house':window(x,4.69,1.639,1.744,trim)
    if name=='house':
        box(0,-.441,3.366,4,.985,.21,trim,.048)
        box(0,-.908,4.114,4,.143,.129,cream,.047)
        for j in range(-7,8):box(j*.274,-.902,3.744,.066,.069,.683,cream)
        window(0,4.668,1.203,2.343,trim,side=0)
    if name=='market':
        box(0,-.444,2.998,2*a+.364,1.013,.451,teal,.038)
        box(0,-.956,3.077,2*a+.378,.048,.127,gold)
        for j in [-1,1]:box(j*(a-.085),-.854,1.44,.176,.184,2.88,teal,.04)
    elif name=='post':
        for s in [-1,1]:
            for x in [1,a-.232]:
                cyl(x*s,-.418,1.578,.149,3.151,cream,12)
                box(x*s,-.418,.231,.441,.441,.455,trim,.028)
                box(x*s,-.418,2.973,.407,.405,.283,cream,.04)
        box(0,-.377,3.132,2*a+.155,.93,.184,trim,.035)
    elif name=='house':awning(0,2.925,2.34,c)
    else:awning(0,2.953,2*a+.323,c if name=='cafe' else teal)
    end()
    begin('Door')
    at((0,-b,0))
    box(0,-.142,1.308,1.55,.284,2.616,cream,.041)
    box(0,-.263,1.247,1.282,.152,2.493,trim,.037)
    box(0,-.353,1.667,1.015,.066,1.262,sky,.032)
    for i in [-1,1]:
        box(.255*i,-.36,.544,.422,.041,.674,wood if name=='cafe' else c,.019)
    box(0,-.394,1.66,.061,.063,1.301,cream)
    box(0,-.394,1.76,1.042,.059,.065,cream)
    ball(.473,-.449,1,.087,.085,.085,gold)
    box(0,-.473,.058,1.84,.661,.116,'d9b99a',.044)
    end()
    begin('Sign')
    at((0,-b,0))
    if name!='house':
        box(0,-.165,3.681,4.108,.289,.856,trim,.122)
        box(0,-.316,3.681,3.977,.061,.732,cream,.029)
        letters(label,0,-.365,3.69,.564 if name!='post' else .7,trim)
        for s in [-1,1]:disc(s*1.841,-.357,3.683,.066,.042,gold)
    else:
        box(.994,-.149,2.13,.496,.138,.324,trim,.035)
        letters('08',.994,-.23,2.13,.256,cream)
    if name in ['cafe','florist']:
        x=-a+.364
        rod((x,0,3.88),(x,-1.446,3.88),.046,trim)
        rod((x,-1.378,3.88),(x,-1.378,3.393),.036,trim)
        disc(x,-1.38,3.119,.537,.149,trim,24)
        disc(x,-1.464,3.119,.47,.033,c,24)
        if name=='cafe':
            disc(x+.191,-1.49,3.144,.109,.061,cream)
            disc(x+.191,-1.525,3.144,.059,.024,c)
            cyl(x,-1.501,3.113,.135,.254,cream,14,.209)
            box(x,-1.532,2.952,.572,.115,.055,cream,.024)
            for t in [-.082,.049]:path([(x+t,-1.541,3.275),(x+t-.046,-1.55,3.336),(x+t,-1.55,3.396)],.019,cream)
        else:
            for j in range(6):disc(x+.22*cos(j*pi/3),-1.506,3.119+.22*sin(j*pi/3),.146,.049,white)
            disc(x,-1.551,3.119,.158,.065,gold)
    end()
    begin('Roof')
    if name=='market':
        box(0,0,z,w,d,.31,teal,.091)
        box(0,0,z+.14,w-.52,d-.52,.177,'8aa7a8')
        for j in [-1,1]:
            box(0,j*(d/2-.105),z+.231,w,.211,.26,mint)
            box(j*(w/2-.109),0,z+.231,.216,d,.26,mint)
            box(2.78,j*1.245,z+.571,1.613,1.656,.711,cream,.08)
            cyl(2.78,j*1.245,z+.951,.619,.105,dark,20)
            for k in range(-2,3):box(2.78+k*.181,j*1.245,z+1.012,.047,.938,.029,cream)
        for j in range(4):
            box(-1.755,j*1.186-1.783,z+.407,4.095,1.127,.123,dark,.045,(.14,0,0))
            for k in range(5):box(-3.391+k*.819,j*1.186-1.783,z+.471,.774,1.022,.035,glass,0,(.14,0,0))
    else:
        hip(w,d,z,1.563,c,trim)
        h=z+1.563
        if name=='post':
            box(0,-1.582,h+.204,2.027,2.026,2.861,cream,.068)
            for j in range(4):
                t=j*pi/2
                at((1.031*sin(t),-1.582-1.031*cos(t),h+.6),(0,0,t))
                disc(0,0,0,.781,.148,trim,24)
                disc(0,-.089,0,.661,.053,white,24)
                for k in range(12):disc(.532*cos(k*pi/6),-.127,.532*sin(k*pi/6),.036,.023,trim,8)
                rod((0,-.149,0),(.306,-.149,.287),.042,trim)
                rod((0,-.149,0),(-.218,-.149,.122),.05,trim)
                disc(0,-.19,0,.078,.058,red)
            at((0,-1.582,h+1.604))
            box(0,0,0,2.398,2.398,.231,trim,.051)
            cyl(0,0,.658,1.645,1.28,trim,4,.038,(0,0,pi/4))
            ball(0,0,1.378,.14,.14,.153,gold)
        elif name=='florist':
            box(0,0,h+.062,4.23,2.052,.212,teal)
            for s in [-1,1]:
                R=(-s*.5,0,0)
                box(0,s*.502,h+.438,4.208,1.181,.132,sky,.03,R)
                for j in range(-3,4):box(.69*j,s*.502,h+.508,.057,1.204,.054,cream,0,R)
            box(0,0,h+.793,4.272,.142,.108,cream)
        else:
            box(2.124,1.332,h-.088,.763,.831,2.006,wall,.052)
            box(2.124,1.332,h+.889,.945,.993,.193,trim,.039)
            box(2.124,1.332,h+1.003,.676,.694,.068,brown)
            for x in ([-1.773,1.773] if name=='house' else [0]):
                box(x,-2.817,h-.414,1.66,1.12,1.201,wall,.064)
                box(x,-2.817,h+.202,1.916,1.387,.191,c,.072)
                disc(x,-3.396,h-.386,.448,.117,trim,20)
                disc(x,-3.47,h-.386,.341,.059,sky,20)
                for k in [0,pi/2]:box(x,-3.524,h-.386,.054,.066,.706,cream,0,(0,k,0))
    end()
def build():
    reset()
    for i,name in enumerate(spec):
        col=group(name)
        build_one(name)
        export('buildings',name)
        for ob in col.objects:ob.location=((i%3-1)*12,(-.5+i//3)*12,0)
    save('buildings',23)
