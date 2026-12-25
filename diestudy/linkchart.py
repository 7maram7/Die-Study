"""Die-link chart and die statistics, following W. W. Esty, 'The Theory of Linkage', NC 1990.

- Standard linkage diagram: obverse dies along the bottom, reverse dies along the top, a line for every
  observed pair (Esty §2). The obverse dies stand in the order of the Sequence page, in every picture; the links alone
  do not prove which end is earlier.
- Rectangular ('diagonal') table (Esty §6, Fig. 9): obverses as rows, reverses as columns, coin counts in the cells.
- Die counts, estimated original dies (Esty 2011 geometric model), coverage, and warnings when the
  sample is too thin for the estimate (Albarède et al. 2021)."""
from pathlib import Path
import math,csv
from xml.sax.saxutils import escape as _x
from collections import Counter,defaultdict
from . import sequence,network,stages,states,naming

def _key(name):
    return [int(x) if x.isdigit() else x for x in name.replace('.',' ').split()]

def pairs(result):
    """{(obverse number, reverse number): coin count} for coins with both sides grouped."""
    c=Counter()
    for coin in result['coins']:
        if coin.get('same_coin_as'):continue      # another photo of a coin already counted
        if coin.get('obverse') and coin.get('reverse'):c[(str(coin['obverse']),coin['reverse'])]+=1
    return c

def estimate(n,d):
    """Original number of dies, Esty's geometric model (2011; his formula (4) with p = 1, which equals
    formula (1)): e = n*d / (n - d), n coins, d dies observed. None when every coin is from a different die."""
    if not d or n<=d:return None
    return n*d/(n-d)

def interval(e,n):
    """Approximate 95% range for the original number of dies (Esty 2006, formula 4):
    e + (2e/n)^2 +/- (2e/n)*sqrt(2e). Esty: numismatic samples are not truly random, so read it as a rough range."""
    if not e or not n:return None
    a=(2*e/n)**2;b=(2*e/n)*math.sqrt(2*e);return max(0,e+a-b),e+a+b

def coverage_interval(n,d1,d2):
    """95% range for the coverage (Esty 2006, formula 5): C +/- (2/n)*sqrt(d1 + 2*d2 - d1^2/n). Needs n of about 30+."""
    if not n or n<30:return None
    c=1-d1/n;v=d1+2*d2-d1*d1/n
    if v<0:return None
    w=2/n*math.sqrt(v);return max(0.,c-w),min(1.,c+w)

def frequencies(counts):
    """Dies known from 1, 2, 3, 4 and 5+ coins (Esty asks for these to be reported, singletons and doubletons above all)."""
    f=Counter(min(v,5) for v in counts.values());return [f.get(k,0) for k in (1,2,3,4,5)]

def chains(p):
    """Groups of dies joined by shared dies (connected parts of the die-link diagram): list of (obverses, reverses), largest first."""
    par={}
    def find(x):
        while par.setdefault(x,x)!=x:par[x]=par[par[x]];x=par[x]
        return x
    for o,r in p:par[find(('o',o))]=find(('r',r))
    g=defaultdict(lambda:[set(),set()])
    for o,r in p:k=find(('o',o));g[k][0].add(o);g[k][1].add(r)
    return sorted(((len(a),len(b)) for a,b in g.values()),key=lambda t:-(t[0]+t[1]))

def coverage(n,d1):
    """Share of the original coin output struck by dies that are in the sample: C = 1 - d1/n (Esty)."""
    return 1-d1/n if n else None

def reliability(n,d,d1):
    """Plain-language warnings on how far the estimate can be trusted (Callataÿ 1995; Esty 2011;
    Albarède et al. 2021: early die failure makes singletons common even in thorough samples)."""
    if not d:return []
    notes=[];r=n/d
    if n<=d:notes.append('every coin is from a different die, so no estimate is possible')
    elif r<3:notes.append(f'only {r:.1f} coins per die: estimates are unreliable below about 3')
    if d1/d>=.3:notes.append(f'{d1/d:.0%} of dies are known from one coin: many dies probably broke early, so the estimate is rough')
    c=coverage(n,d1)
    if c is not None and c<.5:notes.append(f'the sample covers only about {c:.0%} of the output: many dies are still missing')
    return notes

def stats(result):
    coins=[c for c in result['coins'] if not c.get('same_coin_as')]      # each coin once, however many photos
    obs=Counter(str(c['obverse']) for c in coins if c.get('obverse'))
    revs=Counter(c['reverse'] for c in coins if c.get('reverse'))
    no,nr=sum(obs.values()),sum(revs.values());do,dr=len(obs),len(revs)
    so,sr=sum(1 for v in obs.values() if v==1),sum(1 for v in revs.values() if v==1)
    eo,er=estimate(no,do),estimate(nr,dr)
    p=pairs(result);links=defaultdict(set)
    for o,r in p:links[r].add(o)
    co,cr=coverage(no,so),coverage(nr,sr)
    d2o,d2r=sum(1 for v in obs.values() if v==2),sum(1 for v in revs.values() if v==2)
    ch=chains(p)
    return dict(coins=len([c for c in coins if c.get('source')]),obverse_dies=do,reverse_dies=dr,
                coins_per_obverse=round(no/do,2) if do else None,coins_per_reverse=round(nr/dr,2) if dr else None,
                obverse_singletons=so,reverse_singletons=sr,
                observed_ratio=round(dr/do,2) if do and dr else None,
                estimated_obverse_dies=round(eo) if eo else None,estimated_reverse_dies=round(er) if er else None,
                estimated_ratio=round(er/eo,2) if eo and er else None,
                obverse_coverage=round(co,2) if co is not None else None,reverse_coverage=round(cr,2) if cr is not None else None,
                obverse_warnings=reliability(no,do,so),reverse_warnings=reliability(nr,dr,sr),
                obverse_range=interval(eo,no),reverse_range=interval(er,nr),
                obverse_coverage_range=coverage_interval(no,so,d2o),reverse_coverage_range=coverage_interval(nr,sr,d2r),
                obverse_freq=frequencies(obs),reverse_freq=frequencies(revs),
                chains=len(ch),largest_chain=ch[0] if ch else None,
                pairs=len(p),linked_reverses=sorted([r for r,o in links.items() if len(o)>1],key=_key))

# ---------------------------------------------------------------- the picture: one order for every view
def plan(result,obs=None,shared=False):
    """What the diagonal table and the diagram show, by die label. Rows are the obverse dies in the order of the Sequence page
    (obs: only the chains these belong to), columns the reverse dies by the middle of their use. shared: leave out reverse dies
    found with one obverse only. -> rows, cols, links {(o, r): coins}, use {r: [(row, coins)]}, cuts [(row, column) where a chain
    starts], hidden {o: reverse dies left out}, none (nothing is shared, so everything is shown after all)"""
    P=sequence.links(result);out=dict(rows=[],cols=[],links={},use={},cuts=[],hidden={},none=False)
    for co,_ in sequence.chains(P):
        if obs is not None and not obs&set(co):continue
        sub=sequence.only(P,co);order=sequence.ordered_chain(result,co,sub);at={o:i+len(out['rows']) for i,o in enumerate(order)};use=defaultdict(list)
        for (o,r),v in sub.items():use[r].append((at[o],v))
        if shared:
            alone={r for r in use if len(use[r])<2}
            if len(alone)==len(use):continue                     # a chain without any shared reverse die
            for (o,r) in sub:
                if r in alone:out['hidden'][o]=out['hidden'].get(o,0)+1
            use={r:u for r,u in use.items() if r not in alone}
        if out['rows']:out['cuts'].append((len(out['rows']),len(out['cols'])))
        mid=lambda r:(sum(i*v for i,v in use[r])/sum(v for _,v in use[r]),min(use[r])[0],r)
        out['rows']+=order;out['cols']+=sorted(use,key=mid);out['use'].update({r:sorted(u) for r,u in use.items()});out['links'].update({k:v for k,v in sub.items() if k[1] in use})
    if shared and not out['rows']:return dict(plan(result,obs),none=True)
    return out

def short(result):
    """{'o12': '7', 'r5': '2.1'}: the number of every die as it is written in the study."""
    return network.numbers(result)

def settle(want,step,top=None):
    """Places as near as possible to where each one wants to be, in the same order and at least `step` apart (between 0 and top)."""
    blocks=[]
    for i,w in enumerate(want):
        blocks.append([w-i*step,1])
        while len(blocks)>1 and blocks[-2][0]>blocks[-1][0]:
            x,n=blocks.pop();y,m=blocks[-1];blocks[-1]=[(x*n+y*m)/(n+m),n+m]
    lo=0 if top is not None else -1e18;hi=max(0,top-(len(want)-1)*step) if top is not None else 1e18;out=[]
    for x,n in blocks:out+=[min(hi,max(lo,x))]*n
    return [x+i*step for i,x in enumerate(out)]

def spots(pl):
    """Diagram: where the dies stand from left to right, in steps of one reverse die. -> {r: x}, {o: x}, width"""
    xr={r:float(j) for j,r in enumerate(pl['cols'])};by=defaultdict(list)
    for (o,r),v in pl['links'].items():by[o].append(xr[r])
    last=0
    want=[]
    for o in pl['rows']:last=sum(by[o])/len(by[o]) if by[o] else last;want.append(last)
    x=settle(want,1.);lo=min([0]+x);xr={r:v-lo for r,v in xr.items()};xo={o:v-lo for o,v in zip(pl['rows'],x)}
    return xr,xo,max(list(xr.values())+list(xo.values()),default=0)

def arrows(result,rows):
    """What the Stages page says about the order: [(obverse die, [reverse dies of one stage], [reverse dies of the next])].
    A reverse die found in two stages of the obverse die tells nothing and is left out."""
    out=[]
    for o in rows:
        e=stages.entry(result,o)
        if not stages.sorted_places(e):continue
        idx=states.members(result,o);ids=[result['coins'][i]['id'] for i in idx];st=stages.summary(e,ids)['stage'];at=defaultdict(set)
        for i,c in zip(idx,ids):
            r=result['coins'][i].get('die',{}).get('rev')
            if r is not None and c in st:at[int(r)].add(st[c])
        by=defaultdict(list)
        for r,s in at.items():
            if len(s)==1:by[min(s)].append(r)
        k=sorted(by);out+=[(o,sorted(by[a]),sorted(by[b])) for a,b in zip(k,k[1:])]
    return out
def nearest(A,B,x):
    """The pair of reverse dies an arrow is drawn between: the two that stand closest."""
    q=[(abs(x[a]-x[b]),a,b) for a in A for b in B if a in x and b in x];return min(q)[1:] if q else None

def geometry(result,step=44,height=260,margin=40,obs=None,shared=False):
    pl=plan(result,obs,shared);xr,xo,w=spots(pl);X=lambda v:margin+v*step;top,bottom=margin+14,height-margin-14;n=short(result)
    return dict(width=max(int(w*step+2*margin),300),height=height,top=top,bottom=bottom,reverses=[(n[f'r{r}'],X(x)) for r,x in xr.items()],obverses=[(n[f'o{o}'],X(x)) for o,x in xo.items()],
                lines=[(X(xr[r]),top,X(xo[o]),bottom,v) for (o,r),v in pl['links'].items()],hidden=[(X(xo[o]),v) for o,v in pl['hidden'].items()] if not pl['none'] else [],
                arrows=[(X(xr[q[0]]),X(xr[q[1]])) for _,A,B in arrows(result,pl['rows']) if (q:=nearest(A,B,xr))])

def svg(result,path,type_name=None,obs=None,shared=False):
    t=type_name or result['name'];g=geometry(result,obs=obs,shared=shared);s=stats(result);W,H=g['width'],g['height']+130
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Helvetica, Arial, sans-serif">',
         f'<rect width="{W}" height="{H}" fill="white"/>','<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L10 5L0 10z" fill="#1c2227"/></marker></defs>',
         f'<text x="40" y="24" font-size="15" font-weight="bold">{_x(str(t))} — die links</text>']
    for x1,y1,x2,y2,v in g['lines']:out.append(f'<line x1="{x1:.1f}" y1="{y1+6}" x2="{x2:.1f}" y2="{y2-6}" stroke="#8d97a0" stroke-width="{1.2+min(v,6)*.5}"/>')
    for x1,x2 in g['arrows']:y=g['top']+8;out.append(f'<path d="M{x1:.1f} {y}Q{(x1+x2)/2:.1f} {y+34} {x2:.1f} {y}" fill="none" stroke="#1c2227" stroke-width="2" marker-end="url(#a)"/>')
    for r,x in g['reverses']:out.append(f'<text x="{x:.1f}" y="{g["top"]}" font-size="11" text-anchor="middle">{_x(str(r))}</text>')
    for o,x in g['obverses']:out.append(f'<text x="{x:.1f}" y="{g["bottom"]+12}" font-size="12" font-weight="bold" text-anchor="middle">{_x(naming.tag("obv",o))}</text>')
    for x,n in g['hidden']:out.append(f'<text x="{x:.1f}" y="{g["bottom"]+25}" font-size="10" fill="#5f6a73" text-anchor="middle">+{n}</text>')
    y=g['height']+26
    for line in summary_lines(s)+([ARROW_NOTE] if g['arrows'] else []):out.append(f'<text x="40" y="{y}" font-size="11" fill="#333">{_x(line)}</text>');y+=16
    out.append('</svg>');Path(path).write_text('\n'.join(out),encoding='utf-8');return path
ARROW_NOTE='Arrows: from the reverse die used first to the one used later, as the changes on their obverse die show (Stages).'

# ---------------------------------------------------------------- the diagonal table as a picture
def grid_svg(result,path,title='',obs=None,shared=False):
    pl=plan(result,obs,shared);n=short(result);cw,ch,x0=24,16,58;y0=74 if title else 40;R,C=len(pl['rows']),len(pl['cols']);W,H=x0+C*cw+20,y0+R*ch+20
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="Helvetica, Arial, sans-serif">','<rect width="100%" height="100%" fill="white"/>']
    if title:out.append(f'<text x="16" y="28" font-size="17" font-weight="bold" fill="#1f2a36">{_x(str(title))}</text>')
    for i,o in enumerate(pl['rows']):y=y0+i*ch;out.append(f'<line x1="{x0}" y1="{y}" x2="{x0+C*cw}" y2="{y}" stroke="#eceff2"/><text x="{x0-6}" y="{y+ch-4.5}" font-size="10" text-anchor="end">{_x(naming.tag("obv",n[f"o{o}"]))}</text>')
    for j,r in enumerate(pl['cols']):out.append(f'<text x="{x0+j*cw+cw/2}" y="{y0-6}" font-size="{10 if len(n[f"r{r}"])<5 else 8}" text-anchor="middle" fill="#5f6a73">{_x(n[f"r{r}"])}</text>')
    for i,j in pl['cuts']:out.append(f'<path d="M{x0} {y0+i*ch}H{x0+C*cw}M{x0+j*cw} {y0}V{y0+R*ch}" stroke="#b9c2c8" fill="none"/>')
    po={o:i for i,o in enumerate(pl['rows'])};pr={r:j for j,r in enumerate(pl['cols'])}
    for (o,r),v in pl['links'].items():
        x,y=x0+pr[r]*cw,y0+po[o]*ch;out.append(f'<rect x="{x+1}" y="{y+1}" width="{cw-2}" height="{ch-2}" rx="2" fill="{DARK if v>1 else PALE}"/><text x="{x+cw/2}" y="{y+ch-4.5}" font-size="10" text-anchor="middle" fill="{"white" if v>1 else "#1c2227"}">{v}</text>')
    out.append('</svg>');Path(path).write_text('\n'.join(out),encoding='utf-8');return path
DARK,PALE='#1e7e64','#8fc7b7'

def grid_png(result,path,title='',obs=None,shared=False):
    from PIL import Image,ImageDraw
    pl=plan(result,obs,shared);n=short(result);R,C=len(pl['rows']),len(pl['cols']);k=max(4,min(56,int(9000/max(1,C)),int(9000/max(1,R*.7))));cw,ch=k,max(4,int(k*.68));big=ch>=13
    f=network._font(ch*.62);x0=int(max([f.getlength(naming.tag('obv',n[f'o{o}'])) for o in pl['rows']]+[40]))+16 if big else 30;y0=(70 if title else 24)+(ch if big else 0)
    im=Image.new('RGB',(x0+C*cw+30,y0+R*ch+30),'white');d=ImageDraw.Draw(im)
    if title:d.text((20,16),str(title),font=network._font(30,True),fill='#1f2a36')
    for i,o in enumerate(pl['rows']):
        if big or i%10==0:d.line((x0,y0+i*ch,x0+C*cw,y0+i*ch),fill='#eceff2')
        if big:d.text((x0-8,y0+i*ch+ch/2),naming.tag('obv',n[f'o{o}']),font=f,fill='#1f2a36',anchor='rm')
    if big:
        for j,r in enumerate(pl['cols']):d.text((x0+j*cw+cw/2,y0-6),n[f'r{r}'],font=network._font(min(ch*.62,cw*1.5/max(1,len(n[f'r{r}'])))),fill='#5f6a73',anchor='ms')
    for i,j in pl['cuts']:d.line((x0,y0+i*ch,x0+C*cw,y0+i*ch),fill='#b9c2c8');d.line((x0+j*cw,y0,x0+j*cw,y0+R*ch),fill='#b9c2c8')
    po={o:i for i,o in enumerate(pl['rows'])};pr={r:j for j,r in enumerate(pl['cols'])};g=1 if big else 0
    for (o,r),v in pl['links'].items():
        x,y=x0+pr[r]*cw,y0+po[o]*ch;d.rectangle((x+g,y+g,x+cw-1-g,y+ch-1-g),fill=DARK if v>1 else PALE)
        if big:d.text((x+cw/2,y+ch/2),str(v),font=f,fill='white' if v>1 else '#1c2227',anchor='mm')
    im.save(path,dpi=(300,300));return path

def summary_lines(s,crossings=None):
    """The summary a die study publishes: counts, frequency table, estimates with ranges, coverage, link structure, cautions."""
    pct=lambda v:f'{v:.0%}' if v is not None else '?'
    rng=lambda r:f' (95% range {round(r[0]):,}–{round(r[1]):,})' if r else ''
    crg=lambda r:f' (range {r[0]:.0%}–{r[1]:.0%})' if r else ''
    fo,fr=s['obverse_freq'],s['reverse_freq']
    lines=[f"{s['coins']:,} coins · {s['obverse_dies']:,} obverse dies · {s['reverse_dies']:,} reverse dies · {s['pairs']:,} die combinations",
           f"Coins per die: {s['coins_per_obverse']} obverse, {s['coins_per_reverse']} reverse · {s['observed_ratio']} reverse dies per obverse die",
           f"Dies known from 1 / 2 / 3 / 4 / 5+ coins:   obverse {' / '.join(map(str,fo))}   ·   reverse {' / '.join(map(str,fr))}"]
    est=[]
    if s['estimated_obverse_dies']:est.append(f"obverse about {s['estimated_obverse_dies']:,}{rng(s['obverse_range'])}")
    if s['estimated_reverse_dies']:est.append(f"reverse about {s['estimated_reverse_dies']:,}{rng(s['reverse_range'])}")
    if est:lines.append('Estimated original dies (Esty): '+';  '.join(est))
    lines.append(f"Coverage (share of the output struck by dies in the sample): obverse {pct(s['obverse_coverage'])}, reverse {pct(s['reverse_coverage'])}")
    if s['largest_chain']:
        lo,lr=s['largest_chain'];lines.append(f"Die-link chains: {s['chains']:,} · the largest joins {lo:,} obverse and {lr:,} reverse dies · {len(s['linked_reverses']):,} reverse dies were used with more than one obverse die")
    for side in ('obverse','reverse'):
        if s[side+'_warnings']:lines.append(f"Caution ({side}): "+'; '.join(s[side+'_warnings'])+'.')
    lines.append('Ranges assume a random sample; auction and collection samples are not, so treat them as rough (Esty 2006).')
    return lines

def table(result,path,obs=None,shared=False):
    """Esty's rectangular diagram as a spreadsheet: obverse rows, reverse columns, coin counts, in the order of the Sequence page."""
    pl=plan(result,obs,shared);n=short(result)
    with open(path,'w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f);w.writerow(['Obverse \\ Reverse']+[n[f'r{r}'] for r in pl['cols']])
        for o in pl['rows']:w.writerow([n[f'o{o}']]+[pl['links'].get((o,r),'') for r in pl['cols']])
    return path
