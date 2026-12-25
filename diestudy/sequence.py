"""Die-link sequence: the most likely order in which the obverse dies were used, from the die links alone.

Dies that share reverse dies were in use at about the same time, so within each chain of linked dies the
obverse dies are put in the order that keeps every reverse die's use as continuous as possible
(Esty's 'fewest discontinuous uses'). Links give the order but not its direction: the user can flip a chain,
and placements the user makes are kept as rules, like in Die order."""
from collections import defaultdict
import heapq,itertools,os,re,hashlib
import numpy as np

def links(result):
    """{(obverse label, reverse label): coins} using die labels (stable when dies are renumbered)."""
    c=defaultdict(int)
    for coin in result['coins']:
        if coin.get('same_coin_as') or coin.get('removed'):continue
        d=coin.get('die',{})
        if 'obv' in d and 'rev' in d:c[(int(d['obv']),int(d['rev']))]+=1
    return dict(c)

def chains(p):
    """Linked groups: list of (obverse labels, reverse labels), largest first."""
    par={}
    def find(x):
        while par.setdefault(x,x)!=x:par[x]=par[par[x]];x=par[x]
        return x
    for o,r in p:par[find(('o',o))]=find(('r',r))
    g=defaultdict(lambda:(set(),set()))
    for o,r in p:k=find(('o',o));g[k][0].add(o);g[k][1].add(r)
    return sorted(((sorted(a),sorted(b)) for a,b in g.values()),key=lambda t:(-len(t[0])-len(t[1]),t[0][0]))

def breaks(order,p):
    """Discontinuous uses: for every reverse die, the gaps in the run of obverse dies it was used with."""
    pos={o:i for i,o in enumerate(order)};use=defaultdict(list)
    for o,r in p:
        if o in pos:use[r].append(pos[o])
    return sum(max(v)-min(v)+1-len(v) for v in use.values() if len(v)>1)

def exact_orders(obs,p,limit=8):
    """For chains of up to `limit` obverse dies: every order with the fewest breaks (one of each mirror pair).
    Returns (best orders, breaks), or None when the chain is too big to try every order."""
    obs=list(obs)
    if len(obs)>limit:return None
    sub={k:v for k,v in p.items() if k[0] in set(obs)};best=None;out=[]
    for perm in itertools.permutations(obs):
        if perm[0]>perm[-1]:continue
        b=breaks(perm,sub)
        if best is None or b<best:best=b;out=[list(perm)]
        elif b==best:out.append(list(perm))
    return out,best

def certainty(orders):
    """Neighbour pairs found in every best order: the parts of the order the links fix."""
    if not orders:return set()
    pairs=[{frozenset(x) for x in zip(o,o[1:])} for o in orders]
    return set.intersection(*pairs)

def auto_order(obs,p):
    ex=exact_orders(obs,p)
    if ex:return ex[0][0]
    return _spectral(obs,p)

def _spectral(obs,p):
    """Spectral seriation (Fiedler vector of the shared-reverse graph), then local moves that reduce breaks."""
    obs=list(obs)
    if len(obs)<3:return obs
    ix={o:i for i,o in enumerate(obs)};n=len(obs);by_r=defaultdict(list)
    for (o,r),v in p.items():
        if o in ix:by_r[r].append(ix[o])
    W=np.zeros((n,n))
    for os_ in by_r.values():
        for a in os_:
            for b in os_:
                if a!=b:W[a,b]+=1
    L=np.diag(W.sum(1))-W
    try:
        w,v=np.linalg.eigh(L);f=v[:,1]
    except np.linalg.LinAlgError:f=np.arange(n)
    order=[obs[i] for i in np.argsort(f,kind='stable')]
    sub={k:v for k,v in p.items() if k[0] in ix}
    best=breaks(order,sub)
    for _ in range(3):                                 # move single dies where they reduce breaks
        improved=False
        for o in list(order):
            i=order.index(o);rest=order[:i]+order[i+1:]
            cand=min(((breaks(rest[:j]+[o]+rest[j:],sub),abs(j-i),j) for j in range(max(0,i-8),min(len(rest),i+8)+1)))
            if cand[0]<best:order=rest[:cand[2]]+[o]+rest[cand[2]:];best=cand[0];improved=True
        if not improved or n>250:break
    return order

def with_rules(order,rules):
    """Bend the automatic order to keep every placement the user made (rule (a, b): a before b)."""
    auto={o:i for i,o in enumerate(order)};after={o:[] for o in order};need={o:0 for o in order}
    for a,b in rules:
        if a in auto and b in auto:after[a].append(b);need[b]+=1
    h=[(auto[o],o) for o in order if need[o]==0];heapq.heapify(h);out=[]
    while h:
        _,o=heapq.heappop(h);out.append(o)
        for b in after[o]:
            need[b]-=1
            if need[b]==0:heapq.heappush(h,(auto[b],b))
    return out+[o for o in order if o not in out]

def state(result):
    return result.setdefault('sequence',{'rules':[],'flip':[],'cache':{}})

def only(p,obs):
    """The links of one chain."""
    s=set(obs);return {k:v for k,v in p.items() if k[0] in s}

def _cache_key(p):
    # keyed by the links themselves: when a coin moves to another die the order is worked out again
    return 'v3|'+hashlib.sha1(repr(sorted((int(o),int(r_)) for o,r_ in p)).encode()).hexdigest()[:16]
def known(result,p):return _cache_key(p) in state(result).get('cache',{})
def learn(result,p,order):state(result).setdefault('cache',{})[_cache_key(p)]=[int(o) for o in order]

def ordered_chain(result,obs,p):
    """Final order of one chain (p: the links of this chain only): cached automatic order, then the chain's direction, then the user's rules."""
    st=state(result);c=st.setdefault('cache',{});key=_cache_key(p)
    if key not in c:
        for k in [k for k in c if not k.startswith('v3|')]+list(c)[:max(0,len(c)-200)]:c.pop(k,None)     # old entries
        c[key]=auto_order(obs,p)
    order=list(c[key])
    if min(obs) in st.get('flip',[]):order=order[::-1]
    order=with_rules(order,[tuple(x) for x in st.get('rules',[])])       # studies from before Dec 23 2026
    for die,after,before in st.get('moves',[]):                            # the user's drags, one after the other: exactly where they were dropped
        if die not in order or (after not in order and before not in order):continue
        order.remove(die);order.insert(order.index(after)+1 if after in order else order.index(before),die)
    return order

def fresh_rules(result):
    """'Which came first?' answers as rules (a before b), by majority for each pair of obverse dies."""
    v={}
    for x in state(result).get('fresh',[]):
        if x.get('first') is None:continue
        a=x['first'];b=x['b'] if a==x['a'] else x['a'];k=(min(a,b),max(a,b))
        v[k]=v.get(k,0)+(1 if a==k[0] else -1)
    return [k if n>0 else (k[1],k[0]) for k,n in v.items() if n!=0]

def place(result,die,before=None,after=None):
    """The user dropped `die` between two others (None at an end). Dropped again: only the last place counts."""
    n=lambda x:None if x is None else int(x)
    st=state(result);st['moves']=[m for m in st.get('moves',[]) if m[0]!=int(die)]+[[int(die),n(after),n(before)]]

def placed(result):
    st=state(result);return {int(v) for r in st.get('rules',[]) for v in r}|{m[0] for m in st.get('moves',[])}

def clear(result,obs):
    st=state(result);obs=set(obs);st['rules']=[x for x in st.get('rules',[]) if not obs&set(x)];st['moves']=[m for m in st.get('moves',[]) if m[0] not in obs]

def flip(result,obs):
    st=state(result);k=min(obs);f=set(st.get('flip',[]));f^={k};st['flip']=sorted(f)

def folder_name(result,side,label):
    """The die's name in the user's own folders (e.g. Type 2-Ob 7), from its coins' file paths; None if unclear."""
    pat=r'([\w.]+-Ob [\d.]*\d)' if side=='obv' else r'([\w.]+-Re [\d.]*\d)'
    d=result['sides'][side];votes={}
    for i,l in zip(d['coins'],d['labels']):
        if l!=label:continue
        p=result['coins'][i].get('source',{}).get(side,'')
        m=[re.search(pat+'$',x) for x in p.split(os.sep)[:-1]];m=[x for x in m if x]
        if not m:
            b=os.path.basename(p);mm=re.match(r'(.+?-Ob [\d.]*\d)\s*:\s*(.+?-Re [\d.]*\d)',b)
            if mm:m=[None];n=mm[1] if side=='obv' else mm[2]
            else:continue
        else:n=m[-1][1]
        votes[n]=votes.get(n,0)+1
    return max(votes,key=votes.get) if votes else None
