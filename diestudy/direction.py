"""Which way does a die-link chain run? A reverse die shared by two obverse dies wears, cracks and clogs as it
is used, so it looks fresher on the coins struck first. The reviewer compares the shared reverse die on the
two obverse dies and says which side is fresher; the answers orient the chains in the Sequence view."""
from collections import defaultdict
import itertools
import numpy as np
from . import sequence

def items(result):
    """Every (chain, shared reverse die, obverse a, obverse b) to compare, in chain order."""
    p=sequence.links(result);out=[]
    for obs,revs in sequence.chains(p):
        if len(obs)<2:continue
        sub={k:v for k,v in p.items() if k[0] in set(obs)};order=sequence.auto_order(obs,sub);pos={o:i for i,o in enumerate(order)}
        by_r=defaultdict(list)
        for (o,rv) in sub:by_r[rv].append(o)
        for rv,os_ in sorted(by_r.items(),key=lambda t:min(pos[o] for o in t[1])):
            for a,b in itertools.combinations(sorted(os_,key=lambda o:pos[o]),2):
                out.append(dict(chain=obs,rev=rv,a=a,b=b))
    return out

def coins_with(result,obv,rev):
    """Coin indices struck with this pair of dies (each specimen once), clearest photo first."""
    ids=[i for i,c in enumerate(result['coins']) if not c.get('removed') and not c.get('same_coin_as')
         and c.get('die',{}).get('obv')==obv and c.get('die',{}).get('rev')==rev]
    d=result['sides']['rev'];S=np.array(d['scores']);pos={i:k for k,i in enumerate(d['coins'])}
    same=[pos[i] for i,c in enumerate(result['coins']) if c.get('die',{}).get('rev')==rev and i in pos]
    def clear(i):
        k=pos.get(i);return float(np.mean([S[k,m] for m in same if m!=k])) if k is not None and len(same)>1 else 0
    return sorted(ids,key=lambda i:-clear(i))

def answers(result):
    return sequence.state(result).setdefault('fresh',[])

def answer(result,rev,a,b,first,same=False):
    """first: the obverse die whose coins show the reverse die fresher (struck first), or None = can't tell.
    same=True: the reverse die looks equally worn with both obverse dies, so they were used at the same time."""
    L=[x for x in answers(result) if not (x['rev']==rev and {x['a'],x['b']}=={a,b})]
    L.append(dict(rev=int(rev),a=int(a),b=int(b),first=None if first is None else int(first),same=bool(same)))
    sequence.state(result)['fresh']=L;orient(result)

def given(result,rev,a,b):
    for x in answers(result):
        if x['rev']==rev and {x['a'],x['b']}=={a,b}:return x
    return None

def orient(result):
    """Turn each chain so that, by majority of the answers, the fresher side comes first (left).
    Returns {chain min obverse: (votes for, votes against)}."""
    p=sequence.links(result);st=sequence.state(result);flip=set(st.get('flip',[]));out={}
    for obs,revs in sequence.chains(p):
        if len(obs)<2:continue
        sub={k:v for k,v in p.items() if k[0] in set(obs)};order=sequence.auto_order(obs,sub);pos={o:i for i,o in enumerate(order)}
        fw=bw=0
        for x in answers(result):
            if x['first'] is None or x['a'] not in pos or x['b'] not in pos:continue
            other=x['b'] if x['first']==x['a'] else x['a']
            if pos[x['first']]<pos[other]:fw+=1
            else:bw+=1
        k=min(obs);out[k]=(fw,bw)
        if fw!=bw:
            if bw>fw:flip.add(k)
            else:flip.discard(k)
    st['flip']=sorted(flip);return out

# ---------------------------------------------------------------- types sharing an obverse die
import os
def coin_type(result,c):
    """The type of a coin: the first folder under the photo folder (e.g. 'Type 2' from 'Type 2/...')."""
    p=c.get('source',{}).get('obv') or c.get('source',{}).get('rev') or ''
    try:rel=os.path.relpath(p,result['folder'])
    except ValueError:return None
    top=rel.split(os.sep)[0]
    return top.split()[0] if os.sep in rel else None

def type_items(result):
    """Every obverse die struck for more than one type, with each pair of those types."""
    by=defaultdict(lambda:defaultdict(list))
    for i,c in enumerate(result['coins']):
        if c.get('removed') or c.get('same_coin_as') or 'obv' not in c.get('die',{}):continue
        t=coin_type(result,c)
        if t:by[c['die']['obv']][t].append(i)
    out=[]
    for o,ts in by.items():
        if len(ts)<2:continue
        for a,b in itertools.combinations(sorted(ts),2):out.append(dict(obv=o,a=a,b=b,coins_a=ts[a],coins_b=ts[b]))
    return sorted(out,key=lambda x:(x['a'],x['b'],x['obv']))

def clearest(result,side,idx):
    """Coins, clearest photo first (strongest average match with the others of the same die)."""
    d=result['sides'][side];S=np.array(d['scores']);pos={i:k for k,i in enumerate(d['coins'])}
    ks=[pos[i] for i in idx if i in pos]
    def v(i):
        k=pos.get(i);return float(np.mean([S[k,m] for m in ks if m!=k])) if k is not None and len(ks)>1 else 0
    return sorted(idx,key=lambda i:-v(i))

def type_answers(result):return sequence.state(result).setdefault('type_fresh',[])
def type_given(result,obv,a,b):
    for x in type_answers(result):
        if x['obv']==obv and {x['a'],x['b']}=={a,b}:return x
    return None
def type_answer(result,obv,a,b,first,same=False):
    L=[x for x in type_answers(result) if not (x['obv']==obv and {x['a'],x['b']}=={a,b})]
    L.append(dict(obv=int(obv),a=a,b=b,first=first,same=bool(same)));sequence.state(result)['type_fresh']=L

def type_summary(result):
    """Plain lines, one for each pair of types: what the answers say about their order."""
    by=defaultdict(list)
    for x in type_answers(result):
        if x.get('same') or x['first']:by[tuple(sorted((x['a'],x['b'])))].append('same' if x.get('same') else x['first'])
    out=[]
    for (a,b),v in sorted(by.items()):
        na,nb,ns=v.count(a),v.count(b),v.count('same');n=len(v);top=max(na,nb,ns);of=f' ({top} of {n} answers)' if top<n else ''
        if [na,nb,ns].count(top)>1:out.append(f'{a} and {b}: your answers are split')
        elif top==ns:out.append(f'{a} and {b} at the same time'+of)
        else:out.append((f'{a} before {b}' if na>nb else f'{b} before {a}')+of)
    return out
