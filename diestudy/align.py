"""Laying one coin over another for the viewer and the export: a precise fit, and a check that it worked.

1. Feature fit (match.alignment, XFeat) gives a first rotation, size and shift.
2. Fine-tune: the second coin is nudged (rotation and shift) until its relief sits on the first coin's
   (OpenCV ECC on band-passed relief). On 75 pairs you had confirmed as one die this raised the share of
   good overlays from 76 % to 85 % and never made one worse; 0.03 s.
3. Agreement: correlation of the two reliefs inside the coin after alignment. POOR or more: the same die, well laid.
4. Below POOR (different dies of one design, or worn coins) two searches over every angle, on the design in broad strokes,
   check the feature fit: if one agrees with it, it is laid over as 'rough'. Only when they disagree LoFTR (the dense
   matcher Coin Die Matcher uses; about 3 s) decides. See best_fit.
5. By hand: a fit from points the user clicks on both coins (fit_points)."""
from pathlib import Path
import threading
import numpy as np,cv2

POOR=.15                 # relief agreement below this: the fine relief does not confirm the fit
N=800                    # coins are cropped to N x N (images.SIZE)
_CL=cv2.createCLAHE(2.0,(8,8))
_yy,_xx=np.mgrid[:N,:N];DISC=np.hypot(_xx-N/2,_yy-N/2)<N*.42

def H(M):return np.vstack([np.asarray(M,np.float64),[0,0,1]])

def relief(img):
    g=_CL.apply(cv2.cvtColor(img,cv2.COLOR_BGR2GRAY) if img.ndim==3 else img).astype(np.float32)
    return cv2.GaussianBlur(g,(0,0),2)-cv2.GaussianBlur(g,(0,0),10)

def warp(B,M,size=N):
    return cv2.warpAffine(B,np.asarray(M,np.float64),(size,size),flags=cv2.INTER_CUBIC,borderValue=(255,255,255))

def agreement(A,B,M):
    """How well the reliefs agree once B is laid on A with M: about 0 (unrelated) to 0.6+ (same die, good photos)."""
    if M is None:return None
    m=DISC&(cv2.warpAffine(DISC.astype(np.uint8),np.asarray(M,np.float64),(N,N))>0)
    if m.sum()<1000:return None
    a=relief(A)[m];b=relief(warp(B,M))[m];a-=a.mean();b-=b.mean()
    return float((a*b).sum()/(np.linalg.norm(a)*np.linalg.norm(b)+1e-9))

def finetune(A,B,M):
    """M refined so B's relief sits on A's (rotation and shift; size kept). M itself when it cannot improve."""
    if M is None:return None
    S=400;a=cv2.resize(relief(A),(S,S));b=cv2.resize(relief(warp(B,M)),(S,S));m=cv2.resize(DISC.astype(np.uint8),(S,S))
    W=np.eye(2,3,dtype=np.float32)
    try:_,W=cv2.findTransformECC(a,b,W,cv2.MOTION_EUCLIDEAN,(cv2.TERM_CRITERIA_EPS|cv2.TERM_CRITERIA_COUNT,100,1e-5),m,5)
    except cv2.error:return np.asarray(M,np.float64)
    W=W.astype(np.float64);W[:,2]*=N/S
    if abs(np.degrees(np.arctan2(W[1,0],W[0,0])))>8 or np.hypot(*W[:,2])>.08*N:return np.asarray(M,np.float64)   # ran off: keep the fit
    return (H(cv2.invertAffineTransform(W))@H(M))[:2]

# ------------------------------------------------------------------ LoFTR back-up (Coin Die Matcher's method)
MODEL=Path(__file__).with_name('models')/'loftr_outdoor.ckpt'
_NET=None;_LOCK=threading.Lock()
def _net():
    global _NET
    with _LOCK:
        if _NET is None:
            import torch
            from kornia.feature import LoFTR
            net=LoFTR(pretrained=None);sd=torch.load(str(MODEL),map_location='cpu')
            net.load_state_dict(sd.get('state_dict',sd));_NET=net.eval()
    return _NET

def available():return MODEL.exists()

def _enh(img):return cv2.bilateralFilter(_CL.apply(cv2.cvtColor(img,cv2.COLOR_BGR2GRAY)),9,75,75)

def _loftr_points(a,b,S=512):
    import torch
    t=lambda x:torch.from_numpy(cv2.resize(x,(S,S),interpolation=cv2.INTER_AREA)).float()[None,None]/255
    with torch.inference_mode():o=_net()({'image0':t(a),'image1':t(b)})
    k=N/S;c=o['confidence'].numpy()>.2
    return o['keypoints0'].numpy()[c]*k,o['keypoints1'].numpy()[c]*k

def _sim(p,q,th):
    if len(p)<8:return None
    M,_=cv2.estimateAffinePartial2D(p.astype(np.float32),q.astype(np.float32),method=cv2.RANSAC,ransacReprojThreshold=th,maxIters=5000,confidence=.999)
    if M is None or not .7<np.hypot(M[0,0],M[1,0])<1.4:return None
    return M.astype(np.float64)

def loftr_fit(A,B):
    """B onto A by LoFTR, coarse then fine (on the roughly aligned pair), as Coin Die Matcher does. CPU, ~3 s."""
    ea,eb=_enh(A),_enh(B);pa,pb=_loftr_points(ea,eb);M=_sim(pb,pa,8.)
    if M is None:return None
    pa2,pb2=_loftr_points(ea,cv2.warpAffine(eb,M,(N,N),borderValue=255));R=_sim(pb2,pa2,3.)
    return M if R is None else (H(R)@H(M))[:2]

# ------------------------------------------------------------------ search over every angle, for pairs whose fine relief disagrees
_S=200
_SD=cv2.resize(DISC.astype(np.uint8),(_S,_S)).astype(np.float32)
def _broad(img):
    """The design in broad strokes (letters and figures as light and dark bands), small."""
    g=_CL.apply(cv2.cvtColor(img,cv2.COLOR_BGR2GRAY)).astype(np.float32)
    return cv2.resize(cv2.GaussianBlur(g,(0,0),4)-cv2.GaussianBlur(g,(0,0),20),(_S,_S),interpolation=cv2.INTER_AREA)
def _where(img):
    """Where there is relief at all, whichever side the light came from, small."""
    e=cv2.GaussianBlur(np.abs(relief(img)),(0,0),6);return cv2.resize(e-cv2.GaussianBlur(e,(0,0),40),(_S,_S),interpolation=cv2.INTER_AREA)

def _search(a,b,step=5):
    """B onto A: every angle, best shift for each (up to 1/7 of the frame), size kept."""
    P=2*_S;w=_S//7
    def n(x):y=(x-x[_SD>0].mean())*_SD;return y/(np.linalg.norm(y)+1e-9)
    FA=np.fft.rfft2(n(a),(P,P));best=None
    for t in range(-180,180,step):
        R=cv2.getRotationMatrix2D((_S/2,_S/2),float(t),1.)
        c=np.fft.irfft2(FA*np.conj(np.fft.rfft2(n(cv2.warpAffine(b,R,(_S,_S))),(P,P))),(P,P))
        c=np.roll(c,(w,w),(0,1))[:2*w+1,:2*w+1];y,x=np.unravel_index(c.argmax(),c.shape)
        if best is None or c[y,x]>best[0]:M=R.copy();M[:,2]+=(x-w,y-w);M[:,2]*=N/_S;best=(float(c[y,x]),M)
    return best[1]

_G=np.array([[x,y] for x in range(150,651,100) for y in range(150,651,100) if np.hypot(x-N/2,y-N/2)<280],float)
def apart(M,K):
    """Mean distance (pixels of the N x N crop) between where two fits put the coin."""
    if M is None or K is None:return 999.
    f=lambda M:_G@np.asarray(M)[:,:2].T+np.asarray(M)[:,2]
    return float(np.hypot(*(f(M)-f(K)).T).mean())

def _score(wa,wb,M):
    """How well the places with relief agree (see _where) once B is laid on A with M."""
    k=np.asarray(M,float).copy();k[:,2]*=_S/N;m=(_SD>0)&(cv2.warpAffine(_SD,k,(_S,_S))>.5)
    if m.sum()<.4*(_SD>0).sum():return -1.
    x=wa[m];y=cv2.warpAffine(wb,k,(_S,_S))[m];x=x-x.mean();y=y-y.mean();return float((x*y).sum()/(np.linalg.norm(x)*np.linalg.norm(y)+1e-9))

def near(A,B,M,others=()):
    """The best fit close to M, a fit from clicked points: the points tell where, the reliefs tell exactly.
    others: fits found before. Fits that put the coin elsewhere than the points are never used."""
    wa,wb=_where(A),_where(B);C=[_search(_broad(A),_broad(B)),_search(wa,wb)]+[K for K in others if K is not None]
    C+=[finetune(A,B,K) for K in [M]+C]
    return max([M]+[K for K in C if apart(K,M)<AGREE*1.3],key=lambda K:_score(wa,wb,K))

AGREE=45.
def best_fit(A,B,M,careful=True,say=None):
    """(matrix, agreement, how) for laying B on A. how:
    'auto'   the fine relief agrees (same die, as a rule);
    'rough'  the fine relief does not agree, but two independent methods put the coin in the same place: the designs
             lie on each other (different dies, or worn coins);
    'unsure' the methods disagree: the most likely place.
    On 57 pairs lined up by hand (42 of them different dies) the old rule 'fine relief or nothing' laid over 25;
    this lays over all, 53 within 45 px of the points clicked."""
    E=finetune(A,B,M);q=agreement(A,B,E)
    if q is not None and q>=POOR:return E,q,'auto'
    wa,wb=_where(A),_where(B);C=[_search(_broad(A),_broad(B)),_search(wa,wb)]
    if min(apart(E,c) for c in C)<AGREE:return E,q,'rough'
    L=None
    if careful and available():
        if say:say(E if E is not None else C[1])
        try:L=finetune(A,B,loftr_fit(A,B))
        except Exception:L=None
        ql=agreement(A,B,L)
        if ql is not None and ql>=POOR:return L,ql,'auto'
        if apart(L,E)<AGREE:return E,q,'rough'
        if min(apart(L,c) for c in C)<AGREE:return L,ql,'rough'
    K=max([K for K in [E,L]+C if K is not None],key=lambda K:_score(wa,wb,K))
    return K,agreement(A,B,K),'unsure'

def fit_points(pa,pb):
    """Matrix laying B on A from points clicked on each (same order; 2 or more pairs). Rotation, size, shift only."""
    pa=np.asarray(pa,np.float32);pb=np.asarray(pb,np.float32)
    if len(pa)<2:return None
    if len(pa)==2:
        M,_=cv2.estimateAffinePartial2D(pb,pa,method=cv2.LMEDS)
        if M is None:                                      # exact similarity from the two pairs
            va,vb=pa[1]-pa[0],pb[1]-pb[0];s=np.linalg.norm(va)/max(1e-6,np.linalg.norm(vb));t=np.arctan2(va[1],va[0])-np.arctan2(vb[1],vb[0])
            R=s*np.array([[np.cos(t),-np.sin(t)],[np.sin(t),np.cos(t)]]);M=np.hstack([R,(pa[0]-R@pb[0])[:,None]])
        return np.asarray(M,np.float64)
    M,_=cv2.estimateAffinePartial2D(pb,pa,method=cv2.LMEDS)
    return None if M is None else M.astype(np.float64)
