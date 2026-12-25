"""Die-link network: every die a dot (or a photo of one of its coins), a line for every pair of dies found together.

Only the lines carry meaning; where a die sits on the page is chosen for legibility. Each chain (dies joined directly
or through other dies) is laid out by stress majorization on its graph distances, then dies that would touch are
pushed apart. Pairs that link to nothing else are set out in rows at the bottom."""
from collections import defaultdict
from pathlib import Path
import math,base64,io
from xml.sax.saxutils import escape as _x
import numpy as np
from . import sequence,review,naming

GAP=1.0            # smallest distance between two dies (a photo is .8 wide)
OBV,REV=(46,158,99),(232,93,70)

def build(result):
    """[chain], largest first; a chain = dict(nodes=['o12','r5',…], edges=[(o node, r node, coins)])."""
    p=sequence.links(result);out=[]
    for obs,revs in sequence.chains(p):
        s=set(obs);e=[(f'o{o}',f'r{r}',v) for (o,r),v in sorted(p.items()) if o in s]
        out.append(dict(nodes=[f'o{o}' for o in obs]+[f'r{r}' for r in revs],edges=e))
    return out

def _distances(n,adj):
    """Steps between every two dies, worked out for all of them at once."""
    A=np.zeros((n,n),np.float32)
    for u in range(n):A[u,adj[u]]=1
    D=np.full((n,n),np.inf);np.fill_diagonal(D,0);F=np.eye(n,dtype=np.float32);k=0
    while F.any():
        k+=1;F=((F@A)>0)&(D==np.inf);D[F]=k;F=F.astype(np.float32)
    return D

def _segments(X,e,i,j):
    """Vectors from line e[j] to die i, their lengths, and the line's own direction turned by 90 degrees."""
    A,B=X[e[j,0]],X[e[j,1]];ab=B-A;t=np.clip(((X[i]-A)*ab).sum(-1)/np.maximum((ab**2).sum(-1),1e-9),0,1);v=X[i]-(A+t[:,None]*ab)
    return v,np.hypot(v[:,0],v[:,1]),np.stack([-ab[:,1],ab[:,0]],-1)/np.maximum(np.hypot(ab[:,0],ab[:,1]),1e-9)[:,None]

def spread(X,gap=GAP,steps=400,fixed=None,edges=None,clear=.42):
    """Push apart dies closer than `gap`, a little at a time; with `edges`, also push a die off a line that is not its
    own (it would look linked to dies it was never found with)."""
    X=X.copy();n=len(X);e=np.asarray(edges) if edges is not None and len(edges) else None
    for k in range(steps):
        d=X[:,None]-X[None];L=np.hypot(d[...,0],d[...,1]);np.fill_diagonal(L,1e9);i,j=np.where(L<gap);move=np.zeros_like(X);hit=np.zeros(n);worst=0.
        if len(i):
            over=gap-L[i,j];worst=over.max()/gap;np.add.at(move,i,(over/np.maximum(L[i,j],1e-6)*.5)[:,None]*d[i,j]);np.add.at(hit,i,1);move/=np.maximum(1,hit**.5)[:,None]
        if e is not None:
            if k%10==0:                     # which dies are near which lines: only these are followed for the next steps
                ii,jj=[],[]
                for m in range(0,len(e),64):
                    q=np.arange(m,min(len(e),m+64));I=np.repeat(np.arange(n),len(q));J=np.tile(q,n);_,r,_=_segments(X,e,I,J);z=(r<clear*2.5)&(e[J,0]!=I)&(e[J,1]!=I);ii.append(I[z]);jj.append(J[z])
                ii,jj=np.concatenate(ii),np.concatenate(jj)
            v,r,side=_segments(X,e,ii,jj);z=r<clear
            if z.any():
                near=clear-r[z];worst=max(worst,near.max()/clear);u=np.where((r[z]<.02)[:,None],side[z],v[z]/np.maximum(r[z],1e-6)[:,None]);m2=np.zeros_like(X);h2=np.zeros(n);np.add.at(m2,ii[z],near[:,None]*u*.7);np.add.at(h2,ii[z],1);move+=m2/np.maximum(1,h2**.5)[:,None]
        if worst<.03:break
        if fixed is not None:move[fixed]=0
        X+=move
    return X

def layout(chain,seed=0):
    """{node: (x, y)} for one chain, its middle at 0,0. The same chain always gives the same picture."""
    N=chain['nodes'];n=len(N);ix={v:i for i,v in enumerate(N)};adj=[[] for _ in N]
    for o,r,_ in chain['edges']:adj[ix[o]].append(ix[r]);adj[ix[r]].append(ix[o])
    if n==2:return {N[0]:(-.75,0.),N[1]:(.75,0.)}
    D=_distances(n,adj)
    # dies with many partners need room around them: every step away from them is longer
    room=np.array([max(1.5,.24*len(a)**.85) for a in adj]);W=np.zeros((n,n));L=np.zeros((n,n))
    for i in range(n):
        for j in adj[i]:L[i,j]=(room[i]+room[j])*.62 if min(len(adj[i]),len(adj[j]))>1 else max(room[i],room[j])
    T=np.full((n,n),np.inf);np.fill_diagonal(T,0)          # length along the shortest path, by number of steps
    ab=np.array(sorted((u,v) for v in range(n) for u in adj[v]));u,v=ab[:,0],ab[:,1];first=np.flatnonzero(np.r_[True,u[1:]!=u[:-1]])
    for k in range(int(D.max())):
        q=np.where((D[:,v]==k)&(D[:,u]==k+1),T[:,v]+L[v,u],np.inf);T[:,u[first]]=np.minimum(T[:,u[first]],np.minimum.reduceat(q,first,axis=1))
    w=1/np.maximum(T,1e-9)**2;np.fill_diagonal(w,0)
    # start: classical scaling; tiny noise separates dies with the same partners
    J=np.eye(n)-1/n;val,vec=np.linalg.eigh(-.5*J@(T**2)@J);X=vec[:,-2:][:,::-1]*np.sqrt(np.maximum(val[-2:][::-1],1e-6));X=X+np.random.default_rng(seed).normal(0,.05*max(1,np.median(T)*.2),X.shape)
    V=-w.copy();np.fill_diagonal(V,w.sum(1));inv=np.linalg.pinv(V)
    old=None
    for k in range(300):
        d=X[:,None]-X[None];dist=np.hypot(d[...,0],d[...,1]);np.fill_diagonal(dist,1);B=-w*T/np.maximum(dist,1e-6);np.fill_diagonal(B,0);np.fill_diagonal(B,-B.sum(1));Y=inv@(B@X)
        s=np.abs(Y-X).max();X=Y
        if s<.004:break
    E=[(ix[o],ix[r]) for o,r,_ in chain['edges']];X=spread(X);X=spread(X,edges=E,steps=400 if n<200 else 120);X-=X.mean(0)
    # longest side across the page
    u,s,vt=np.linalg.svd(X,full_matrices=False);X=X@vt.T;X-=(X.max(0)+X.min(0))/2
    return {v:(float(X[i,0]),float(X[i,1])) for i,v in enumerate(N)}

def stored(result,chain):
    """The user's own arrangement of this chain (new dies set next to their partners), or None."""
    pos=result.get('network',{}).get('pos',{});have={v:tuple(pos[v]) for v in chain['nodes'] if v in pos}
    if len(have)<max(2,.6*len(chain['nodes'])):return None
    nb=defaultdict(list)
    for o,r,_ in chain['edges']:nb[o].append(r);nb[r].append(o)
    miss=[v for v in chain['nodes'] if v not in have]
    for v in miss:
        q=[have[u] for u in nb[v] if u in have];x,y=np.mean(q,0) if q else (0,0);a=2.4*len(have);have[v]=(float(x+1.3*math.cos(a)),float(y+1.3*math.sin(a)))
    if miss:
        N=chain['nodes'];X=spread(np.array([have[v] for v in N],float),fixed=np.array([v not in miss for v in N]));have={v:(float(x),float(y)) for v,(x,y) in zip(N,X)}
    return have

def keep(result,chain,pos):
    result.setdefault('network',{}).setdefault('pos',{}).update({v:[round(pos[v][0],3),round(pos[v][1],3)] for v in chain['nodes']})
def forget(result,chain):
    p=result.get('network',{}).get('pos',{})
    for v in chain['nodes']:p.pop(v,None)

def pack(chains,places,aspect=1.5):
    """Chains side by side in rows, largest first; two-die pairs in a tidy block below. -> [(dx, dy)] per chain."""
    box=[]
    for c,P in zip(chains,places):
        a=np.array([P[v] for v in c['nodes']]);box.append((a.min(0)-.9,a.max(0)+[.9,1.15]))
    size=[b-a for a,b in box];big=[k for k,c in enumerate(chains) if len(c['nodes'])>2];small=[k for k,c in enumerate(chains) if len(c['nodes'])==2]
    W=max([s[0] for s in size]+[math.sqrt(sum(s[0]*s[1] for s in size)*aspect)]);off=[None]*len(chains);y=0
    for group in (big,small):
        x=h=0
        for k in group:
            w,hh=size[k]
            if x and x+w>W:x=0;y+=h+.3;h=0
            off[k]=(x-box[k][0][0],y-box[k][0][1]);x+=w+.3;h=max(h,hh)
        if group:y+=h+.8
    return off

# ---------------------------------------------------------------- names, sizes, the coin that stands for a die
def names(result,tag=naming.tag):
    """{'o3': 'Ob 12', 'r7': 'Re 5', ...}; numbers() gives the same without the letters."""
    out={}
    for s,k in (('obv','o'),('rev','r')):
        d=result['sides'].get(s)
        if d:
            for i,l in zip(d['coins'],d['labels']):out.setdefault(f'{k}{int(l)}',tag(s,result['coins'][i].get('obverse' if s=='obv' else 'reverse') or '…'))
    return out
def numbers(result):return names(result,lambda s,n:str(n))

def counts(chains):
    n=defaultdict(int)
    for c in chains:
        for o,r,v in c['edges']:n[o]+=v;n[r]+=v
    return n

def examples(result):
    """{node: [coin index, best first]}: the starred best example, then the coins that match the rest of the die best."""
    out={}
    for s,k in (('obv','o'),('rev','r')):
        d=result['sides'].get(s)
        if not d:continue
        S=np.asarray(d['scores']);best=set(d.get('best',[]))
        for l,ks in review.groups(result,s).items():
            m=S[np.ix_(ks,ks)].astype(float);np.fill_diagonal(m,0);v=m.sum(1)
            out[f'{k}{int(l)}']=[d['coins'][ks[j]] for j in sorted(range(len(ks)),key=lambda j:(result['coins'][d['coins'][ks[j]]]['id'] not in best,-v[j]))]
    return out

def face(img,mask,size=360):
    """The coin alone on a clear background, square."""
    import cv2;from PIL import Image
    m=(mask>0).astype(np.uint8);ys,xs=np.where(m)
    if len(xs)<50:m[:]=1;ys,xs=np.where(m)
    x0,x1,y0,y1=xs.min(),xs.max()+1,ys.min(),ys.max()+1;a=np.dstack([cv2.cvtColor(img,cv2.COLOR_BGR2RGB),cv2.GaussianBlur(m*255,(0,0),1.2)])[y0:y1,x0:x1];h,w=a.shape[:2];q=max(h,w);sq=np.zeros((q,q,4),np.uint8);sq[(q-h)//2:(q-h)//2+h,(q-w)//2:(q-w)//2+w]=a
    return Image.fromarray(sq).resize((size,size),Image.LANCZOS)

def radius(node,n,photos):
    return .4 if photos else min(.36,.13+.045*math.sqrt(n.get(node,1)))
def width(v):return .035+.022*min(v,8)

# ---------------------------------------------------------------- pictures to keep
def _font(px,bold=False):
    from PIL import ImageFont
    for f,i in (('/System/Library/Fonts/Helvetica.ttc',1 if bold else 0),('arialbd.ttf' if bold else 'arial.ttf',0),('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf',0)):
        try:return ImageFont.truetype(f,max(6,int(px)),index=i)
        except OSError:pass
    return ImageFont.load_default(max(6,int(px)))

def scene(chains,places,result):
    """Everything to draw, in one coordinate system starting at 0,0."""
    off=pack(chains,places) if len(chains)>1 else [(0,0)];P={v:(places[k][v][0]+off[k][0],places[k][v][1]+off[k][1]) for k,c in enumerate(chains) for v in c['nodes']}
    a=np.array(list(P.values()));lo=a.min(0)-1.;hi=a.max(0)+[1.,1.2];P={v:(x-lo[0],y-lo[1]) for v,(x,y) in P.items()}
    return dict(pos=P,edges=[e for c in chains for e in c['edges']],size=tuple(hi-lo),names=names(result),n=counts(chains))

def label(sc,v):
    return f"{sc['names'].get(v,v)} ({sc['n'][v]})" if sc['n'][v]>1 else sc['names'].get(v,v)

def png(sc,path,title='',faces=None,longest=None):
    from PIL import Image,ImageDraw
    W,H=sc['size'];u=min(200 if faces else 110,(longest or 12000)/max(W,H));u=max(u,16);top=int(u*.9) if title else 0;S=2 if u*max(W,H)<7000 else 1
    k=u*S;im=Image.new('RGB',(int(W*k),int(H*k)+top*S),'white');d=ImageDraw.Draw(im);Q=lambda v:(sc['pos'][v][0]*k,sc['pos'][v][1]*k+top*S)
    if title:d.text((.4*k,.25*k),title,font=_font(.42*k,True),fill=(30,40,50))
    for o,r,v in sc['edges']:d.line([Q(o),Q(r)],fill=(150,156,150),width=max(1,int(width(v)*k)))
    f=_font(.24*k)
    for v in sc['pos']:
        x,y=Q(v);R=radius(v,sc['n'],bool(faces))*k;c=OBV if v[0]=='o' else REV
        if faces and v in faces:
            d.ellipse((x-R,y-R,x+R,y+R),fill='white',outline=c,width=max(1,int(.035*k)));q=int(1.86*R);g=faces[v].resize((q,q),Image.LANCZOS);im.paste(g,(int(x-q/2),int(y-q/2)),g)
        else:d.ellipse((x-R,y-R,x+R,y+R),fill=c,outline='white',width=max(1,int(.02*k)))
        t=label(sc,v);w=d.textlength(t,font=f);d.text((x-w/2,y+R+.03*k),t,font=f,fill=(30,40,50),stroke_width=max(1,int(.03*k)),stroke_fill='white')
    if S>1:im=im.resize((im.width//S,im.height//S),Image.LANCZOS)
    im.save(path,dpi=(300,300));return path

def svg(sc,path,title='',faces=None):
    u=100;W,H=sc['size'];top=80 if title else 0;Q=lambda v:(sc['pos'][v][0]*u,sc['pos'][v][1]*u+top);col=lambda v:'#%02x%02x%02x'%(OBV if v[0]=='o' else REV)
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{W*u:.0f}" height="{H*u+top:.0f}" viewBox="0 0 {W*u:.0f} {H*u+top:.0f}" font-family="Helvetica, Arial, sans-serif">','<rect width="100%" height="100%" fill="white"/>']
    if title:out.append(f'<text x="40" y="52" font-size="34" font-weight="bold" fill="#1f2a36">{_x(title)}</text>')
    for o,r,v in sc['edges']:
        (a,b),(c,d)=Q(o),Q(r);out.append(f'<line x1="{a:.1f}" y1="{b:.1f}" x2="{c:.1f}" y2="{d:.1f}" stroke="#969c96" stroke-width="{width(v)*u:.1f}"/>')
    for v in sc['pos']:
        x,y=Q(v);R=radius(v,sc['n'],bool(faces))*u
        if faces and v in faces:
            b=io.BytesIO();faces[v].resize((220,220)).save(b,'PNG');q=1.86*R
            out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{R:.1f}" fill="white" stroke="{col(v)}" stroke-width="3.5"/><image x="{x-q/2:.1f}" y="{y-q/2:.1f}" width="{q:.1f}" height="{q:.1f}" xlink:href="data:image/png;base64,{base64.b64encode(b.getvalue()).decode()}"/>')
        else:out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{R:.1f}" fill="{col(v)}" stroke="white" stroke-width="2"/>')
        out.append(f'<text x="{x:.1f}" y="{y+R+25:.1f}" font-size="24" text-anchor="middle" fill="#1f2a36" stroke="white" stroke-width="5" paint-order="stroke">{_x(label(sc,v))}</text>')
    out.append('</svg>');Path(path).write_text('\n'.join(out),encoding='utf-8');return path

def tight(sc):
    """The scene again with even margins, after dies were dragged past its edges."""
    a=np.array(list(sc['pos'].values()));lo=a.min(0)-1.;hi=a.max(0)+[1.,1.2]
    return dict(sc,pos={v:(x-lo[0],y-lo[1]) for v,(x,y) in sc['pos'].items()},size=tuple(hi-lo))
