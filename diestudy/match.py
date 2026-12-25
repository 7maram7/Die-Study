"""Pairwise die comparison: XFeat mutual matches, refined, then a robust geometric fit.

The number of geometrically consistent matches is the similarity score (method: Cornet et al. 2024)."""
import threading
import cv2,numpy as np,torch
from . import features

_GPU=threading.Lock()
class Cancelled(Exception):pass      # the user pressed Stop (study.Cancelled is this class)
METHOD='homography'   # calibrated on a verified set of 82 coins: the paper's MAGSAC homography, 8px, grouped best after normalization
THRESH=8.

def to_device(f,x=None):
    x=x or features.model()
    return dict(keypoints=torch.from_numpy(f['keypoints']).to(x.dev)[None],
                descriptors=torch.from_numpy(f['descriptors'].astype(np.float32)).to(x.dev)[None],
                scales=torch.from_numpy(f['scales']).to(x.dev)[None])

@torch.inference_mode()
def correspondences(a,b,x=None):
    """a,b: device feature dicts (see to_device). Returns matched points (N,2),(N,2) as numpy."""
    x=x or features.model()
    if a['descriptors'].shape[1]<4 or b['descriptors'].shape[1]<4:return np.zeros((0,2)),np.zeros((0,2))
    with _GPU:
        idx=x.batch_match(a['descriptors'],b['descriptors'])
        m=x.refine_matches(a,b,matches=idx,batch_idx=0).cpu().numpy()
    return m[:,:2],m[:,2:]

def fit(p,q,method=None,thresh=None):
    """Return (inliers, 2x3 or 3x3 matrix mapping p->q, inlier mask)."""
    method=method or METHOD;thresh=thresh or THRESH
    if len(p)<4:return 0,None,None
    p=np.ascontiguousarray(p,np.float32);q=np.ascontiguousarray(q,np.float32)
    if method=='homography':
        M,mask=cv2.findHomography(p,q,cv2.USAC_MAGSAC,thresh)
    else:
        M,mask=cv2.estimateAffinePartial2D(p,q,method=cv2.RANSAC,ransacReprojThreshold=thresh,maxIters=4000,confidence=.999)
        if M is not None:
            s=float(np.hypot(M[0,0],M[1,0]))
            if not .8<s<1.25:return 0,M,None      # coins are size-normalized; big scale change = not the same design
    if M is None or mask is None:return 0,None,None
    return int(mask.sum()),M,mask.ravel().astype(bool)

def score(a,b,method=None,thresh=None):
    p,q=correspondences(a,b)
    return fit(p,q,method,thresh)[0]

def alignment(a,b):
    """Similarity transform (2x3) mapping coin b onto coin a, for the review viewer."""
    # On the processor, not the GPU: Apple's GPU library keeps a compiled copy for every new input size (each coin has its
    # own number of keypoints), about 18 MB per pair looked at, never given back (Dec 2026).
    x=features.cpu_model();p,q=correspondences(to_device(b,x),to_device(a,x),x)
    n,M,_=fit(p,q,'similarity',6.)
    return (M if n>=8 else None),n

@torch.inference_mode()
def shortlist(feats,k=30,n_desc=512,progress=None,cancel=None):
    """For big sets: each coin's k most promising partners from a quick mutual-nearest-neighbour count
    on its strongest descriptors. Returns a set of (i,j) pairs, i<j."""
    x=features.model();n=len(feats)
    D=torch.stack([torch.nn.functional.pad(torch.from_numpy(f['descriptors'][:n_desc].astype(np.float32)),(0,0,0,max(0,n_desc-len(f['descriptors'][:n_desc])))) for f in feats]).to(x.dev)
    D=torch.nn.functional.normalize(D,dim=-1)
    pairs=set();chunk=64
    for i in range(n):
        if cancel and cancel():raise Cancelled()
        counts=torch.zeros(n,device=x.dev)
        for c in range(0,n,chunk):
            S=torch.einsum('kd,bld->bkl',D[i],D[c:c+chunk])
            a=S.argmax(2);b=S.argmax(1)
            mutual=(torch.gather(b,1,a)==torch.arange(n_desc,device=x.dev)[None]).float()
            best=S.max(2).values
            counts[c:c+chunk]=(mutual*(best>.8)).sum(1)
        counts[i]=-1
        for j in torch.topk(counts,min(k,n-1)).indices.tolist():pairs.add((min(i,j),max(i,j)))
        if progress and i%20==0:progress(i+1,n)
    return pairs

class Batch:
    """Fast scoring of many pairs: mutual nearest neighbours for a whole row of coins at once on the GPU,
    then the per-pair refinement and geometric fit on the CPU. Same results as score()."""
    def __init__(self,feats,chunk=4):
        x=features.model();self.dev=x.dev;self.chunk=chunk
        self.cpu=[dict(keypoints=torch.from_numpy(f['keypoints'])[None],descriptors=torch.from_numpy(f['descriptors'].astype(np.float32))[None],
                       scales=torch.from_numpy(f['scales'])[None]) for f in feats]
        K=max(1,max(len(f['keypoints']) for f in feats));n=len(feats)
        D=torch.zeros(n,K,64);V=torch.zeros(n,K,dtype=torch.bool)
        for i,f in enumerate(feats):
            k=len(f['keypoints']);D[i,:k]=torch.from_numpy(f['descriptors'].astype(np.float32));V[i,:k]=True
        self.D=D.to(self.dev);self.V=V.to(self.dev);self.K=K;self.n=[len(f['keypoints']) for f in feats]
    @torch.inference_mode()
    def query(self,f,js,top=None):
        """Scores of an outside coin side (feature dict, e.g. the other face of a photo) against coins js.
        top: only the top most promising (quick mutual-match count on the strongest descriptors) are compared; others 0."""
        k=min(len(f['keypoints']),self.K)
        q=torch.zeros(self.K,64);q[:k]=torch.from_numpy(f['descriptors'][:k].astype(np.float32))
        vq=torch.zeros(self.K,dtype=torch.bool);vq[:k]=True
        cpu=dict(keypoints=torch.from_numpy(f['keypoints'][:k])[None],descriptors=torch.from_numpy(f['descriptors'][:k].astype(np.float32))[None],
                 scales=torch.from_numpy(f['scales'][:k])[None])
        if top and len(js)>top:
            js=list(js);pick=self._promising(q,js,top);got=self._rows(q.to(self.dev),vq.to(self.dev),cpu,[js[t] for t in pick]);out=[0]*len(js)
            for t,v in zip(pick,got):out[t]=v
            return out
        return self._rows(q.to(self.dev),vq.to(self.dev),cpu,js)
    def _promising(self,q,js,top,n_desc=512):
        """Positions in js of the most promising coins, as in shortlist()."""
        if getattr(self,'_quick',None) is None:self._quick=torch.nn.functional.normalize(self.D[:,:n_desc],dim=-1)
        a=torch.nn.functional.normalize(q[:n_desc].to(self.dev),dim=-1);ar=torch.arange(a.shape[0],device=self.dev)[None];n=[]
        with _GPU:
            for c in range(0,len(js),64):
                S=torch.einsum('kd,bld->bkl',a,self._quick[js[c:c+64]]);x=S.argmax(2);y=S.argmax(1)
                n.append(((torch.gather(y,1,x)==ar).float()*(S.max(2).values>.8)).sum(1).cpu())
        return sorted(torch.topk(torch.cat(n),top).indices.tolist())
    @torch.inference_mode()
    def row(self,i,js):
        """Scores of coin i against coins js, as a list."""
        return self._rows(self.D[i],self.V[i],self.cpu[i],js)
    def _rows(self,q,vq,qcpu,js):
        out=[];ref=features.cpu_model()
        ar=torch.arange(self.K,device=self.dev)
        for c in range(0,len(js),self.chunk):
            jj=list(js[c:c+self.chunk]);R=self.D[jj];vr=self.V[jj]
            with _GPU:
                # Padded descriptors are zero vectors; matches that land on padding are dropped below.
                S=torch.einsum('kd,bld->bkl',q,R)
                m12=S.argmax(2);m21=S.argmax(1)
                mutual=(torch.gather(m21,1,m12)==ar[None])&vq[None]
                m12=m12.cpu();mutual=mutual.cpu()
            for b,j in enumerate(jj):
                idx0=torch.nonzero(mutual[b]).ravel();idx1=m12[b][idx0]
                ok=idx1<self.n[j];idx0,idx1=idx0[ok],idx1[ok]
                if len(idx0)<4:out.append(0);continue
                m=ref.refine_matches(qcpu,self.cpu[j],matches=[(idx0,idx1)],batch_idx=0).numpy()
                out.append(fit(m[:,:2],m[:,2:])[0])
        return out
