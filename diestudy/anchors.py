"""Keeps what the user said about a die attached to the die's COINS.

Placements, 'which came first' answers, timelines and the network layout name dies by an internal label. A label can
change (dies merged, a study regrouped), and then the placements would silently belong to another die. So the study also
stores, for every label that is mentioned somewhere, the coins that die had; follow() moves each mention to the die
that holds most of those coins today."""
from collections import Counter

def _dies(result,side):
    """{label: set of coin ids}, {coin id: label} as the dies are now."""
    d=result['sides'].get(side)
    if not d:return {},{}
    g={};at={}
    for i,l in zip(d['coins'],d['labels']):
        c=result['coins'][i]['id'];g.setdefault(int(l),set()).add(c);at[c]=int(l)
    return g,at

def mentioned(result):
    """The labels that stored placements and answers refer to: {'obv': set, 'rev': set}."""
    m={'obv':set(),'rev':set()}
    for k,a in result.get('states',{}).items():
        m['obv'].add(int(k));m['rev']|={int(v) for c in a.get('constraints',[]) for v in c}
    m['obv']|={int(k) for k in result.get('small_states',{})}|{int(k) for k,a in result.get('stages',{}).items() if a};m['rev']|={int(k) for k,a in result.get('stages_rev',{}).items() if a}
    q=result.get('sequence',{})
    m['obv']|={int(v) for x in q.get('rules',[]) for v in x}|{int(x) for x in q.get('flip',[])}
    m['obv']|={int(v) for x in q.get('moves',[]) for v in x if v is not None}
    for x in q.get('fresh',[]):m['rev'].add(int(x['rev']));m['obv']|={int(x['a']),int(x['b'])}
    m['obv']|={int(x['obv']) for x in q.get('type_fresh',[])}
    for k in result.get('network',{}).get('pos',{}):m['obv' if k[0]=='o' else 'rev'].add(int(k[1:]))
    return m

def home(coins,at):
    """The die that now holds most of these coins (at least half of those still in the study), or None."""
    n=Counter(at[c] for c in coins if c in at)
    if not n:return None
    l,v=min(n.items(),key=lambda t:(-t[1],t[0]));return l if v*2>=sum(n.values()) else None

def _uniq(L):return [list(x) for x in dict.fromkeys(tuple(x) for x in L)]

def move(result,to):
    """Rewrite every mention: to = {'obv': {old label: new label}, 'rev': {...}}."""
    O=lambda l:to.get('obv',{}).get(int(l),int(l));R=lambda l:to.get('rev',{}).get(int(l),int(l))
    st=result.get('states')
    if st:
        new={}
        for k,a in st.items():
            a['constraints']=_uniq([R(x),R(y)] for x,y in a.get('constraints',[]) if R(x)!=R(y));n=str(O(k))
            # two timelines on one die (merged): keep the one with more of the user's placements
            if n not in new or len(a['constraints'])>len(new[n]['constraints']):new[n]=a
        result['states']=new
    if result.get('small_states'):
        new={}
        for k,a in result['small_states'].items():
            n=str(O(k))
            if n not in new or len(a.get('order',[]))>len(new[n].get('order',[])):new[n]=a
        result['small_states']=new
    for book,T in (('stages',O),('stages_rev',R)):
        if not result.get(book):continue
        new={}
        for k,a in result[book].items():
            n=str(T(k));b=new.get(n)
            if b and a:        # two dies became one: keep the sorting of both; of two 'no change', the bigger half's (the rest counts as new coins)
                P=b.get('places',[])+a.get('places',[]);new[n]={'places':P} if P else max(a,b,key=lambda x:len(x.get('none',[])))
            else:new[n]=b or a
        result[book]=new
    q=result.get('sequence')
    if q:
        q['rules']=_uniq([O(x),O(y)] for x,y in q.get('rules',[]) if O(x)!=O(y));q['flip']=sorted({O(x) for x in q.get('flip',[])})
        if 'moves' in q:q['moves']=[[O(d),*[None if v is None or O(v)==O(d) else O(v) for v in (a,b)]] for d,a,b in q['moves']]
        out={}
        for x in q.get('fresh',[]):
            y=dict(x,rev=R(x['rev']),a=O(x['a']),b=O(x['b']),first=None if x.get('first') is None else O(x['first']))
            if y['a']!=y['b']:out[(y['rev'],frozenset((y['a'],y['b'])))]=y
        if 'fresh' in q:q['fresh']=list(out.values())
        out={}
        for x in q.get('type_fresh',[]):y=dict(x,obv=O(x['obv']));out[(y['obv'],frozenset((y['a'],y['b'])))]=y
        if 'type_fresh' in q:q['type_fresh']=list(out.values())
    p=result.get('network',{}).get('pos')
    if p:result['network']['pos']={k[0]+str(O(k[1:]) if k[0]=='o' else R(k[1:])):v for k,v in p.items()}

def follow(result,gone=True):
    """Move mentions whose die has another label now. gone=False (while a study is open) leaves mentions of a die that was
    just merged away alone, so Undo brings them back untouched; they move when the study is opened again.
    gone={'obv': labels, 'rev': labels}: of the dies that are gone, only these (the ones an Undo has just taken away)."""
    A=result.get('anchors') or {};M=mentioned(result);to={}
    for s in ('obv','rev'):
        g,at=_dies(result,s);an=dict(A.get(s,{}))
        if s=='obv':       # studies from before anchors: a timeline lists its own coins
            for k,a in result.get('states',{}).items():
                if a.get('members'):an.setdefault(str(k),a['members'])
        t={}
        for l in M[s]:
            c=an.get(str(l))
            if not c or (l not in g and not (l in gone.get(s,()) if isinstance(gone,dict) else gone)):continue
            if l in g and 2*len(g[l]&set(c))>=sum(1 for x in c if x in at):continue        # still the same die
            h=home(c,at)
            if h is not None and h!=l:t[l]=h
        if t:to[s]=t
    if to:
        move(result,to)
        for s,t in to.items():
            if s in A:A[s]={k:v for k,v in A[s].items() if int(k) not in t}
    return to

def remember(result):
    """Note the coins of every die that is mentioned (called at each save)."""
    follow(result,gone=False);M=mentioned(result);old=result.get('anchors') or {};new={}
    for s in ('obv','rev'):
        g,_=_dies(result,s);new[s]={str(l):sorted(g[l]) if l in g else old.get(s,{}).get(str(l)) for l in sorted(M[s])}
        new[s]={k:v for k,v in new[s].items() if v}
    result['anchors']=new
