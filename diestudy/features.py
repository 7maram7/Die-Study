"""XFeat keypoints/descriptors per coin side, on the Apple GPU when available, cached on disk."""
from pathlib import Path
import hashlib,os,threading,unicodedata
import numpy as np,torch
from .xfeat.xfeat import XFeat

TOP_K=4000
VERSION='feat-1'
_X=None;_LOCK=threading.Lock()
# PyTorch's Apple-GPU backend is not thread-safe (two threads at once crashed the app in MPSAllocator):
# every job that runs XFeat holds this for its whole length, so only one thread uses PyTorch at a time.
GPU=threading.RLock()

def device():
    if os.environ.get('DIESTUDY_CPU')=='1':return 'cpu'
    return 'mps' if torch.backends.mps.is_available() else 'cpu'

def model():
    global _X
    with _LOCK:
        if _X is None:_X=XFeat(top_k=TOP_K,device=device())
    return _X

_XC=None
def cpu_model():
    """CPU copy used for the small per-pair refinement step (faster than the GPU for tiny batches)."""
    global _XC
    with _LOCK:
        if _XC is None:_XC=XFeat(top_k=TOP_K,device='cpu')
    return _XC

def cache_dir():
    p=Path(os.environ.get('DIESTUDY_CACHE',Path.home()/'Library/Caches/Die Study'));p.mkdir(parents=True,exist_ok=True);return p

def _key(name,size,mtime,side,layout):
    return hashlib.sha256(f'{unicodedata.normalize("NFC",str(name))}|{size}|{mtime}|{side}|{layout}|{TOP_K}|{VERSION}'.encode()).hexdigest()[:32]
def key(path,side,layout):
    """By file name, size and date, not by folder: a photo moved to another folder is still the same photo."""
    p=Path(path);st=p.stat();return _key(p.name,st.st_size,st.st_mtime_ns,side,layout)
def _old_key(path,size,mtime,side,layout):          # until Dec 24 2026 the folder was part of it, so every move left a copy behind
    return hashlib.sha256(f'{path}|{size}|{mtime}|{side}|{layout}|{TOP_K}|{VERSION}'.encode()).hexdigest()[:32]
def stored(path,side,layout):
    """Where the reading of this photo is kept (the file may not exist yet)."""
    p=Path(path);d=cache_dir();f=d/f'{key(p,side,layout)}.npz'
    if not f.exists():
        st=p.stat();old=d/f'{_old_key(p.resolve(),st.st_size,st.st_mtime_ns,side,layout)}.npz'
        try:os.replace(old,f)
        except OSError:pass
    return f
def forget(path,stat):
    """The photo was edited: what was read from it before (stat: its size and date then) is of no use any more."""
    if not stat:return
    p=Path(path);d=cache_dir()
    for side in ('obv','rev'):
        for layout in ('Auto','Pairs','Obverse only','Reverse only'):
            for k in (_key(p.name,*stat,side,layout),_old_key(p.resolve(),*stat,side,layout)):
                try:(d/f'{k}.npz').unlink()
                except OSError:pass

def renamed(old,path):
    """The photo has a new name (old: the path before): what was read from it stays valid and is kept under the new name."""
    p=Path(path);st=p.stat();d=cache_dir()
    for side in ('obv','rev'):
        for layout in ('Auto','Pairs','Obverse only','Reverse only'):
            try:os.replace(d/f'{_key(Path(old).name,st.st_size,st.st_mtime_ns,side,layout)}.npz',d/f'{_key(p.name,st.st_size,st.st_mtime_ns,side,layout)}.npz')
            except OSError:pass

@torch.inference_mode()
def extract(image,mask):
    """image: HxWx3 uint8 crop (white outside coin). Returns dict of numpy arrays."""
    x=model()
    t=torch.from_numpy(image.transpose(2,0,1).copy())[None].float()
    out=x.detectAndComputeDense(t.to(x.dev),top_k=TOP_K)
    kp=out['keypoints'][0].cpu().numpy();ds=out['descriptors'][0].cpu().numpy();sc=out['scales'][0].cpu().numpy()
    # Keep features on the coin's surface: drop the rim zone and the white surround.
    h=mask.shape[0];c=h/2;r=np.hypot(kp[:,0]-c,kp[:,1]-c)
    keep=r<h*.47
    return dict(keypoints=kp[keep].astype(np.float32),descriptors=ds[keep].astype(np.float16),scales=sc[keep].astype(np.float32))

def load_or_extract(path,side,layout,image_mask):
    """image_mask: callable returning (image,mask) — only called when not cached."""
    f=stored(path,side,layout)
    try:
        with np.load(f) as z:return {k:z[k] for k in z.files}
    except (OSError,ValueError):pass
    feats=extract(*image_mask())
    tmp=f.with_name(f'{f.stem}.{os.getpid()}-{threading.get_ident()}.tmp.npz');np.savez(tmp,**feats);os.replace(tmp,f)
    return feats
