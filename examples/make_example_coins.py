"""Makes the example coins: invented coins, drawn as relief and lit like photos, so that nobody's pictures are needed to try Die Study.
Run:  python examples/make_example_coins.py            -> examples/Example coins/coin 01.jpg ...  (obverse left, reverse right)
The true dies are written to examples/answers.csv."""
import csv,math,sys
from pathlib import Path
import cv2,numpy as np
from PIL import Image,ImageDraw,ImageFont
N=900                                                    # size of a die picture; the die's design fills a circle of radius .43 N
HERE=Path(__file__).resolve().parent
Y,X=np.mgrid[0:N,0:N].astype(np.float32);U=(X-N/2)/(N/2);V=(Y-N/2)/(N/2);RAD=np.hypot(U,V)

def dome(mask,width,height):
    """A drawn shape as rounded relief: rises from its edge over 'width' pixels."""
    d=cv2.distanceTransform((mask>127).astype(np.uint8),cv2.DIST_L2,5);t=np.clip(d/width,0,1);return height*np.sqrt(np.clip(1-(1-t)**2,0,1))
class Die:
    """One hand-cut die: the same subject every time, but no two alike."""
    def __init__(s,side,seed):
        s.r=np.random.default_rng(seed);s.h=np.zeros((N,N),np.float32);s.side=side;s.seed=seed;(s.obverse if side=='obv' else s.reverse)();s.finish()
    def j(s,k=1.):return float(s.r.normal(0,k))
    def p(s,x,y):return (int(round((x+1)*N/2*16)),int(round((y+1)*N/2*16)))
    def blank(s):return np.zeros((N,N),np.uint8)
    def add(s,mask,width,height,on_top=False):
        d=dome(mask,width,height);s.h=np.where(d>0,s.h+d,s.h) if on_top else np.maximum(s.h,d)
    def poly(s,pts,width,height,on_top=False):m=s.blank();cv2.fillPoly(m,[np.array([s.p(*q) for q in pts],np.int32)],255,cv2.LINE_AA,4);s.add(m,width,height,on_top)
    def line(s,pts,thick,height,on_top=False,width=None):m=s.blank();cv2.polylines(m,[np.array([s.p(*q) for q in pts],np.int32)],False,255,max(1,int(thick)),cv2.LINE_AA,4);s.add(m,width or thick/2,height,on_top)
    def ball(s,x,y,q,height,on_top=False,squash=1.,turn=0.):m=s.blank();cv2.ellipse(m,s.p(x,y),(int(q*N/2*16),int(q*squash*N/2*16)),math.degrees(turn),0,360,255,-1,cv2.LINE_AA,4);s.add(m,q*squash*N/2,height,on_top)
    def beads(s,n,rad,q):
        a0=s.r.random()*6.28
        for k in range(n):a=a0+2*math.pi*(k+s.j(.09))/n;s.ball((rad+s.j(.004))*math.cos(a),(rad+s.j(.004))*math.sin(a),q*(1+s.j(.1)),.55)
    def legend(s,text,a0,a1,rad,size):
        """Letters around the edge, each cut a little differently."""
        f=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial Bold.ttf' if Path('/System/Library/Fonts/Supplemental/Arial Bold.ttf').exists() else 'DejaVuSans-Bold.ttf',int(size))
        for k,c in enumerate(text):
            if c==' ':continue
            a=a0+(a1-a0)*k/max(1,len(text)-1)+s.j(.012);z=1+s.j(.06);im=Image.new('L',(160,160),0);ImageDraw.Draw(im).text((80,80),c,font=f,fill=255,anchor='mm')
            t=math.degrees(-a)-90+s.j(3.5);im=im.resize((int(160*z),int(160*z*(1+s.j(.05)))),Image.BICUBIC).rotate(t,Image.BICUBIC,expand=False);m=s.blank();q=np.array(im);r_=rad+s.j(.006)
            x,y=int((r_*math.cos(a)+1)*N/2-q.shape[1]/2),int((r_*math.sin(a)+1)*N/2-q.shape[0]/2);m[y:y+q.shape[0],x:x+q.shape[1]]=q;s.add(m,6,.6)
    def obverse(s):
        """A head to the right with a ribbon in the hair."""
        s.beads(int(s.r.integers(58,72)),.84,.021);s.legend('EXAMPLE',2.62+s.j(.03),3.95+s.j(.03),.70,74);s.legend('COIN',5.35+s.j(.03),6.15+s.j(.03),.70,74)
        face=[(-.05,-.40),(.10,-.40),(.19,-.33),(.215,-.24),(.215,-.17),(.235,-.12),(.30,-.02),(.285,.015),(.225,.025),(.245,.065),(.222,.095),(.24,.13),(.21,.165),(.225,.215),(.18,.265),(.09,.27),(.06,.33),(.10,.44),(.22,.52),(.02,.60),(-.22,.57),(-.33,.48),(-.24,.38),(-.20,.22),(-.27,.02),(-.24,-.22)]
        k=1.06+s.j(.025);ox,oy=s.j(.015),-.02+s.j(.015);F=lambda x,y:(ox+k*x,oy+k*y);j=lambda x,y,a=.006:F(x+s.j(a),y+s.j(a))
        s.poly([j(*q) for q in face],46,1.05);s.ball(*F(.05,.10),.13,.18,True);s.ball(*F(.17,.215),.05,.12,True)
        s.line([j(.10,-.115),j(.15,-.14),j(.205,-.125)],9,.30,True);s.ball(*j(.158,-.075),.026,.32,True);s.line([j(.105,-.075),j(.155,-.105),j(.205,-.075)],5,.22,True);s.line([j(.11,-.065),j(.16,-.05),j(.20,-.065)],4,.18,True)
        s.line([j(.19,.10),j(.235,.10)],4,-.25,True);s.ball(*j(.235,.005),.026,.12,True);s.ball(*F(-.075,-.02),.05,.36,True,1.5,s.j(.1));s.ball(*F(-.07,-.02),.024,-.22,True,1.6)
        for q in range(int(s.r.integers(17,22))):                                                     # locks of hair above and behind the ribbon
            a=-2.95+q*.155+s.j(.05);x,y=-.03+.23*math.cos(a),-.21+.21*math.sin(a);b=a+1.35+s.j(.35);L=.075+s.j(.012)
            s.line([F(x+L*t*math.cos(b+1.5*t),y+L*t*math.sin(b+1.5*t)) for t in np.linspace(-.9,1.1,9)],13+s.j(1.2),.42,True,7)
        for q in range(int(s.r.integers(12,16))):
            x=-.25+.27*s.r.random();y=-.31+.27*s.r.random();b=s.r.random()*6.28
            if x>.02 and y>-.2:continue
            s.line([F(x+.055*t*math.cos(b+1.7*t),y+.055*t*math.sin(b+1.7*t)) for t in np.linspace(-1,1,9)],11,.36,True,6)
        for q in range(7):y=.06+q*.055;s.line([j(-.24,y),j(-.17,y+.035),j(-.13,y+.02+.03*(q%2))],11,.4,True,6)
        s.line([j(.205,-.225),j(.05,-.215),j(-.14,-.16),j(-.27,-.09)],15,.55,True,8);s.line([j(-.27,-.09),j(-.38,.0),j(-.36,.13),j(-.43,.22)],11,.5);s.line([j(-.27,-.08),j(-.32,.04),j(-.29,.16),j(-.34,.27)],11,.5)
        for q in range(5):s.line([j(-.26+q*.075,.50+.012*q),j(-.15+q*.075,.575)],7,.26,True)
        s.ball(-.47+s.j(.02),.36+s.j(.02),.035,.5)
    def reverse(s):
        """An ear of wheat with a leaf."""
        s.beads(int(s.r.integers(56,70)),.84,.021);b=s.j(.035);S=lambda t:(b*math.sin(3*t)+.01,.62-1.17*t)
        s.line([S(t) for t in np.linspace(0,.95,20)],13,.6)
        n=int(s.r.integers(8,11))
        for q in range(n):
            t=.40+.50*q/(n-1);x,y=S(t);z=.105*(1-.38*q/n)
            for e in (-1,1):
                a=-math.pi/2+e*(.50+s.j(.05));gx,gy=x+e*(.078+s.j(.004))*(1-.3*q/n),y-.015+s.j(.005);s.ball(gx,gy,z,.95,False,.44+s.j(.02),a);s.line([(gx-.6*z*math.cos(a),gy-.6*z*math.sin(a)),(gx+.75*z*math.cos(a),gy+.75*z*math.sin(a))],4,-.2,True)
                L=.23+s.j(.02);aa=-math.pi/2+e*(.36+s.j(.04));s.line([(gx+z*.8*math.cos(a),gy+z*.8*math.sin(a)),(gx+z*.8*math.cos(a)+L*math.cos(aa),gy+z*.8*math.sin(a)+L*math.sin(aa))],4.5,.36)
        s.ball(*S(.95),.06,.95,False,.5,-math.pi/2)
        e=1 if s.r.random()<.72 else -1;x,y=S(.16+s.j(.02));c=[(x,y),(x+e*.16,y-.12+s.j(.015)),(x+e*(.33+s.j(.02)),y-.155),(x+e*(.45+s.j(.02)),y-.06+s.j(.02))];s.poly(c+[(x+e*.32,y-.085),(x+e*.16,y-.045)],14,.7)
        s.line([(x+e*.05,y-.02),(x+e*.2,y-.085),(x+e*.36,y-.115)],4,.22,True)
        w='SAMPLE' if e>0 else 'SAMPLE';s.legend(w,2.62+s.j(.03),3.72+s.j(.03),.66,78);s.legend('CITY',5.62+s.j(.03),6.42+s.j(.03),.66,78)
        k=int(s.r.integers(0,3));mx,my=-e*(.36+s.j(.02)),.36+s.j(.02)                                  # a small control mark: dots, star or crescent
        if k==0:[s.ball(mx+.052*math.cos(q*2.09),my+.052*math.sin(q*2.09),.026,.6) for q in range(3)]
        elif k==1:[s.line([(mx-.07*math.cos(q*1.047),my-.07*math.sin(q*1.047)),(mx+.07*math.cos(q*1.047),my+.07*math.sin(q*1.047))],6,.55) for q in range(3)]
        else:s.line([(mx+.065*math.cos(t),my+.065*math.sin(t)) for t in np.linspace(.4,3.6,10)],9,.6)
    def finish(s):
        """The hand of the engraver: everything a little out of true, tool marks and a surface of its own."""
        g=lambda sig,amp:amp*(lambda z:z/z.std())(cv2.GaussianBlur(s.r.standard_normal((N//6,N//6)).astype(np.float32),(0,0),sig/6))
        dx,dy=(cv2.resize(g(95,8.5),(N,N),interpolation=cv2.INTER_CUBIC) for _ in range(2));s.h=cv2.remap(s.h,X+dx,Y+dy,cv2.INTER_CUBIC)
        fine=cv2.GaussianBlur(s.r.standard_normal((N,N)).astype(np.float32),(0,0),2.6);fine/=fine.std();s.h+=.022*fine
        for _ in range(26):                                                                            # polishing lines and nicks in the die stand up on the coin
            a,x,y,L=s.r.random()*6.28,s.r.uniform(-.8,.8),s.r.uniform(-.8,.8),s.r.uniform(.03,.13);s.line([(x,y),(x+L*math.cos(a),y+L*math.sin(a))],2,s.r.uniform(.06,.17),True,2)
        for _ in range(12):s.ball(s.r.uniform(-.75,.75),s.r.uniform(-.75,.75),s.r.uniform(.006,.013),s.r.uniform(.1,.25),True)

def crack(die,stage):
    """A die crack from the edge into the design, longer in the second stage."""
    d=Die(die.side,die.seed);r=np.random.default_rng(5);a=-.35;pts=[(.86*math.cos(a),.86*math.sin(a))]
    for k in range(9 if stage>1 else 5):x,y=pts[-1];pts.append((x-.065+r.normal(0,.008),y+.045+r.normal(0,.02)))
    d.line(pts,7 if stage>1 else 5,.75,True,4);return d
def recut(die):
    """The same die cut again: ribbon, brow and hair deepened, new locks, a second dot in the field."""
    d=Die(die.side,die.seed);r=np.random.default_rng(77)
    d.line([(.21,-.27),(.05,-.265),(-.16,-.205),(-.31,-.125)],10,.65,True,6)
    for q in range(11):
        a=-2.9+q*.25;x,y=-.03+.30*math.cos(a),-.24+.27*math.sin(a);b=a+1.0;d.line([(x+.085*t*math.cos(b+1.3*t),y+.085*t*math.sin(b+1.3*t)) for t in np.linspace(-1,1,9)],12,.62,True,7)
    for q in range(5):d.line([(-.30,.10+q*.075),(-.21,.14+q*.075),(-.15,.115+q*.075)],12,.6,True,7)
    d.ball(-.47,.24,.04,.62);d.line([(.09,-.155),(.17,-.18),(.245,-.155)],10,.5,True,6);return d

def strike(die,rng,wear,tone,light):
    """One side of a coin as a picture (RGB on white)."""
    M=640;h=die.h.copy();soft=cv2.GaussianBlur(h,(0,0),1.2+4.5*wear);h=h*(1-min(1,1.3*wear))+soft*min(1,1.3*wear);top=np.percentile(h,97)*(1-.33*wear);h=np.where(h>top,top+(h-top)*.35,h)
    weak=np.clip(1-.75*rng.random()*np.clip((U*math.cos(q:=rng.random()*6.28)+V*math.sin(q))-.25,0,1)*1.6,0,1);h=h*weak
    turn=rng.normal(0,9);sc=(M*.5*.94)/(N*.5*.9);ox,oy=rng.normal(0,13),rng.normal(0,13);A=cv2.getRotationMatrix2D((N/2,N/2),turn,sc);A[0,2]+=M/2-N/2+ox;A[1,2]+=M/2-N/2+oy;h=cv2.warpAffine(h,A,(M,M),flags=cv2.INTER_CUBIC)
    y,x=np.mgrid[0:M,0:M].astype(np.float32);x=(x-M/2)/(M/2);y=(y-M/2)/(M/2);r=np.hypot(x,y);t=np.arctan2(y,x);f=rng.random(4)*6.28
    edge=.905+.022*np.sin(2*t+f[0])+.016*np.sin(3*t+f[1])+.009*np.sin(5*t+f[2])+.006*np.sin(9*t+f[3]);inside=np.clip((edge-r)*M/2/1.6,0,1);rim=np.clip((edge-r)/.06,0,1);h=h*np.clip((edge-r)/.03,0,1)+1.5*np.sqrt(np.clip(1-(1-rim)**2,0,1))
    n=lambda s_:(lambda z:z/z.std())(cv2.GaussianBlur(rng.standard_normal((M,M)).astype(np.float32),(0,0),s_));h=h+.016*n(1.4)+.05*n(9)
    for _ in range(int(rng.integers(3,9))):                                                            # scratches and knocks of this coin alone
        a,px,py,L=rng.random()*6.28,rng.uniform(80,M-80),rng.uniform(80,M-80),rng.uniform(15,80);m=np.zeros((M,M),np.uint8);cv2.line(m,(int(px),int(py)),(int(px+L*math.cos(a)),int(py+L*math.sin(a))),255,1,cv2.LINE_AA);h-=.16*cv2.GaussianBlur(m.astype(np.float32)/255,(0,0),.8)
    gy,gx=np.gradient(h*13);nz=1/np.sqrt(1+gx**2+gy**2);lx,ly=math.cos(light)*.62,math.sin(light)*.62;lam=np.clip((-gx*lx-gy*ly)*nz+.78*nz,0,1.4);spec=np.clip((-gx*lx*.75-gy*ly*.75)*nz+.8*nz,0,1)**14
    low=np.clip((cv2.GaussianBlur(h,(0,0),9)-h)*1.5,0,1)                                              # toning gathers in the hollows
    v=20+178*lam+78*spec;base=np.stack([v*c for c in tone],-1);base=base*(1-.72*low[...,None])+np.array([44,36,28])*.45*low[...,None];base*=(1+.055*n(38))[...,None];base+=rng.normal(0,1.6,(M,M,1))
    return np.clip(base*inside[...,None]+250*(1-inside[...,None]),0,255).astype(np.uint8)

TONES=[(1.,.985,.95),(.98,.94,.85),(.95,.94,.92),(1.,.95,.83),(.90,.88,.86),(.97,.97,.99)]
def coins():
    """(obverse die, state, reverse die) for every coin. Shared reverse dies link the obverse dies into a chain; F stands alone."""
    L=[('A',0,1)]*2+[('A',0,2)]*2+[('A',1,2)]*2+[('A',1,3)]*3+[('A',2,3)]*2+[('A',2,4)]*3                # A: a crack begins and grows
    L+=[('B',0,4)]*2+[('B',0,5)]*3+[('B',0,6)]*2+[('B',1,6)]*2+[('B',1,7)]*4                            # B: re-engraved
    L+=[('C',0,7)]*2+[('C',0,8)]*3+[('D',0,8)]*2+[('D',0,9)]*3+[('D',0,10)]+[('E',0,10)]*2+[('E',0,11)]*2+[('F',0,12)]*3+[('G',0,13)]
    return L
def make(out):
    out.mkdir(parents=True,exist_ok=True);seed={'A':11,'B':12,'C':13,'D':14,'E':15,'F':16,'G':17};D={k:Die('obv',v) for k,v in seed.items()};O={(k,0):d for k,d in D.items()};O['A',1]=crack(D['A'],1);O['A',2]=crack(D['A'],2);O['B',1]=recut(D['B'])
    R={k:Die('rev',100+k) for k in range(1,14)};rng=np.random.default_rng(2026);L=coins();rng.shuffle(L);rows=[]
    for i,(o,st,r) in enumerate(L,1):
        o,st,r=str(o),int(st),int(r);wear=float(np.clip(rng.beta(1.6,4.2),.02,.6));tone=TONES[int(rng.integers(len(TONES)))];light=-2.3+rng.normal(0,.28)
        im=np.concatenate([strike(O[o,st],rng,wear,tone,light),np.full((640,36,3),250,np.uint8),strike(R[r],rng,wear,tone,light)],1);Image.fromarray(im).save(out/f'coin {i:02d}.jpg',quality=88);rows.append((f'coin {i:02d}',o,st+1,r))
    with open(HERE/'answers.csv','w',newline='') as f:w=csv.writer(f);w.writerow(['coin','obverse_die','state_of_obverse_die','reverse_die']);w.writerows(rows)
    return len(rows)
if __name__=='__main__':print(make(Path(sys.argv[1]) if len(sys.argv)>1 else HERE/'Example coins'),'coins')
