"""Stages of an obverse die: a die that was recut, cracked or repaired while it was in use struck coins that differ in one
place. The user clicks such a place and sorts the coins of the die by how they look there (group A, group B, can't tell);
this module turns those groups into stages. Nothing here decides anything by itself.

Stored in the study as result['stages'][die label]:
  {'none': [coin ids]}                      'no change on this die', said when the die had these coins
  {'places': [{'x','y','r': the place in the 800 px picture of coin 'ref', 'ref': coin id,
               'put': {coin id: 'A' | 'B' | '?'}, 'ex': {'A': coin id, 'B': coin id}, 'swap': True when B came first,
               'whole': True when the die was re-engraved (two dies joined as one): the place is then the whole coin}]}
result['stages_rev'] is the same for reverse dies; there it holds 're-engraved' notes only (the Stages page is for obverses)."""
from itertools import permutations
import numpy as np,cv2
from . import states,study,match

R0=60;RMIN,RMAX=28,170;MAX_PLACES=6

BOOK={'obv':'stages','rev':'stages_rev'}

def entry(result,label,make=False,side='obv'):
    d=result.setdefault(BOOK[side],{}) if make else result.get(BOOK[side],{})
    if make:d.setdefault(str(label),{})
    return d.get(str(label)) or ({} if not make else d[str(label)])
def ids_of(result,label,side='obv'):
    d=result['sides'][side];return [result['coins'][i]['id'] for i,l in zip(d['coins'],d['labels']) if l==label]
def places(e):return e.get('places',[])
def key(p):return p['ref'],p['x'],p['y']
def sorted_places(e):return [p for p in places(e) if {'A','B'}<=set(p['put'].values())]

def stage_of(result,label,side='obv'):
    """{coin id: stage of this die, from 0}; empty when nothing was sorted."""
    e=entry(result,label,side=side);return summary(e,ids_of(result,label,side))['stage'] if sorted_places(e) else {}
def between(result,side,label,a,b):
    """The 're-engraved' note that has coins a and b (ids) on its two sides, or None."""
    return next((p for p in places(entry(result,label,side=side)) if p.get('whole') and {p['put'].get(a),p['put'].get(b)}=={'A','B'}),None)
def recut_note(result,side,first,later,keep,ex):
    """Dies `first` and `later` (labels) are one die that was re-engraved: note which coins came before and after. Call it
    just before the two are joined under the label `keep`. ex: a coin id of each, {'A': of first, 'B': of later}.
    What was sorted on either die stays; the coins of the other one count as 'can't tell' there."""
    A,B=ids_of(result,first,side),ids_of(result,later,side);book=result.setdefault(BOOK[side],{});P=[]
    for l,other in ((first,B),(later,A)):
        for p in places(book.pop(str(l),None) or {}):
            for c in other:p['put'].setdefault(c,'?')
            P.append(p)
    book[str(keep)]={'places':[dict(x=400.,y=400.,r=400,ref=ex['A'],put={**{c:'A' for c in A},**{c:'B' for c in B}},ex=dict(ex),whole=True)]+P}
def drop_note(result,side,label,p):
    """Take a note back; the coins stay one die."""
    book=result.get(BOOK[side],{});e=book.get(str(label)) or {};e['places']=[q for q in places(e) if q is not p]
    if not e['places']:book.pop(str(label),None)

def status(result,label,ids=None):
    """Short text for the list of dies."""
    e=entry(result,label)
    if not e:return ''
    ids=ids or ids_of(result,label);new=lambda known:sum(1 for c in ids if c not in known)
    if 'none' in e and not places(e):n=new(set(e['none']));return 'no change'+(f', {n} new' if n else '')
    P=[p for p in places(e) if p['put']]
    if not P:return ''
    left=max(new(p['put']) for p in P)
    if left:return f'{len(ids)-left} of {len(ids)} sorted'
    n=len(summary(e,ids)['stages']);return f"{n} stage{'s' if n!=1 else ''}"

def summary(e,ids):
    """Stages from the sorted places. Every place changed once, so with places p, q … the die went through at most
    one stage more than there are places. Returns dict(stages=[[coin ids]] oldest first, stage={id: number},
    loose=[ids that cannot be placed], conflict=[ids that fit no single order], order=[places, first change first])."""
    P=sorted_places(e)[:MAX_PLACES]
    if not P:return dict(stages=[],stage={},loose=list(ids),conflict=[],order=[])
    late=[{c:(v=='B')!=bool(p.get('swap')) for c,v in p['put'].items() if v in 'AB'} for p in P]
    def levels(o):
        """coin -> (lowest, highest) stage it can be in, when the places changed in order o."""
        out={}
        for c in ids:
            lo,hi=0,len(o)
            for n,k in enumerate(o):
                v=late[k].get(c)
                if v is True:lo=max(lo,n+1)
                elif v is False:hi=min(hi,n)
            out[c]=(lo,hi)
        return out
    best=None
    for o in permutations(range(len(P))):
        L=levels(o);bad=sum(lo>hi for lo,hi in L.values())
        if best is None or bad<best[0]:best=(bad,o,L)
    _,o,L=best;conflict=[c for c in ids if L[c][0]>L[c][1]];seen=sorted({lo for lo,hi in L.values() if lo==hi})
    stage={};loose=[]
    for c in ids:
        lo,hi=L[c]
        if lo>hi:continue
        fit=[n for n,l in enumerate(seen) if lo<=l<=hi]
        if len(fit)==1:stage[c]=fit[0]              # only one stage fits what was seen on this coin
        else:loose.append(c)
    return dict(stages=[[c for c in ids if stage.get(c)==n] for n in range(len(seen))],stage=stage,loose=loose,conflict=conflict,order=[P[k] for k in o])

# ------------------------------------------------------------------ pictures
_C=cv2.createCLAHE(2.,(8,8))
def _ref(result,st,label):
    """The coin all others were laid on. Pictures stored before this was noted: the coin whose own crop is in the stack."""
    if st.get('ref') is not None:return st['ref']
    d=result['sides']['obv'];S=np.array(d['scores'],float);pos={i:k for k,i in enumerate(d['coins'])};ks=[pos[i] for i in st['coins']]
    q=S[np.ix_(ks,ks)].sum(1);order=np.argsort(-q)
    for n in order[:5]:
        try:g=cv2.cvtColor(study.crop(result,st['coins'][n],'obv')[0],cv2.COLOR_BGR2GRAY)
        except Exception:continue
        if g.shape==st['grey'][n].shape and np.abs(g.astype(int)-st['grey'][n]).mean()<1:return st['coins'][n]
    return st['coins'][order[0]]

def load(result,label,progress=None,cancel=None):
    """The coins of a die lined up (turned, sized and shifted only, never bent), clearest match with the rest first."""
    idx=states.members(result,label);st=states.stack(result,label,progress=progress,cancel=cancel)
    d=result['sides']['obv'];S=np.array(d['scores'],float);pos={i:k for k,i in enumerate(d['coins'])}
    if not len(st['coins']):raise ValueError('none of the photos could be lined up')
    ks=[pos[i] for i in st['coins']];q=S[np.ix_(ks,ks)];np.fill_diagonal(q,0);o=np.argsort(-q.sum(1),kind='stable')
    ref=_ref(result,st,label);n=lambda i:result['coins'][i]['id']
    out=dict(label=label,coins=[st['coins'][k] for k in o],ids=[n(st['coins'][k]) for k in o],grey=np.array([_C.apply(st['grey'][k]) for k in o]),mask=np.array([st['mask'][k] for k in o]),
             ref=ref,loose=[n(i) for i in idx if i not in set(st['coins'])],all=sorted(n(i) for i in idx),xy={})
    out['pos']={c:k for k,c in enumerate(out['ids'])};find_places(result,label,out);return out

def find_places(result,label,fr):
    """Where each place is in these pictures. When another coin is the one underneath now, the place is carried over from
    the coin it was clicked on; a place that cannot be carried over is left out (the user clicks it again)."""
    byid={c['id']:i for i,c in enumerate(result['coins'])};ref=result['coins'][fr['ref']]['id'];to={}
    for p in places(entry(result,label)):
        if key(p) in fr['xy']:continue
        if p.get('whole'):fr['xy'][key(p)]=(fr['grey'].shape[2]/2,fr['grey'].shape[1]/2);continue
        if p['ref']==ref:fr['xy'][key(p)]=(p['x'],p['y']);continue
        if p['ref'] not in to:
            M=None
            try:
                if p['ref'] in byid:
                    pq=match.correspondences(match.to_device(study.feats(result,byid[p['ref']],'obv')),match.to_device(study.feats(result,fr['ref'],'obv')))
                    n,M,_=match.fit(*pq,'similarity',4.)
                    if n<20:M=None
            except Exception:M=None
            to[p['ref']]=M
        M=to[p['ref']]
        if M is not None:x,y=np.asarray(M)[:2]@np.array([p['x'],p['y'],1.]);fr['xy'][key(p)]=(float(x),float(y))

def close_up(g,xy,r):
    """Square part of a picture around a place; what lies outside the picture is white."""
    H,W=g.shape[:2];r=int(r);x,y=int(round(xy[0])),int(round(xy[1]));x0,y0,x1,y1=x-r,y-r,x+r,y+r
    part=g[max(0,y0):min(H,y1),max(0,x0):min(W,x1)]
    if part.shape[:2]==(2*r,2*r):return part
    return cv2.copyMakeBorder(part,max(0,-y0),max(0,y1-H),max(0,-x0),max(0,x1-W),cv2.BORDER_CONSTANT,value=255) if part.size else np.full((2*r,2*r),255,np.uint8)

def blend(fr,ids):
    """All these coins in one picture: wear and scratches of single coins fade, the die stays."""
    ks=[fr['pos'][c] for c in ids if c in fr['pos']]
    if not ks:return None
    s=np.zeros(fr['grey'].shape[1:],np.float32);w=np.zeros_like(s)
    for k in ks:
        m=fr['mask'][k];g=fr['grey'][k].astype(np.float32);v=g[m]
        if not v.size:continue
        s[m]+=(v-v.mean())/(v.std()+1e-6);w[m]+=1
    out=np.full_like(s,255);m=w>=max(1,.3*len(ks))
    if m.any():
        a=s[m]/w[m];lo,hi=np.percentile(a,(1,99));out[m]=np.clip((a-lo)/(hi-lo+1e-6)*225+15,0,255)
    return out.astype(np.uint8)

def two(result,side,A,B,limit=12,progress=None,cancel=None):
    """Two dies that may be one, re-engraved: up to `limit` coins of each (A, B: positions on this side) laid on one coin and
    averaged. Returns [(picture, coins in it), (picture, coins in it)]; 0 coins: that die could not be lined up, its best coin is shown."""
    d=result['sides'][side];S=np.asarray(d['scores'],float);A,B=list(A),list(B);X=S[np.ix_(A,B)]
    ref=A[int(X.sum(1).argmax())] if X.sum(1).max()>=X.sum(0).max() else B[int(X.sum(0).argmax())]        # the coin that matches the other die best
    fa=match.to_device(study.feats(result,d['coins'][ref],side));H,W=study.crop(result,d['coins'][ref],side)[0].shape[:2];e=int(.06*W);W+=2*e;H+=2*e;T=np.float64([[1,0,e],[0,1,e],[0,0,1]])          # a margin: the other coins may reach further than this one
    todo=[sorted(g,key=lambda k:(k!=ref,-S[ref][k]))[:2*limit] for g in (A,B)];tot=sum(min(limit,len(t)) for t in todo);done=0;out=[]
    for t in todo:
        grey=[];mask=[];spare=None
        for k in t:
            if len(grey)==limit:break
            if cancel and cancel():raise study.Cancelled()
            try:
                img,m=study.crop(result,d['coins'][k],side);M=T
                if spare is None:spare=_C.apply(cv2.cvtColor(img,cv2.COLOR_BGR2GRAY))
                if k!=ref:
                    n,M2,_=match.fit(*match.correspondences(match.to_device(study.feats(result,d['coins'][k],side)),fa),'similarity',4.)
                    if M2 is None or n<20:continue
                    M=T@np.vstack([M2,[0,0,1]])
                grey.append(_C.apply(cv2.cvtColor(cv2.warpPerspective(img,M,(W,H),flags=cv2.INTER_CUBIC,borderValue=(255,255,255)),cv2.COLOR_BGR2GRAY)));mask.append(cv2.warpPerspective(m,M,(W,H),flags=cv2.INTER_NEAREST)>0)
            except Exception:continue
            done+=1
            if progress:progress(min(done,tot),tot)
        ids=list(range(len(grey)))
        out.append((blend(dict(grey=np.array(grey),mask=np.array(mask),pos={i:i for i in ids}),ids),len(ids)) if ids else (spare,0))
    return out

def reverse_dies(result,stage):
    """{reverse die label: set of stages it is found in}."""
    byid={c['id']:i for i,c in enumerate(result['coins'])};rv=states.reverse_of(result);out={}
    for c,n in stage.items():
        l=rv.get(byid.get(c))
        if l is not None:out.setdefault(l,set()).add(n)
    return out
