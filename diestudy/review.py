"""Review helpers: edits to die groups, and hints about where the automatic grouping may be wrong."""
import os,re
import numpy as np
from . import study,naming

def side_view(result,side):
    d=result['sides'][side];S=np.array(d['scores']);return d,S,study.normalized(S)

def groups(result,side):
    d=result['sides'][side];g={}
    for k,l in enumerate(d['labels']):g.setdefault(l,[]).append(k)
    return g

def die_name(result,side,label):
    """'Ob 3' or 'Re 2.5' for a group label."""
    d=result['sides'][side];coins=result['coins']
    k=d['labels'].index(label);c=coins[d['coins'][k]]
    return naming.tag(side,c.get('obverse' if side=='obv' else 'reverse') or '…')      # …: being added right now

def die_number(result,side,label):
    """The number alone, without the letters: '3' or '2.5'."""
    d=result['sides'][side];return str(result['coins'][d['coins'][d['labels'].index(label)]].get('obverse' if side=='obv' else 'reverse') or '…')

def number_key(result,side,label):
    """For sorting dies by their number: 2 before 10, 2.1 before 2.5."""
    return [int(x) if x.isdigit() else 10**9 for x in die_number(result,side,label).split('.')]

def _uncheck(d,labels):
    d['checked']=[l for l in d.get('checked',[]) if l not in set(labels)]

def move(result,side,positions,label=None):
    """Move coins (positions within the side) to an existing group, or to a new one when label is None.
    A die that gains or loses coins is no longer marked checked."""
    d=result['sides'][side]
    if label is None:label=max(d['labels'])+1
    _uncheck(d,[d['labels'][k] for k in positions]+[label])
    for k in positions:d['labels'][k]=int(label)
    study.number(result);return label

def cross(result,side,A,B,same):
    """Answers (same=True/False) given between the coins at positions A and those at positions B: [(id, id)]."""
    ids=lambda P:{_ids(result,side,k) for k in P};a,b=ids(A),ids(B);out=[]
    for v in result['sides'][side].get('verdicts',[]):
        x,y=v['coins']
        if v['same']==same and ((x in a and y in b) or (y in a and x in b)):out.append((x,y))
    return out

def forget(result,side,pairs):
    """Drop the answers of these pairs of coin ids (a later decision on purpose replaces them)."""
    p={frozenset(x) for x in pairs};d=result['sides'][side]
    d['verdicts']=[v for v in d.get('verdicts',[]) if frozenset(v['coins']) not in p]

def conflicts(result,side):
    """Answers that do not agree with the dies as they are: [(position, position, said same?)]."""
    d=result['sides'][side];lab=d['labels'];pos={result['coins'][i]['id']:k for k,i in enumerate(d['coins'])};out=[]
    for v in d.get('verdicts',[]):
        x,y=v['coins']
        if x in pos and y in pos and (lab[pos[x]]==lab[pos[y]])!=bool(v['same']):out.append((pos[x],pos[y],bool(v['same'])))
    return out

def evidence(result,side,k,label):
    """How coin k matches a die: (coins it clearly matches, coins compared with it, coins in the die besides k, limit)."""
    d,S,_=side_view(result,side);m=[j for j,l in enumerate(d['labels']) if l==label and j!=k];T=100
    return sum(1 for j in m if S[k,j]>=T),sum(1 for j in m if S[k,j]>0),len(m),T

def candidates(result,side,k,n=5,floor=15):
    """Other dies coin k (position on this side) may belong to, best first: (label, closest coin, matches).
    Dies holding a coin already judged 'different' from k are left out."""
    d,S,_=side_view(result,side);lab=d['labels'];V=verdicts(result,side);me=_ids(result,side,k);best={}
    for m in range(len(lab)):
        if m==k or lab[m]==lab[k]:continue
        if best.get(lab[m],(None,-1))[1]<S[k,m]:best[lab[m]]=(m,float(S[k,m]))
    bad={lab[m] for m in range(len(lab)) if V.get(frozenset((me,_ids(result,side,m))))is False}
    out=[(l,m,v) for l,(m,v) in best.items() if l not in bad and v>=floor]
    return sorted(out,key=lambda x:-x[2])[:n]

def take_out(result,side,positions,together=False):
    """The coins do not belong to their die: each goes into a die of its own (together=True: all into one new die),
    and is marked 'different' from the coins left behind so they are not put back together."""
    d=result['sides'][side];lab=d['labels'];old=lab[positions[0]]
    stay=[m for m in range(len(lab)) if lab[m]==old and m not in positions]
    vs=d.setdefault('verdicts',[])
    for k in positions:
        for m in stay:
            pair={_ids(result,side,k),_ids(result,side,m)}
            vs[:]=[v for v in vs if set(v['coins'])!=pair];vs.append(dict(coins=sorted(pair),same=False))
    if together:return [move(result,side,list(positions),None)]
    new=[]
    for k in positions:new.append(move(result,side,[k],None))
    return new

def merge(result,side,a,b):
    d=result['sides'][side];_uncheck(d,[a,b]);d['labels']=[a if l==b else l for l in d['labels']];study.number(result)

def _mst_edges(S,idx):
    """Edges (score, a, b) of the strongest chain holding a group together (maximum spanning tree), grown from idx[0]:
    each step adds the strongest link from the chain to a coin outside it (ties: higher a, then higher b).
    Each outside coin remembers its best link into the chain, so a step costs one row, not every pair."""
    idx=np.asarray(idx);n=len(idx);T=np.asarray(S)[np.ix_(idx,idx)]
    inside=np.zeros(n,bool);inside[0]=True;best=T[0].copy();frm=np.zeros(n,int);edges=[]
    for _ in range(n-1):
        out=~inside;c=np.where(out&(best==best[out].max()))[0]
        c=c[idx[frm[c]]==idx[frm[c]].max()];b=int(c[np.argmax(idx[c])]);a=int(frm[b])
        edges.append((T[a,b],int(idx[a]),int(idx[b])));inside[b]=True
        up=(T[b]>best)|((T[b]==best)&(idx[b]>idx[frm]));best[up]=T[b][up];frm[up]=b
    return edges

def _mst_weakest(N,idx):
    """Weakest link in the strongest chain holding a group together (maximum spanning tree), and the two parts it separates."""
    idx=list(idx);inside={idx[0]};edges=[]
    while len(inside)<len(idx):
        best=max(((N[a,b],a,b) for a in inside for b in idx if b not in inside));edges.append(best);inside.add(best[2])
    w,a,b=min(edges)
    # parts: remove the weakest edge, collect the side containing b
    adj={k:set() for k in idx}
    for e in edges:
        if e!=(w,a,b):adj[e[1]].add(e[2]);adj[e[2]].add(e[1])
    part={b};stack=[b]
    while stack:
        for y in adj[stack.pop()]:
            if y not in part:part.add(y);stack.append(y)
    return w,a,b,sorted(part)

def _ids(result,side,k):
    return result['coins'][result['sides'][side]['coins'][k]]['id']

def verdicts(result,side):
    """{frozenset(id_a,id_b): True (same die) / False (different dies)} as decided in the review."""
    return {frozenset(v['coins']):v['same'] for v in result['sides'][side].get('verdicts',[])}

def split_pair(result,side,a,b):
    """Split the die holding coins a and b into two: a's part and b's part. Every other coin joins the
    part it is most strongly linked to, growing both parts from a and b (strongest links first).
    Coins answered 'same die' stay with each other, and coins marked 'different' from a part never join it."""
    d,S,_=side_view(result,side);lab=d['labels'];idx=[k for k in range(len(lab)) if lab[k]==lab[a]]
    V=verdicts(result,side)
    def banned(k,part):return any(V.get(frozenset((_ids(result,side,k),_ids(result,side,m))))is False for m in part)
    A,B={a},{b};rest=set(idx)-A-B
    while rest:
        best=None
        for k in rest:
            for part,name in ((A,'A'),(B,'B')):
                if banned(k,part):continue
                v=max(1e6 if V.get(frozenset((_ids(result,side,k),_ids(result,side,m)))) else S[k,m] for m in part)
                if best is None or v>best[0]:best=(v,k,name)
        if best is None:
            k=rest.pop();(A if not banned(k,A) else B).add(k);continue
        _,k,name=best;(A if name=='A' else B).add(k);rest.discard(k)
    return sorted(A),sorted(B)

def verdict(result,side,a,b,same,merge_dies=True):
    """Record the reviewer's decision on a pair and apply it:
    - different dies, same group -> the group is split in two (see split_pair);
    - same die, different groups -> the two dies are merged (or only coin b moved, merge_dies=False).
    Returns a short description of what changed."""
    d=result['sides'][side];lab=d['labels'];ia,ib=_ids(result,side,a),_ids(result,side,b)
    vs=[v for v in d.get('verdicts',[]) if set(v['coins'])!={ia,ib}]
    vs.append(dict(coins=[ia,ib],same=bool(same)));d['verdicts']=vs
    if not same and lab[a]==lab[b]:
        A,B=split_pair(result,side,a,b);move(result,side,B,None)
        return f'Split into two dies: {len(A)} and {len(B)} coins.'
    if same and lab[a]!=lab[b]:
        if merge_dies:
            target,other=lab[a],lab[b];merge(result,side,target,other);return 'Merged the two dies.'
        move(result,side,[b],lab[a]);return 'Moved the coin into this die.'
    study.number(result)
    return 'Noted: same die.' if same else 'Noted: different dies.'

def same_group(result,cid):
    """Ids of all photos marked as one specimen with this coin (itself included), the kept coin first."""
    by={c['id']:c for c in result['coins'] if not c.get('removed')};root=by[cid].get('same_coin_as') or cid
    return [root]+[c['id'] for c in result['coins'] if not c.get('removed') and c.get('same_coin_as')==root and c['id']!=root]

def same_specimen(result,side,positions):
    """The coins at these positions (two or more) are photos of one coin: counted once, kept in the same dies on both
    sides, exported with one letter. Groups marked earlier are joined, in whatever order the coins were chosen.
    The kept coin is the one the first coin's group already keeps, else the first coin. Returns the ids of the group."""
    coins=result['coins'];by={c['id']:i for i,c in enumerate(coins) if not c.get('removed')}
    ids=[_ids(result,side,k) for k in positions];root=same_group(result,ids[0])[0];every=[root]
    if not coins[by[ids[0]]].get('same_coin_as') and len(same_group(result,ids[0]))==1:      # first coin has no group yet: keep a group another one has
        root=next((same_group(result,c)[0] for c in ids if len(same_group(result,c))>1),root);every=[root]
    for c in ids:every+=[x for x in same_group(result,c) if x not in every]
    for c in every:
        if c==root:coins[by[c]].pop('same_coin_as',None)
        else:coins[by[c]]['same_coin_as']=root
    for s,d in result['sides'].items():
        pos={coins[i]['id']:k for k,i in enumerate(d['coins'])};here=[c for c in every if c in pos]
        if len(here)<2:continue
        first=next((c for c in ids if c in pos),here[0]);target=d['labels'][pos[first]]
        forget(result,s,[(x,y) for n,x in enumerate(here) for y in here[n+1:]])
        for c in here:
            k=pos[c]
            if d['labels'][k]!=target:
                rest=[m for m,l in enumerate(d['labels']) if l==d['labels'][k] and m!=k];forget(result,s,cross(result,s,[k],rest,True))
                _uncheck(d,[d['labels'][k],target]);d['labels'][k]=target
            if c!=here[0]:d['verdicts'].append(dict(coins=[here[0],c],same=True))
        forget(result,s,cross(result,s,[pos[c] for c in here],[m for m,l in enumerate(d['labels']) if l==target],False))
    study.number(result);return every

def unmark_same(result,cid):
    """This photo is a coin of its own again. When it was the kept coin, the group goes on with the next photo."""
    g=same_group(result,cid);by={c['id']:c for c in result['coins'] if not c.get('removed')}
    by[cid].pop('same_coin_as',None)
    if g[0]==cid and len(g)>1:
        by[g[1]].pop('same_coin_as',None)
        for x in g[2:]:by[x]['same_coin_as']=g[1]
    study.number(result)

WEAK=60          # a coin of its own whose best match is below this has no real match: in the answers given in ten studies
                 # about 1 in 10 such pairs was the same die. Listed apart, folded, and not counted as something to do.
AHEAD=1.5         # a strong match has this many times the matches of the next best die
_called={}
def called_off(result,side):
    """True when 'strong' cannot be trusted on this side of this study: more than 1 in 20 of the pairs you answered at that
    level were different dies (some bronzes with a simple design match well between different dies)."""
    d=result['sides'][side];V=[v for v in d.get('verdicts',[]) if not v.get('auto')]
    key=(id(d['scores']),hash(tuple(d['labels'])),hash(tuple((*v['coins'],bool(v['same'])) for v in V)))
    if _called.get(side,(None,))[0]==key:return _called[side][1]
    S=np.asarray(d['scores']);L=np.asarray(d['labels']);pos={result['coins'][i]['id']:k for k,i in enumerate(d['coins'])};n=no=0
    for v in V:
        if v['coins'][0] not in pos or v['coins'][1] not in pos:continue
        a,b=pos[v['coins'][0]],pos[v['coins'][1]]
        if bool(v['same'])!=bool(L[a]==L[b]):continue          # the coins were moved after the answer
        x,y=_ahead(S,L,a,L[b])
        if x>=WEAK and x>=AHEAD*y:n+=1;no+=not v['same']
    out=no>max(1,.05*n);_called[side]=(key,out);return out
def _ahead(S,L,k,label):
    """Best match of coin k with the die, and with the next best die."""
    row=np.array(S[k],float);row[k]=0;m=L==label;return float(row[m].max(initial=0)),float(row[~m].max(initial=0))
def level(result,side,k,label):
    """How well coin k fits a die, against the next best die: (word, matches, next best die or None, its matches, called off).
    Measured on 3,179 answers in ten studies: 'strong' 99 % same die, 'possible' about 1 in 3 or 4,
    'weak' fewer than 1 in 10. A fixed number does not work: in some types different dies share hundreds of matches."""
    d=result['sides'][side];S=np.asarray(d['scores']);L=np.asarray(d['labels']);v,y=_ahead(S,L,k,label)
    row=np.array(S[k],float);row[k]=0;row[L==label]=-1;to=int(L[int(row.argmax())]) if y>0 else None
    if v<WEAK:return 'none',v,to,y,False
    if v>=AHEAD*y:off=called_off(result,side);return ('possible' if off else 'strong'),v,to,y,off
    return ('possible' if v>=1.2*y else 'weak'),v,to,y,False

def duplicates(result,factor=4.):
    """Pairs of photos that are probably the same coin: far stronger agreement than any two coins of one
    die normally show, on both sides. {(i,j): (obverse score, reverse score)} by coin index."""
    if not ('obv' in result['sides'] and 'rev' in result['sides']):return {}
    lim={};sc={}
    for s,d in result['sides'].items():
        S=np.array(d['scores']);lim[s]=max(800.,factor*float(np.median(S.max(1)))) if len(S) else 1e9
        sc[s]=(S,{i:k for k,i in enumerate(d['coins'])})
    out={};S,pos=sc['obv']
    for a,b in zip(*np.where(np.triu(S>=lim['obv'],1))):
        i,j=result['sides']['obv']['coins'][a],result['sides']['obv']['coins'][b]
        R,rp=sc['rev']
        if i in rp and j in rp and R[rp[i],rp[j]]>=lim['rev']:out[(i,j)]=(float(S[a,b]),float(R[rp[i],rp[j]]))
    return out

def suggestions(result,side,limit=40):
    """Places where the automatic grouping may be wrong, most likely first (rules checked on a verified set of 82 coins):
    - a coin left on its own: its closest die is suggested (most split dies show up this way);
    - a die held together by one link much weaker than usual: it may be two dies;
    - a coin that matches another die about as well as its own: a possible missed match."""
    d,S,N=side_view(result,side);lab=np.array(d['labels']);g=groups(result,side);out=[]
    V=verdicts(result,side)
    chains={l:_mst_edges(S,idx) for l,idx in g.items() if len(idx)>1}
    usual=float(np.median([min(e)[0] for e in chains.values()])) if chains else 100.
    ids_=[result['coins'][i]['id'] for i in d['coins']];pos_={c:k for k,c in enumerate(ids_)}
    # dies ruled out for a coin ('different' answers), and pairs of dies ruled out for each other
    no_coin={};no_dies=set()
    for v in d.get('verdicts',[]):
        if v['same'] or v['coins'][0] not in pos_ or v['coins'][1] not in pos_:continue
        a,b=pos_[v['coins'][0]],pos_[v['coins'][1]]
        no_coin.setdefault(a,set()).add(int(lab[b]));no_coin.setdefault(b,set()).add(int(lab[a]));no_dies.add(frozenset((int(lab[a]),int(lab[b]))))
    for l,idx in g.items():
        if len(idx)!=1:continue
        k=idx[0];row=S[k].copy();row[k]=-1;j=int(row.argmax())
        if row[j]<20:continue
        if frozenset((ids_[k],ids_[j])) in V:
            # its best match was answered already: offer the next die not ruled out, if that link is a solid one
            # (before, a lone coin was only ever shown against its single best match)
            j=next((int(m) for m in np.argsort(-row)[:60] if int(lab[m]) not in no_coin.get(k,()) and frozenset((ids_[k],ids_[int(m)])) not in V),None)
            if j is None or row[j]<max(20.,.5*usual):continue
        out.append(dict(kind='coin',coin=k,to=int(lab[j]),strength=round(float(row[j]/usual),2),coins=(k,j),score=float(row[j])))
    # Possibly the same die: two dies joined by links as strong as links inside a die (300+ matches is the same die
    # in 95-100% of pairs of a verified study), unless a pair between them was answered 'different'.
    T=max(usual,300.);xa,xb=np.where(np.triu((S>=T)&(lab[:,None]!=lab[None]),1));pairs_={}
    for a,b in zip(xa,xb):
        key=frozenset((int(lab[a]),int(lab[b])));p=pairs_.setdefault(key,[0,0.,None]);p[0]+=1
        if S[a,b]>p[1]:p[1]=float(S[a,b]);p[2]=(int(a),int(b))
    for key,(cnt,best_,(a,b)) in pairs_.items():
        if key in no_dies or frozenset((ids_[a],ids_[b])) in V:continue
        if len(g[int(lab[a])])<len(g[int(lab[b])]):a,b=b,a                       # the bigger die first
        out.append(dict(kind='dies',coin=a,to=int(lab[b]),coins=(a,b),links=cnt,score=best_,strength=2.6+min(.09,cnt/1000)+min(.009,best_/1e6)))
    for l,edges in chains.items():
        # Walk the die's chain of links from the weakest: each pair the reviewer confirms as the same die
        # is proven, and the next weak link is offered. Links that are already proven through other confirmed
        # pairs, and links as strong as a typical die link (1.5x), need no check, so the walk ends there.
        started=any(V.get(frozenset((_ids(result,side,a),_ids(result,side,b)))) is True for _,a,b in edges)
        idx=g[l];root={k:k for k in idx}
        def find(k):
            while root[k]!=k:root[k]=root[root[k]];k=root[k]
            return k
        for x in idx:
            for y in idx:
                if x<y and V.get(frozenset((_ids(result,side,x),_ids(result,side,y)))) is True:root[find(x)]=find(y)
        todo=[(w,a,b) for w,a,b in sorted(edges) if w<1.5*usual and find(a)!=find(b)]   # strong or proven links need no check
        if todo and (started or todo[0][0]<.35*usual):         # once a die is being checked, walk its whole chain
            w,a,b=todo[0]
            out.append(dict(kind='split',label=int(l),strength=round(float(1-w/usual),2)+(2 if started else 0),coins=(a,b),left=len(todo)))   # a die you are part-way through stays at the top
    # Possible missed match: a coin in a die of several coins that matches a coin of another die at least 0.8x as
    # well as its best partner at home. Calibrated on a verified set of 848 coins: this list held 9 of the
    # 11 misplaced reverse coins among 15 suggestions, and raised nothing false on the obverses.
    for l,idx in g.items():
        if len(idx)<2:continue
        for k in idx:
            own=[m for m in idx if m!=k];bi=S[k,own].max();row=S[k].copy();row[idx]=-1;j=int(row.argmax())
            if row[j]>=20 and row[j]>=.8*bi:out.append(dict(kind='missed',coin=k,to=int(lab[j]),strength=round(float(row[j]/(bi+1)),2),coins=(k,j)))
    coins=result['coins'];pos={i:k for k,i in enumerate(d['coins'])}
    for (i,j),(so,sr) in duplicates(result).items():
        ci,cj=coins[i],coins[j]
        if ci.get('same_coin_as')==cj['id'] or cj.get('same_coin_as')==ci['id'] or (ci.get('same_coin_as') and ci.get('same_coin_as')==cj.get('same_coin_as')):continue
        if frozenset((ci['id'],cj['id'])) in V or i not in pos or j not in pos:continue
        out.append(dict(kind='dup',coin=pos[i],to=int(lab[pos[j]]),strength=3.,coins=(pos[i],pos[j])))
    ids=[coins_[i]['id'] for i in d['coins']] if (coins_:=result['coins']) else []
    for cid in result.get('new_review',[]):
        if cid not in ids:continue
        k=ids.index(cid);row=S[k].copy();row[k]=-1
        if len(row)<2:continue
        j=int(row.argmax())
        if frozenset((cid,ids[j])) in V:continue
        out.append(dict(kind='new',coin=k,to=int(lab[j]),coins=(k,j),strength=2.8,placed=bool(lab[k]==lab[j]),score=float(row[j])))
    for cid in result.get('swap_suggest',[]):
        i=next((j for j,c in enumerate(coins) if c['id']==cid),None)
        if i is not None and i in pos and not coins[i].get('swapped'):out.append(dict(kind='swap',coin=pos[i],to=int(lab[pos[i]]),strength=2.5,coins=(pos[i],pos[i])))
    checked=set(d.get('checked',[]))
    def decided(h):
        a,b=h['coins'];return h['kind'] in ('coin','missed') and frozenset((_ids(result,side,a),_ids(result,side,b))) in V
    # Check automatic joins: pairs the app joined by itself (Accept strong matches), and pairs your folder names say
    # are one die ('same obv die …' / 'same rev die …'), until you have looked at them and answered.
    for v in d.get('verdicts',[]):
        if v.get('auto') and v['coins'][0] in pos_ and v['coins'][1] in pos_:
            a,b=pos_[v['coins'][0]],pos_[v['coins'][1]];out.append(dict(kind='check',coin=a,to=int(lab[b]),coins=(a,b),strength=2.9,why='joined automatically'))
    for a,b,f in folder_pairs(result,side,S):
        if frozenset((ids_[a],ids_[b])) not in V:out.append(dict(kind='check',coin=a,to=int(lab[b]),coins=(a,b),strength=2.9,why=f'folder “{f}”'))
    # Answers that disagree with the dies as they are now
    for a,b,said in conflicts(result,side):
        out.append(dict(kind='conflict',coin=a,to=int(lab[b]),coins=(a,b),said=said,strength=3.05))
    # Asked to check: pairs you were not sure about, or put on the list on request (d['ask']: [{coins: [id, id], why}]), until answered
    asked=set()
    for q in d.get('ask',[]):
        x,y=q['coins']
        if x in pos_ and y in pos_ and frozenset((x,y)) not in V:
            a,b=pos_[x],pos_[y];asked.add(frozenset((a,b)));out.append(dict(kind='ask',coin=a,to=int(lab[b]),coins=(a,b),strength=3.1,why=q.get('why','')))
    out=[h for h in out if h['kind']=='ask' or frozenset(h['coins']) not in asked]       # a pair is listed once
    out=[h for h in out if h['kind'] in ('ask','conflict','dup','swap','new','dies','check') or (not decided(h) and not ({h['label']} if h['kind']=='split' else {int(lab[h['coin']]),h['to']})&checked)]
    # a new coin is listed once, not again as a singleton; coins with no real match go to a list of their own
    fresh={h['coin'] for h in out if h['kind']=='new'};out=[h for h in out if not (h['kind']=='coin' and h['coin'] in fresh)]
    seen=set(d.get('alone_ok',[]))
    for h in out:
        if h['kind'] in ('new','coin') and not h.get('placed') and h['score']<WEAK:h['kind']='weak'
    out=[h for h in out if h['kind']!='weak' or ids_[h['coin']] not in seen]
    out.sort(key=lambda s:-s['strength']);return out[:limit]

# ---------------------------------------------------------------- strong matches, accepted in one go
STRONG=400        # matches. In the answers given so far (two large studies, both sides) every one of 335 pairs with
                  # 400+ matches was judged 'same die' (and 96 of 97 with 300-400).

def strong_limit(result,side):
    """(limit, same, different): matches needed for a strong match on this side of this study, and how many pairs you
    judged at or above it. 400, unless more than 1 in 100 of your answers there were 'different': then just above the
    strongest pair you called different (bronzes with a simple design reach 400+ between different dies)."""
    d=result['sides'][side];S=np.asarray(d['scores']);pos={result['coins'][i]['id']:k for k,i in enumerate(d['coins'])};A=[]
    for v in d.get('verdicts',[]):
        if not v.get('auto') and v['coins'][0] in pos and v['coins'][1] in pos:A.append((float(S[pos[v['coins'][0]],pos[v['coins'][1]]]),bool(v['same'])))
    hi=[s for s,x in A if s>=STRONG];no=[s for s,x in A if s>=STRONG and not x];T=STRONG
    if len(no)>.01*len(hi):T=int(np.ceil(max(no)*1.05/10)*10)
    return T,sum(1 for s,x in A if s>=T and x),sum(1 for s,x in A if s>=T and not x)

def strong(result,side,T=None):
    """Joins the match scores alone make near-certain: pairs of dies linked by a pair of coins with T+ matches,
    unless a 'different' answer stands between the two dies. Strongest first. Each item:
    dict(kind='place' (a lone coin goes into a die) | 'join' (two dies become one), a, b (positions of the strongest
    pair; a is in the bigger die), links (pairs with T+ matches), score, default (ticked to begin with))."""
    T=T or strong_limit(result,side)[0]
    d,S,_=side_view(result,side);lab=np.array(d['labels']);g=groups(result,side)
    ids=[result['coins'][i]['id'] for i in d['coins']];pos={c:k for k,c in enumerate(ids)};no=set()
    for v in d.get('verdicts',[]):
        if not v['same'] and v['coins'][0] in pos and v['coins'][1] in pos:no.add(frozenset((int(lab[pos[v['coins'][0]]]),int(lab[pos[v['coins'][1]]]))))
    xa,xb=np.where(np.triu((S>=T)&(lab[:,None]!=lab[None]),1));P={}
    for a,b in zip(xa,xb):
        key=frozenset((int(lab[a]),int(lab[b])));p=P.setdefault(key,[0,0.,None]);p[0]+=1
        if S[a,b]>p[1]:p[1]=float(S[a,b]);p[2]=(int(a),int(b))
    out=[]
    for key,(cnt,best,(a,b)) in P.items():
        if key in no:continue
        if len(g[int(lab[a])])<len(g[int(lab[b])]):a,b=b,a
        lone=len(g[int(lab[b])])==1
        # two dies of several coins each held by a single strong pair: listed, but left unticked
        out.append(dict(kind='place' if lone else 'join',a=a,b=b,links=cnt,score=best,default=lone or cnt>=2))
    out.sort(key=lambda h:(h['kind']!='place',-h['score']));seen=set();keep=[]
    for h in out:
        # a lone coin goes to its strongest die only: its weaker links to other dies must not join those dies through it
        if h['kind']=='place':
            if h['b'] in seen or h['a'] in seen:continue
            seen.add(h['b'])
        keep.append(h)
    return keep

def accept(result,side,items):
    """Apply strong joins: the smaller die goes into the bigger one, and the strongest pair is recorded as an
    automatic 'same die' answer (auto=True). An item is skipped when it would bring together two dies that a
    'different' answer keeps apart (possible once earlier items of the list have joined dies). Returns (applied, skipped)."""
    d=result['sides'][side];ids=[result['coins'][i]['id'] for i in d['coins']];pos={c:k for k,c in enumerate(ids)}
    done=skipped=0;vs=d.setdefault('verdicts',[])
    for h in items:
        lab=d['labels'];la,lb=lab[h['a']],lab[h['b']]
        if la==lb:done+=1;continue                                    # already together through an earlier item
        apart=any(not v['same'] and v['coins'][0] in pos and v['coins'][1] in pos and {lab[pos[v['coins'][0]]],lab[pos[v['coins'][1]]]}=={la,lb} for v in vs)
        if apart:skipped+=1;continue
        pair={ids[h['a']],ids[h['b']]};vs[:]=[v for v in vs if set(v['coins'])!=pair]
        vs.append(dict(coins=[ids[h['a']],ids[h['b']]],same=True,auto=True))
        _uncheck(d,[la,lb]);d['labels']=[la if l==lb else l for l in lab];done+=1
    study.number(result);return done,skipped

_KEEP=('labels','checked','verdicts','best','ask','alone_ok')       # what a decision can change on a side
def snapshot(result):
    """The decisions of a study (dies, numbers, answers, marks, lists), to put back with restore()."""
    import copy
    return dict(sides={s:{k:copy.deepcopy(d[k]) for k in _KEEP if k in d} for s,d in result['sides'].items()},
                top={k:copy.deepcopy(result[k]) for k in ('numbers','numbers_max','alignments','swap_suggest','new_review') if k in result},
                same={c['id']:c['same_coin_as'] for c in result['coins'] if c.get('same_coin_as')},
                coins={s:list(d['coins']) for s,d in result['sides'].items()})

def fits(result,snap):
    """False when coins were added or removed since the snapshot."""
    return snap['coins']=={s:list(d['coins']) for s,d in result['sides'].items()}

def restore(result,snap):
    """False (nothing changed) when coins were added or removed since the snapshot."""
    import copy
    if not fits(result,snap):return False
    for s,x in snap['sides'].items():
        d=result['sides'][s]
        for k in _KEEP:
            if k in x:d[k]=copy.deepcopy(x[k])
            else:d.pop(k,None)
    for k in ('numbers','numbers_max','alignments','swap_suggest','new_review'):
        if k in snap['top']:result[k]=copy.deepcopy(snap['top'][k])
        else:result.pop(k,None)
    for c in result['coins']:
        c.pop('same_coin_as',None)
        if c['id'] in snap['same']:c['same_coin_as']=snap['same'][c['id']]
    study.number(result);return True

FOLDER_SIDE=re.compile(r'same\s+(obv|obvs|obverse|rev|revs|reverse)\s+die',re.I)

def folder_pairs(result,side,S=None):
    """Pairs your folders say share a die on this side: coins in one folder named like 'same rev die 1' or
    'same obv die 2' (a plain 'same die' folder does not say which side, so it is not used). Each coin is paired
    with the coin of its folder that matches the rest best. Returns [(position a, position b, folder name)]."""
    d=result['sides'][side];pos={i:k for k,i in enumerate(d['coins'])};by={}
    for i,c in enumerate(result['coins']):
        if c.get('removed') or i not in pos:continue
        p=c.get('source',{}).get(side) or c.get('files',{}).get('photo')
        if not p:continue
        f=os.path.dirname(p);m=FOLDER_SIDE.search(os.path.basename(f))
        if m and ('obv' if m[1].lower().startswith('o') else 'rev')==side:by.setdefault(f,[]).append(pos[i])
    S=np.asarray(d['scores']) if S is None else S;out=[]
    for f,ks in sorted(by.items()):
        if len(ks)<2:continue
        ref=max(ks,key=lambda k:S[k,ks].sum())
        out+=[(ref,k,os.path.basename(f)) for k in ks if k!=ref]
    return out
