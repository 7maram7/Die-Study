"""Die states: in what order were an obverse die's coins struck?

Method (worked out on verified dies of silver coins):
1. Every coin of the die is warped onto one reference coin (the one that matches the rest best).
2. At ~3,800 small spots, the local relief of all coins is compared; each spot gives one number per coin
   (its main way of differing from the die's average look).
3. Photo lighting, contrast and sharpness are removed from those numbers (they can fake a signal).
4. The clock: coins struck with the same reverse die were made at about the same time, so a real change in
   the obverse must follow the reverse dies. Spots where it does are kept; the best 12 make the timeline.
5. Honesty check: the timeline is rebuilt from half of the coins and tested on the other half.
The user can then place reverse dies by hand; those placements are kept as fixed rules."""
from pathlib import Path
import hashlib,heapq,os,threading
import numpy as np,cv2
from . import study,match,features

MIN_COINS=40;MIN_REV=4          # need this many coins, and reverse dies with 3+ coins, for a timeline
SPOT_R=40                       # half-size of a close-up, in the 800 px coin frame

# ------------------------------------------------------------------ which coins
def members(result,label):
    d=result['sides']['obv'];return [d['coins'][k] for k,l in enumerate(d['labels']) if l==label]

def reverse_of(result):
    """coin index -> reverse die label (or None)."""
    d=result['sides'].get('rev');out={}
    if d:
        for i,l in zip(d['coins'],d['labels']):out[i]=int(l)
    return out

def eligible(result,label):
    idx=members(result,label);rv=reverse_of(result)
    cnt={}
    for i in idx:
        if rv.get(i) is not None:cnt[rv[i]]=cnt.get(rv[i],0)+1
    big=sum(1 for v in cnt.values() if v>=3)
    if len(idx)<MIN_COINS:return False,'too few coins'
    if big<MIN_REV:return False,'too few reverse dies'
    return True,''

# ------------------------------------------------------------------ aligned stack (cached on disk)
def _key(result,idx):
    h=hashlib.sha256('stack-2'.encode())
    for i in idx:
        c=result['coins'][i];src=c['source']['obv']
        try:st=Path(src).stat();h.update(f'{src}|{st.st_size}|{st.st_mtime_ns}|{c.get("swapped")}'.encode())
        except OSError:h.update(src.encode())
    return h.hexdigest()[:24]

def stack(result,label,progress=None,cancel=None):
    """All coins of an obverse die, grey, 800 px, warped onto a reference coin."""
    idx=members(result,label);p=features.cache_dir()/'stacks';p.mkdir(exist_ok=True);f=p/f'{_key(result,idx)}.npz'
    if f.exists():
        try:
            z=np.load(f);return dict(grey=z['grey'],mask=z['mask'],coins=[int(x) for x in z['coins']],ref=int(z['ref']) if 'ref' in z else None)
        except Exception:pass
    d=result['sides']['obv'];S=np.array(d['scores'],float);pos={i:k for k,i in enumerate(d['coins'])}
    ks=[pos[i] for i in idx];ref=idx[int(np.argmax(S[np.ix_(ks,ks)].sum(1)))]
    fa=match.to_device(study.feats(result,ref,'obv'));A=study.crop(result,ref,'obv')[0];H,W=A.shape[:2]
    grey=[];mask=[];kept=[]
    for n,i in enumerate(idx):
        if cancel and cancel():raise study.Cancelled()
        if progress:progress('Lining up coins',n+1,len(idx))
        try:
            img,m=study.crop(result,i,'obv')
            if i==ref:Mh=np.eye(3)
            else:
                pq=match.correspondences(match.to_device(study.feats(result,i,'obv')),fa);nn,M2,_=match.fit(*pq,'similarity',4.)       # rotation, size, shift only: a flat coin is never warped out of shape
                if M2 is None or nn<20:continue
                Mh=np.vstack([M2,[0,0,1]])
            grey.append(cv2.cvtColor(cv2.warpPerspective(img,Mh,(W,H),flags=cv2.INTER_CUBIC,borderValue=(255,255,255)),cv2.COLOR_BGR2GRAY))
            mask.append(cv2.warpPerspective(m,Mh,(W,H),flags=cv2.INTER_NEAREST)>0);kept.append(i)
        except Exception:continue
    out=dict(grey=np.array(grey),mask=np.array(mask),coins=kept,ref=ref)
    tmp=f.with_name(f'{f.stem}.{os.getpid()}-{threading.get_ident()}.tmp.npz');np.savez_compressed(tmp,**out);os.replace(tmp,f)
    return out

# ------------------------------------------------------------------ analysis
_CL=cv2.createCLAHE(2.0,(8,8))
def _energy(g):
    g=_CL.apply(g).astype(np.float32);bp=cv2.GaussianBlur(g,(0,0),1.2)-cv2.GaussianBlur(g,(0,0),6)
    return cv2.GaussianBlur(np.hypot(cv2.Sobel(bp,cv2.CV_32F,1,0),cv2.Sobel(bp,cv2.CV_32F,0,1)),(0,0),1.5)

def _eta2(v,g,minc=3):
    """Share of the spread explained by the reverse die."""
    u,inv=np.unique(g,return_inverse=True);cnt=np.bincount(inv);keep=cnt[inv]>=minc;v,inv=v[keep],inv[keep]
    if len(v)<10:return 0.
    mu=v.mean();tot=((v-mu)**2).sum()
    if tot<=0:return 0.
    s=np.bincount(inv,v);c=np.bincount(inv);m=c>0
    return float(((s[m]/c[m]-mu)**2*c[m]).sum()/tot)

def _photo(G,Mk,E_med):
    """Per photo: lighting direction, sharpness, contrast, brightness (to be removed from the evidence)."""
    n,H,W=G.shape;yy,xx=np.mgrid[:H,:W];disc=np.hypot(xx-W/2,yy-H/2)<H*.42
    def hp(x,s=8):x=x.astype(np.float32);return x-cv2.GaussianBlur(x,(0,0),s)
    P=[hp(_CL.apply(g)) for g in G];med=np.median(np.array(P),0);ms=cv2.GaussianBlur(np.median(G.astype(np.float32),0),(0,0),2)
    dx=hp(cv2.Sobel(ms,cv2.CV_32F,1,0));dy=hp(cv2.Sobel(ms,cv2.CV_32F,0,1));out=[]
    for i in range(n):
        m=disc&Mk[i];A=np.stack([dx[m],dy[m],med[m]],1);c,*_=np.linalg.lstsq(A,P[i][m],rcond=None)
        out.append((c[0],c[1],np.var(cv2.Laplacian(G[i].astype(np.float32),cv2.CV_32F)[m]),G[i][m].std(),G[i][m].mean()))
    F=np.array(out);return (F-F.mean(0))/(F.std(0)+1e-9)

def _pick(gain,ys,xs,n=12,apart=60):
    o=np.argsort(-gain);pick=[]
    for k in o:
        if all((ys[k]-ys[j])**2+(xs[k]-xs[j])**2>apart**2 for j in pick):pick.append(k)
        if len(pick)==n:break
    return pick

def _timeline(L,Lm,pick,use):
    Z=[]
    for k in pick:
        m=Lm[k]&use;v=np.full(L.shape[1],np.nan)
        if m.sum()>5:x=L[k][m];v[m]=(x-x.mean())/(x.std()+1e-9)
        Z.append(v)
    Z=np.array(Z)
    for a in range(1,len(Z)):
        ok=~np.isnan(Z[0])&~np.isnan(Z[a])
        if ok.sum()>5 and np.corrcoef(Z[0][ok],Z[a][ok])[0,1]<0:Z[a]*=-1
    with np.errstate(all='ignore'):return np.nanmean(Z,0)

def analyze(G,Mk,rev,progress=None,cancel=None):
    """G,Mk: aligned stack; rev: reverse die label per coin (None allowed). Returns a JSON-able dict."""
    n,H,W=G.shape;rev=np.array([str(r) if r is not None else f'none{i}' for i,r in enumerate(rev)])
    say=progress or (lambda *a:None)
    E=np.array([_energy(g) for g in G]);er=np.ones((41,41),np.uint8)
    V=np.array([cv2.erode(m.astype(np.uint8),er)>0 for m in Mk])
    yy,xx=np.mgrid[:H,:W];disc=np.hypot(xx-W/2,yy-H/2)<H*.44;med=np.median(E,0)
    q=np.array([np.corrcoef(E[i][V[i]&disc],med[V[i]&disc])[0,1] if (V[i]&disc).sum()>100 else 0 for i in range(n)])
    good=np.where(q>=np.percentile(q,20))[0]
    r=16;step=10;S=5;sites=[];L=[];Lm=[]
    grid=[(y,x) for y in range(r+6,H-r-6,step) for x in range(r+6,W-r-6,step) if disc[y,x]]
    for t,(y,x) in enumerate(grid):
        if cancel and cancel():raise study.Cancelled()
        if t%200==0:say('Studying the die surface',t,len(grid))
        ok=[i for i in good if V[i,y,x]]
        if len(ok)<0.7*len(good):continue
        T=med[y-r:y+r+1,x-r:x+r+1];X=[]
        for i in ok:
            w=E[i][y-r-S:y+r+S+1,x-r-S:x+r+S+1]
            _,_,_,(dx,dy)=cv2.minMaxLoc(cv2.matchTemplate(w,T,cv2.TM_CCOEFF_NORMED))
            X.append(w[dy:dy+2*r+1:2,dx:dx+2*r+1:2].ravel())
        X=np.array(X);X=X-X.mean(1,keepdims=True);X/=np.linalg.norm(X,axis=1,keepdims=True)+1e-6;X=X-X.mean(0)
        u,s,_=np.linalg.svd(X,full_matrices=False);u=u[:,0]*s[0];u*=np.sign(u[np.argmax(np.abs(u))])
        v=np.zeros(n);v[ok]=u;m=np.zeros(n,bool);m[ok]=True;sites.append((y,x));L.append(v);Lm.append(m)
    ys=np.array([s[0] for s in sites]);xs=np.array([s[1] for s in sites]);L=np.array(L);Lm=np.array(Lm)
    say('Removing photo lighting',0,1)
    P=_photo(G,Mk,med);X=np.c_[np.ones(n),P]
    for k in range(len(L)):
        m=Lm[k];b,*_=np.linalg.lstsq(X[m],L[k][m],rcond=None);L[k][m]-=X[m]@b-b[0]
    rng=np.random.default_rng(0)
    def gains(use,perms):
        g=np.zeros(len(L))
        for k in range(len(L)):
            m=Lm[k]&use;v=L[k][m];gr=rev[m];g[k]=_eta2(v,gr)-np.mean([_eta2(v,rng.permutation(gr)) for _ in range(perms)])
        return g
    say('Checking against the reverse dies',0,1)
    allc=np.ones(n,bool);gain=gains(allc,6);pick=_pick(gain,ys,xs)
    time=_timeline(L,Lm,pick,allc)
    # honesty check on coins never used to choose the spots
    rel=[]
    dies=[g for g in np.unique(rev) if (rev==g).sum()>=4]
    for rep in range(6):
        if cancel and cancel():raise study.Cancelled()
        say('Checking reliability',rep+1,6)
        A=np.zeros(n,bool)
        for g in np.unique(rev):
            ix=rng.permutation(np.where(rev==g)[0]);A[ix[::2]]=True
        pk=_pick(gains(A,2),ys,xs);sA=_timeline(L,Lm,pk,A);sB=_timeline(L,Lm,pk,~A)
        with np.errstate(all='ignore'):
            mA=np.array([np.nanmean(sA[rev==g]) for g in dies]);mB=np.array([np.nanmean(sB[rev==g]) for g in dies])
        ok=~np.isnan(mA)&~np.isnan(mB)
        if ok.sum()>=4:rel.append(abs(np.corrcoef(np.argsort(np.argsort(mA[ok])),np.argsort(np.argsort(mB[ok])))[0,1]))
    # direction: dies lose fine detail as they wear, so the end with less detail is taken as later
    detail=np.array([E[i][V[i]&disc].mean() for i in range(n)]);okt=~np.isnan(time)
    if okt.sum()>5 and np.corrcoef(time[okt],detail[okt])[0,1]>0:time=-time
    spots=[[int(xs[k]),int(ys[k])] for k in _pick(gain,ys,xs,n=4,apart=140)]
    return dict(time=[None if np.isnan(t) else round(float(t),4) for t in time],q=[round(float(v),4) for v in q],
                spots=spots,reliability=round(float(np.median(rel)),2) if rel else None,
                strength=round(float(np.sort(gain)[-max(1,len(gain)//100):].mean()),3))

# ------------------------------------------------------------------ run + store
def run(result,label,progress=None,cancel=None):
    st=stack(result,label,progress,cancel);rv=reverse_of(result)
    a=analyze(st['grey'],st['mask'],[rv.get(i) for i in st['coins']],progress,cancel)
    old=result.setdefault('states',{}).get(str(label),{})
    a.update(coins=[result['coins'][i]['id'] for i in st['coins']],members=sorted(result['coins'][i]['id'] for i in members(result,label)),
             constraints=old.get('constraints',[]),user_spots=old.get('user_spots',[]),hidden_spots=old.get('hidden_spots',[]),flip=old.get('flip',False))
    result['states'][str(label)]=a;return a

def state(result,label):
    """Stored analysis, or None; 'stale' is set when the die's coins changed since it was made."""
    a=result.get('states',{}).get(str(label))
    if not a:return None
    a['stale']=sorted(result['coins'][i]['id'] for i in members(result,label))!=a.get('members')
    return a

# ------------------------------------------------------------------ order of reverse dies
def reverse_groups(result,a):
    """reverse die label -> list of positions in the stack (coins with a time)."""
    ids={c['id']:i for i,c in enumerate(result['coins'])};rv=reverse_of(result);g={}
    for k,cid in enumerate(a['coins']):
        i=ids.get(cid);t=a['time'][k]
        if i is None or t is None or rv.get(i) is None:continue
        g.setdefault(rv[i],[]).append(k)
    return g

def order(result,a):
    """Reverse dies in time order: the automatic order, bent to respect every placement the user made.
    Returns (order, auto position per die, groups as a list of lists)."""
    g=reverse_groups(result,a);sg=-1 if a.get('flip') else 1
    auto={l:sg*float(np.mean([a['time'][k] for k in ks])) for l,ks in g.items()}
    cons=[(int(x),int(y)) for x,y in a.get('constraints',[]) if int(x) in auto and int(y) in auto]
    after={l:[] for l in auto};need={l:0 for l in auto}
    for x,y in cons:after[x].append(y);need[y]+=1
    h=[(auto[l],l) for l in auto if need[l]==0];heapq.heapify(h);out=[]
    while h:
        _,l=heapq.heappop(h);out.append(l)
        for y in after[l]:
            need[y]-=1
            if need[y]==0:heapq.heappush(h,(auto[y],y))
    out+=sorted([l for l in auto if l not in out],key=lambda l:auto[l])      # (a cycle would leave some out)
    # early / middle / late: split the automatic positions at the two biggest natural breaks
    vals=sorted(auto.values());n=len(vals)
    if n<6:sizes=[n]
    else:
        best=None
        for i in range(1,n-1):
            for j in range(i+1,n):
                sse=sum(np.var(p)*len(p) for p in (vals[:i],vals[i:j],vals[j:]))
                if best is None or sse<best[0]:best=(sse,i,j)
        sizes=[best[1],best[2]-best[1],n-best[2]]
    groups=[];p=0
    for s in sizes:groups.append(out[p:p+s]);p+=s
    return out,auto,groups

def place(a,label,before=None,after=None):
    """User placement: label comes after `after` and before `before` (either may be None). Older rules that
    contradict it are dropped."""
    cons=[tuple(c) for c in a.get('constraints',[])]
    new=[]
    if after is not None:new.append((int(after),int(label)))
    if before is not None:new.append((int(label),int(before)))
    for x,y in new:cons=[c for c in cons if c!=(y,x)]+[(x,y)]
    # drop rules that now form a cycle, oldest first
    def cyc(cs):
        nodes={v for c in cs for v in c};adj={v:[] for v in nodes}
        for x,y in cs:adj[x].append(y)
        seen={};
        def dfs(v):
            seen[v]=1
            for w in adj[v]:
                if seen.get(w)==1 or (w not in seen and dfs(w)):return True
            seen[v]=2;return False
        return any(v not in seen and dfs(v) for v in nodes)
    while cyc(cons):cons.pop(0)
    a['constraints']=[list(c) for c in dict.fromkeys(cons)]

# ------------------------------------------------------------------ pictures
_CL4=cv2.createCLAHE(2.0,(4,4))
def tile(st,positions,spot,q=None,R=SPOT_R):
    """Median close-up of these coins at a spot: toning, lighting and coin wear average out."""
    x,y=spot;G=st['grey']
    if q is not None and len(positions)>=3:
        cut=np.percentile(np.array(q),20);positions=[k for k in positions if q[k]>=cut] or positions
    cs=[_CL4.apply(np.ascontiguousarray(G[k][max(0,y-R):y+R,max(0,x-R):x+R])) for k in positions]
    m=np.median(np.array(cs).astype(np.float32),0)
    return cv2.normalize(m,None,0,255,cv2.NORM_MINMAX).astype(np.uint8)

def overview(st,q=None,n=25):
    """The die's master image (best photos combined), for the 'where' coin picture."""
    o=np.argsort(-np.array(q))[:n] if q is not None else range(min(n,len(st['grey'])))
    m=np.median(np.array([cv2.createCLAHE(1.5,(8,8)).apply(st['grey'][k]) for k in o]).astype(np.float32),0)
    return cv2.normalize(m,None,0,255,cv2.NORM_MINMAX).astype(np.uint8)

# ------------------------------------------------------------------ small dies: order by what each coin shows
def refine(G,Mk):
    """Fine local alignment (smooth optical flow onto the die's median), so relief lines up to a pixel or so."""
    n,H,W=G.shape;G=G.copy();Mk=Mk.copy()
    def prep(g):g=_CL.apply(g).astype(np.float32);return cv2.GaussianBlur(g,(0,0),1.5)-cv2.GaussianBlur(g,(0,0),12)
    u8=lambda x:np.clip(x*3+128,0,255).astype(np.uint8)
    dis=cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM);yy,xx=np.mgrid[:H,:W].astype(np.float32)
    for _ in range(2):
        med=u8(np.median(np.array([prep(g) for g in G]),0))
        for i in range(n):
            f=cv2.GaussianBlur(dis.calc(med,u8(prep(G[i])),None),(0,0),15);f=np.clip(f,-6,6)
            G[i]=cv2.remap(G[i],xx+f[...,0],yy+f[...,1],cv2.INTER_CUBIC,borderValue=255)
            Mk[i]=cv2.remap(Mk[i].astype(np.uint8),xx+f[...,0],yy+f[...,1],cv2.INTER_NEAREST)>0
    return G,Mk

def relief(G,Mk):
    """Per coin: fine relief with lighting and contrast evened out; plus a mask of the highest design (where coin wear is)."""
    n,H,W=G.shape;yy,xx=np.mgrid[:H,:W];disc=np.hypot(xx-W/2,yy-H/2)<H*.44
    P=[]
    for g in G:
        g=_CL.apply(g).astype(np.float32);b=cv2.GaussianBlur(g,(0,0),1.5)-cv2.GaussianBlur(g,(0,0),8);P.append(b/(b[disc].std()+1e-6))
    P=np.array(P);med=np.median(P,0);top=cv2.GaussianBlur(med,(0,0),6)>np.percentile(cv2.GaussianBlur(med,(0,0),6)[disc],90)
    ok=np.array([m&disc&~top for m in Mk]);return P,ok

def difference(P,ok,i,j):
    """Relief present on coin i but not on coin j (positive) and the reverse (negative), smoothed; noise level removed."""
    d=cv2.GaussianBlur(P[i]-P[j],(0,0),3.);m=ok[i]&ok[j];d[~m]=0
    t=np.percentile(np.abs(d[m]),98) if m.any() else 1.
    return np.clip(d/t,-3,3)*(np.abs(d)>t)

def small_order(P,ok):
    """Suggested order for a few coins: a later coin carries marks the earlier ones lack, so it gains more than it loses.
    Returns (order of positions, share of pairs that agree with it)."""
    n=len(P)
    if n<2:return list(range(n)),1.
    gain=np.zeros((n,n))
    for i in range(n):
        for j in range(n):
            if i!=j:d=difference(P,ok,i,j);gain[i,j]=d[d>0].sum()
    net=(gain-gain.T).sum(1);order=list(np.argsort(net))
    pos={k:t for t,k in enumerate(order)};agree=[(gain[b,a]>gain[a,b])==(pos[b]>pos[a]) for a in range(n) for b in range(a+1,n)]
    return [int(x) for x in order],float(np.mean(agree)) if agree else 1.
