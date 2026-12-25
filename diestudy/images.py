"""Find coins in photos: split obverse/reverse pairs, crop each coin to a clean, masked square.

Photos are never modified. Crops are made in memory (and exported as copies)."""
from pathlib import Path
import re,math
import cv2,numpy as np

EXTS={'.jpg','.jpeg','.png','.tif','.tiff','.webp','.bmp'}
SIZE=800          # every coin is normalized to this diameter-box, so photo resolution does not bias scores

def read(path):
    data=np.fromfile(str(path),np.uint8)          # handles any characters in file names
    img=cv2.imdecode(data,cv2.IMREAD_COLOR) if data.size else None
    if img is None:raise ValueError('Could not read '+Path(path).name)
    return img

SIDE_WORDS={w:s for s,ws in (('obv',('obv','obvs','obverse','obverses')),('rev',('rev','revs','reverse','reverses'))) for w in ws}

def side_hint(path):
    """'obv'/'rev' from folder or file name (OBVs/REVs folders, ...1234o.jpg / ...1234r.jpg), else None."""
    p=Path(path)
    # A folder counts only when its whole name is a side ("OBVs", "REVs", "Obverse", "Reverses 2"): a folder such as
    # "z same rev die" holds ordinary pair photos and must not turn them into reverse-only photos. Even then a pair
    # photo stays a pair: "Obverse 2" is often a folder of the coins of obverse die 2, photographed as pairs.
    folder=re.sub(r'[^a-z]','',p.parent.name.lower())
    if folder in SIDE_WORDS:
        try:pair=is_pair(path)
        except OSError:pair=False
        if not pair:return SIDE_WORDS[folder]
    words=set(re.findall(r'[a-z]+',p.stem.lower()))
    ob=bool(words&{'obv','obvs','obverse'});rv=bool(words&{'rev','revs','reverse'})
    if ob!=rv:return 'obv' if ob else 'rev'
    m=re.search(r'\d([or])$',p.stem,re.I)
    return ({'o':'obv','r':'rev'}[m[1].lower()]) if m else None

def _discs(gray,min_frac=.02):
    """Circular blobs under both background polarities (light or dark backdrop)."""
    h,w=gray.shape;g=cv2.GaussianBlur(gray,(5,5),0);out=[]
    k=max(3,int(round(min(h,w)/120)))|1
    for inv in (True,False):
        _,th=cv2.threshold(g,0,255,(cv2.THRESH_BINARY_INV if inv else cv2.THRESH_BINARY)+cv2.THRESH_OTSU)
        th=cv2.morphologyEx(th,cv2.MORPH_CLOSE,np.ones((k*2+1,)*2,np.uint8))
        th=cv2.morphologyEx(th,cv2.MORPH_OPEN,np.ones((k,)*2,np.uint8))
        cnts,_=cv2.findContours(th,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        border=(th[0].mean()+th[-1].mean()+th[:,0].mean()+th[:,-1].mean())/1020
        for c in cnts:
            area=cv2.contourArea(c)
            if area<min_frac*h*w:continue
            (x,y),r=cv2.minEnclosingCircle(c)
            if r<8:continue
            circ=area/(math.pi*r*r+1e-6)
            out.append(dict(x=x,y=y,r=r,area=area,circ=circ,score=circ-1.5*border))
    return out

def _bg_disc(img):
    """The coin as everything that differs from the backdrop colour (sampled at the photo border).
    Catches pale coins on white, where a brightness threshold splits the coin into pieces."""
    a=img.astype(np.int16);a=a if a.ndim==3 else a[...,None]
    h,w=a.shape[:2];b=max(2,min(h,w)//40)
    edge=np.concatenate([a[:b].reshape(-1,a.shape[2]),a[-b:].reshape(-1,a.shape[2]),a[:,:b].reshape(-1,a.shape[2]),a[:,-b:].reshape(-1,a.shape[2])])
    bg=np.median(edge,0);de=np.abs(edge-bg).max(1)
    t=max(10.0,float(np.percentile(de,95))*1.5)
    d=cv2.GaussianBlur(np.abs(a-bg).max(2).astype(np.float32),(5,5),0)
    m=(d>t).astype(np.uint8)*255
    k=max(3,int(round(min(h,w)/60)))|1
    m=cv2.morphologyEx(m,cv2.MORPH_CLOSE,np.ones((k,k),np.uint8))
    cnts,_=cv2.findContours(m,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:return None
    c=max(cnts,key=cv2.contourArea);hull=cv2.convexHull(c);area=cv2.contourArea(hull)
    if area<.02*h*w:return None
    (x,y),r=cv2.minEnclosingCircle(hull)
    if r<8:return None
    circ=area/(math.pi*r*r+1e-6)
    return dict(x=x,y=y,r=r,area=area,circ=circ,score=circ)

def best_disc(gray,img=None):
    c=_discs(gray)
    d=max(c,key=lambda d:d['score']) if c else None
    if d is None or d['circ']<.8:                    # weak or fragmented: try the backdrop method
        e=_bg_disc(img if img is not None else gray)
        if e is not None and e['circ']>.7 and (d is None or e['score']>d['score']):d=e
    return d

def crop(img,disc,size=SIZE):
    """Square crop around the disc, background outside the circle set to white, resized to `size`."""
    x,y,r=disc['x'],disc['y'],disc['r']*1.01
    x0,y0=int(round(x-r)),int(round(y-r));d=int(round(2*r))
    out=np.full((d,d,3),255,np.uint8)
    ax,ay,bx,by=max(0,x0),max(0,y0),min(img.shape[1],x0+d),min(img.shape[0],y0+d)
    if bx<=ax or by<=ay:raise ValueError('Coin outside image')
    out[ay-y0:by-y0,ax-x0:bx-x0]=img[ay:by,ax:bx]
    out=cv2.resize(out,(size,size),interpolation=cv2.INTER_AREA if d>size else cv2.INTER_CUBIC)
    mask=np.zeros((size,size),np.uint8);cv2.circle(mask,(size//2,size//2),int(size*.49),255,-1)
    out[mask==0]=255
    return out,mask

def old_disc(gray,img=None):
    """The crop finder used before 2026-09-26 (brightness threshold only); kept to find coins it cropped badly."""
    c=_discs(gray);return max(c,key=lambda d:d['score']) if c else None

def split_column(img):
    """Column between the two coins of a pair photo: the background column nearest the middle, so neither
    coin is cut, even when the coins are off-centre or not round. None when the coins touch."""
    h,w=img.shape[:2];g=cv2.cvtColor(img,cv2.COLOR_BGR2GRAY).astype(np.float32)
    border=np.concatenate([g[:4].ravel(),g[-4:].ravel(),g[:,:4].ravel(),g[:,-4:].ravel()]);bg=np.median(border)
    tol=max(18.,3*np.median(np.abs(border-bg)))
    ink=(np.abs(g-bg)>tol).mean(0);ink=np.convolve(ink,np.ones(5)/5,'same')
    lo,hi=int(w*.25),int(w*.75);cols=np.arange(lo,hi)
    free=cols[ink[lo:hi]<=.01]
    if not len(free):return None
    # the widest free gap nearest the middle; split at its centre
    runs=np.split(free,np.where(np.diff(free)>1)[0]+1)
    best=min(runs,key=lambda r:(abs((r[0]+r[-1])/2-w/2)-2*len(r)))
    return int((best[0]+best[-1])//2)

def pair_split(img):
    """Column where a pair photo is cut in two. The exact middle when it is free of coin (nearly every photo, so
    crops stay as they were); otherwise the empty gap nearest the middle, so an off-centre coin is not cut through.
    The middle again when the coins touch."""
    h,w=img.shape[:2];g=cv2.cvtColor(img,cv2.COLOR_BGR2GRAY).astype(np.float32)
    border=np.concatenate([g[:4].ravel(),g[-4:].ravel(),g[:,:4].ravel(),g[:,-4:].ravel()]);bg=np.median(border)
    tol=max(18.,3*np.median(np.abs(border-bg)))
    if (np.abs(g[:,w//2-2:w//2+3]-bg)>tol).mean()<=.01:return w//2
    x=split_column(img);return w//2 if x is None else x

def pair_shaped(img):
    """True when the photo shows two coins side by side (obverse left, reverse right): a wide photo, or two
    whole, round coins of about the same size on either side of the cut. A single coin (a plate scan, a
    photo of one side) is not cut in two."""
    h,w=img.shape[:2]
    if w/h>1.5:return True
    x=pair_split(img);g=cv2.cvtColor(img,cv2.COLOR_BGR2GRAY)
    a=best_disc(g[:,:x],img[:,:x]);b=best_disc(g[:,x:],img[:,x:])
    if not a or not b:return False
    return min(a['circ'],b['circ'])>=.8 and abs(a['r']-b['r'])<=.25*max(a['r'],b['r']) and min(a['r'],b['r'])>=.25*min(h,x,w-x)

def is_pair(path):
    """pair_shaped() for a file; only the image size is read when the photo is clearly wide."""
    from PIL import Image
    try:
        with Image.open(path) as im:w,h=im.size
        if w/h>1.5:return True
    except Exception:pass
    return pair_shaped(read(path))

def discs_in(path,layout='Auto',pick=best_disc,split=pair_split):
    """{side: disc} for the sides present in the photo, found the same way coins_in crops them."""
    img=read(path);h,w=img.shape[:2];gray=cv2.cvtColor(img,cv2.COLOR_BGR2GRAY)
    hint=side_hint(path)
    if layout=='Obverse only':hint='obv'
    elif layout=='Reverse only':hint='rev'
    pair=layout=='Pairs' or (layout=='Auto' and hint is None and pair_shaped(img))
    if pair:
        out={}
        x=split(img) if split else w//2
        for side,(a,b) in (('obv',(0,x)),('rev',(x,w))):
            d=pick(gray[:,a:b],img[:,a:b])
            if d is None:raise ValueError(f'No coin found on the {"left" if side=="obv" else "right"} half')
            d=dict(d);d['x']+=a;out[side]=d
        return out,img
    d=pick(gray,img)
    if d is None:raise ValueError('No coin found')
    if hint is None:raise ValueError('Single coin photo, side unknown: put it in an OBVs/REVs folder or choose a layout')
    return {hint:d},img

def coins_in(path,layout='Auto'):
    """Return {'obv': (crop,mask), 'rev': (crop,mask)} for the sides present in the photo.

    layout: 'Auto' | 'Pairs' (obverse left, reverse right) | 'Obverse only' | 'Reverse only'."""
    ds,img=discs_in(path,layout)
    return {k:crop(img,d) for k,d in ds.items()}

def crop_moved(path,layout='Auto',version=1):
    """Sides whose crop the current finder places differently from the finder a study of this crop version used
    (centre or size off by >3%). Version 1: brightness threshold only; 1 and 2: pair photos cut at the exact middle."""
    try:new,_=discs_in(path,layout)
    except ValueError:return set()
    try:old,_=discs_in(path,layout,old_disc if version<2 else best_disc,split=None)
    except ValueError:return set(new)
    out=set()
    for k,d in new.items():
        o=old.get(k)
        if o is None or abs(o['r']-d['r'])>.03*d['r'] or math.hypot(o['x']-d['x'],o['y']-d['y'])>.03*d['r']:out.add(k)
    return out

def scan(folder,layout='Auto'):
    """Image files under folder, subfolders included, in a stable order. Skipped: hidden files and folders,
    study folders (they hold a study.json), folders holding a '* die study.csv' (earlier study output)
    and folders marked with a '.diestudy-ignore' file."""
    import os,glob
    def skip(full,d):
        if d.startswith('.') or os.path.exists(os.path.join(full,'study.json')):return True
        if os.path.exists(os.path.join(full,'.diestudy-ignore')):return True     # reference pictures kept beside the study (e.g. a folder of catalogue pictures)
        return bool(glob.glob(os.path.join(glob.escape(full),'* die study.csv')))
    out=[]
    for root,dirs,files in os.walk(folder):
        dirs[:]=sorted(d for d in dirs if not skip(os.path.join(root,d),d))
        for f in sorted(files):
            if not f.startswith('.') and Path(f).suffix.lower() in EXTS:out.append(Path(root)/f)
    return out
