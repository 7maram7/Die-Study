"""A die study: photos -> coins -> pair scores -> die groups -> numbered obverse/reverse dies.

Everything the review app needs is saved in <output>/study.json; photos are only read."""
from pathlib import Path
import json,re,time,string,os,hashlib,shutil,threading,functools
import cv2
import numpy as np
from . import images,features,match,group,anchors

ALL_PAIRS_LIMIT=1200      # above this many coins, only shortlisted pairs are compared in detail
SHORTLIST_K=60            # partners per coin kept by the shortlist
LABEL=re.compile(r'^.*?-Ob \S+ : .*?-Re \S+? ?(?=\S+$)')

Cancelled=match.Cancelled

# Background jobs change the study (coins added, compared again, swapped) while the window is in use: each change is made
# whole while holding this, and the window holds it while it draws, so it never sees half of one.
CHANGE=threading.RLock()
def whole(f):
    @functools.wraps(f)
    def g(*a,**k):
        with CHANGE:return f(*a,**k)
    return g

def coin_id(path):
    """Stable id from the file name: drops a die-study label prefix and a trailing o/r side letter."""
    stem=Path(path).stem
    new=re.sub(r'^.*?-Ob [^:]+ : .*?-Re \S+?[a-z]? ','',stem)
    if new==stem:new=re.sub(r'^.*?-Ob [^:]+ : .*?-Re\s+','',stem)      # label without a reverse number: 'Type 1-Ob 3 : Type 2-Re coin-2248'
    stem=new.strip()
    if images.side_hint(path) and re.search(r'\d[or]$',stem,re.I):stem=stem[:-1]
    return stem

def collect(folder,layout='Auto',left=None):
    """Group files into coins, subfolders included. A dedicated side crop (OBVs/REVs, ...o/...r) wins over a pair photo.
    left: a list that gets (coin id, photo left out, photo used) where two photos have one name in different folders."""
    coins={}
    for p in images.scan(folder):
        cid=coin_id(p);c=coins.setdefault(cid,{'id':cid,'files':{}})
        hint=images.side_hint(p) if layout=='Auto' else None
        k=hint or 'photo';old=c['files'].get(k)
        if hint or not old:c['files'][k]=str(p)
        if old and left is not None:left.append((cid,old,str(p)) if hint else (cid,str(p),old))
    return [coins[k] for k in sorted(coins)]

def normalized(s):
    """Scores relative to each coin's own three best links: worn or dark coins are not penalized."""
    s=np.array(s,float);np.fill_diagonal(s,0)
    q=np.sort(s,1)[:,-3:].mean(1)+1e-6
    return 1000*s/np.sqrt(q[:,None]*q[None])

class Progress:
    """Work of a new study kept on this Mac while it runs, so Pause (or quitting) loses at most a minute:
    Start again with the same photos and save place continues where it stopped. Kept in the Die Study cache
    (not on Google Drive) and deleted when the study is finished."""
    EVERY=60
    def __init__(self,out):
        self.dir=features.cache_dir()/'progress'/hashlib.sha256(str(Path(out).resolve()).encode()).hexdigest()[:16]
        self.t={}
    def load(self,name,fp):
        try:
            with np.load(self.dir/f'{name}.npz') as z:
                if str(z['fp'])==fp:return {k:z[k] for k in z.files}
        except (OSError,ValueError,KeyError):pass
        return None
    def save(self,name,fp,force=False,**arrays):
        if not force and time.time()-self.t.get(name,0)<self.EVERY:return
        try:
            self.dir.mkdir(parents=True,exist_ok=True);tmp=self.dir/f'{name}.tmp.npz'
            np.savez(tmp,fp=np.array(fp),**arrays);os.replace(tmp,self.dir/f'{name}.npz');self.t[name]=time.time()
        except OSError:pass
    def clear(self):shutil.rmtree(self.dir,ignore_errors=True)

DEFAULT_SPEED=dict(read=.04,short=.01,pair=.011,swap_frac=.15)   # seconds per unit on an M-series Mac (measured Dec 2026)

class Tracker:
    """One progress for a whole new study, measured in expected seconds rather than per step, so the bar moves
    evenly and 'time left' covers everything still to do. Work is counted in units with a cost each:
    read = one coin side read from a photo (cached sides cost nothing), short = one coin shortlisted,
    pair = one pair of coin sides compared (the comparisons and the swapped-sides check are both pairs).
    Costs start from the speeds measured in earlier studies (speed, kept in the settings) and follow the speed
    measured in this run. overall(part number 0-2, part name, what now, seconds left, seconds elapsed)."""
    PARTS=('Reading photos','Comparing coins','Final check')
    def __init__(self,overall,speed):
        self.cb=overall or (lambda *a:None);self.speed=speed if speed is not None else {}
        self.plan={};self.meas={};self.cur=None;self.t=self.t0=time.time();self.shown=0;self.frac=None
    def spu(self,k):
        prior=self.speed.get(k,DEFAULT_SPEED[k]);m=self.meas.get(k)
        if not m or m[0]<=0:return prior
        W=20/prior                     # the earlier speed counts as 20 seconds of work
        return (prior*W+m[1])/(W+m[0])
    def set(self,phase,kind,total):self.plan[phase]=[kind,total,self.plan.get(phase,[0,0,0])[2]]
    def left(self):return sum(max(0,t-d)*self.spu(k) for k,t,d in self.plan.values())
    def tick(self,part,phase,done,what,measure=True,force=False):
        now=time.time();p=self.plan.get(phase)
        if p:
            du=done-p[2]
            if measure and self.cur==phase and du>0:m=self.meas.setdefault(p[0],[0.,0.]);m[0]+=du;m[1]+=now-self.t
            p[2]=done
        self.cur=phase if measure else None;self.t=now
        if force or now-self.shown>=.5:self.shown=now;self.cb(part,self.PARTS[part],what,self.left(),now-self.t0)
    def learn(self):
        """Keep this run's speeds for the next study's first estimate."""
        for k,(u,sec) in self.meas.items():
            if u>=50 and sec>=3:self.speed[k]=sec/u
        if self.frac is not None:        # share of coins that needed the swapped-sides check (averaged with earlier studies)
            self.speed['swap_frac']=(self.speed.get('swap_frac',DEFAULT_SPEED['swap_frac'])+self.frac)/2

def estimate(coins,layout='Auto',speed=None):
    """Seconds a new study of these coins will take on this Mac (photos read before cost nothing)."""
    v={**DEFAULT_SPEED,**(speed or {})};todo=0;per={'obv':0,'rev':0};t=0
    for c in coins:
        for s in per:
            src=c['files'].get(s) or c['files'].get('photo')
            if not src or (s not in c['files'] and layout=={'obv':'Reverse only','rev':'Obverse only'}[s]):continue
            per[s]+=1
            try:todo+=not features.stored(src,s,'Auto' if s in c['files'] else layout).exists()
            except OSError:pass
    for n in per.values():t+=(n*(n-1)//2 if n<=ALL_PAIRS_LIMIT else int(n*SHORTLIST_K*.8))*v['pair']+(n*v['short'] if n>ALL_PAIRS_LIMIT else 0)
    return t+todo*v['read']+v['swap_frac']*min(per.values())*(min(SWAP_K,per['obv'])+min(SWAP_K,per['rev']))*v['pair']

def _fp(*parts):return hashlib.sha256(json.dumps(parts,default=str).encode()).hexdigest()

def run(folder,out,name=None,layout='Auto',progress=None,cancel=None,overall=None,speed=None):
    say=progress or (lambda *a:None)
    T=Tracker(overall,speed)
    try:return _run(folder,out,name,layout,say,cancel,T)
    finally:T.learn()          # paused or finished: keep the speeds measured so far

def _run(folder,out,name,layout,say,cancel,T):
    def check():
        if cancel and cancel():raise Cancelled()
    t0=time.time();folder=str(Path(folder).resolve());out=Path(out)
    name=name or Path(folder).name
    T.tick(0,None,0,'Finding the photos',force=True)
    coins=collect(folder,layout);problems=[]
    if not coins:raise ValueError('there are no photos (jpg, png, tif, webp) in that folder.')
    out.mkdir(parents=True,exist_ok=True)
    sides={'obv':[],'rev':[]}      # per side: list of (coin index, features)
    singles=[]                     # photos of one coin whose side the folder/name does not say: placed at the end
    # the plan: coin sides still to read (not in the cache), pairs to compare on each side, swapped-sides check
    def cached(src,s,lay):
        try:return features.stored(src,s,lay).exists()
        except OSError:return True
    todo=0;per={'obv':0,'rev':0}
    for c in coins:
        for s in ('obv','rev'):
            src=c['files'].get(s) or c['files'].get('photo')
            if src:per[s]+=1;todo+=not cached(src,s,'Auto' if s in c['files'] else layout)
    def est_pairs(n):return n*(n-1)//2 if n<=ALL_PAIRS_LIMIT else int(n*SHORTLIST_K*.8)
    T.set('read','read',todo)
    for s in ('obv','rev'):
        if per[s]>ALL_PAIRS_LIMIT:T.set('short-'+s,'short',per[s])
        T.set('cmp-'+s,'pair',est_pairs(per[s]))
    T.set('swap','pair',int(T.speed.get('swap_frac',DEFAULT_SPEED['swap_frac'])*min(per.values())*(min(SWAP_K,per['obv'])+min(SWAP_K,per['rev']))))
    read=0
    for i,c in enumerate(coins):
        check();say('Reading coins',i+1,len(coins));T.tick(0,'read',read,f'{i+1:,} of {len(coins):,} photos')
        if layout=='Auto' and set(c['files'])=={'photo'}:
            try:one=not images.is_pair(c['files']['photo'])
            except Exception as e:problems.append(dict(coin=c['id'],side='',file=c['files']['photo'],problem=str(e)));continue      # damaged photo: listed, the study goes on
            if one:singles.append(i);continue
        need=[s for s in ('obv','rev') if s in c['files']] ;photo=c['files'].get('photo')
        got=None
        for s in ('obv','rev'):
            src=c['files'].get(s) or photo
            if not src:continue
            lay='Auto' if s in c['files'] else layout
            def load(src=src,s=s,lay=lay):
                nonlocal got
                if src==photo and s not in c['files']:
                    got=got or images.coins_in(src,'Pairs' if lay=='Auto' else lay)
                    if s not in got:raise ValueError('side not in photo')
                    return got[s]
                return images.coins_in(src,{'obv':'Obverse only','rev':'Reverse only'}[s])[s]
            try:
                read+=not cached(src,s,lay)
                f=features.load_or_extract(src,s,lay,load)
                c.setdefault('source',{})[s]=src;c.setdefault('layout',{})[s]=lay;sides[s].append((i,f))
            except Exception as e:problems.append(dict(coin=c['id'],side=s,file=src,problem=str(e)))
    if not singles and not any(sides.values()):raise ValueError(f"none of the {len(coins)} photo{'s' if len(coins)!=1 else ''} in that folder could be read ({problems[0]['problem'] if problems else 'unknown reason'}).")
    result=dict(name=name,folder=folder,layout=layout,coins=coins,problems=problems,sides={},device=features.device(),crop_version=CROP_VERSION)
    P=Progress(out);T.set('read','read',read);T.tick(0,'read',read,'photos read')
    for s,items in sides.items():
        n=len(items);T.set('cmp-'+s,'pair',est_pairs(n))
        if n==0:continue
        word='obverses' if s=='obv' else 'reverses'
        fp=_fp(s,layout,[(coins[i]['id'],coins[i]['source'][s],coins[i]['layout'][s],features.key(coins[i]['source'][s],s,coins[i]['layout'][s])) for i,_ in items])
        batch=match.Batch([f for _,f in items])
        if n<=ALL_PAIRS_LIMIT:pairs=[(i,j) for i in range(n) for j in range(i+1,n)]
        else:
            ck=P.load(f'shortlist-{s}',fp)
            if ck is not None:pairs=[tuple(map(int,x)) for x in ck['pairs']]
            else:
                say(f'Shortlisting {s}',0,n);T.set('short-'+s,'short',n)
                def sl(a,b):say(f'Shortlisting {s}',a,b);T.tick(1,'short-'+s,a,f'choosing which {word} to compare, {a:,} of {b:,}')
                pairs=sorted(match.shortlist([f for _,f in items],k=SHORTLIST_K,progress=sl,cancel=cancel))
                P.save(f'shortlist-{s}',fp,force=True,pairs=np.array(pairs,np.int32).reshape(-1,2))
        S=np.zeros((n,n),np.float32);rows={};finished=set()
        ck=P.load(f'compare-{s}',fp)
        if ck is not None and ck['S'].shape==S.shape:S=ck['S'].astype(np.float32);finished=set(int(x) for x in ck['rows'])
        for i,j in pairs:rows.setdefault(i,[]).append(j)
        done=0;T.set('short-'+s,'short',0) if n>ALL_PAIRS_LIMIT else None;T.set('cmp-'+s,'pair',len(pairs))
        keep=lambda force=False:P.save(f'compare-{s}',fp,force=force,S=S,rows=np.array(sorted(finished),np.int32))
        try:
            for i,js in rows.items():
                if i in finished:done+=len(js);T.tick(1,'cmp-'+s,done,'continuing where it stopped',measure=False);continue
                check();say('Comparing '+word,done,len(pairs));T.tick(1,'cmp-'+s,done,f'{word}: {done:,} of {len(pairs):,} pairs')
                for j,v in zip(js,batch.row(i,js)):S[i,j]=S[j,i]=v
                done+=len(js);finished.add(i);keep()
            keep(True)          # this side is complete: keep all of it
        except Cancelled:keep(True);raise
        del batch
        say('Grouping '+('obverses' if s=='obv' else 'reverses'),0,1)
        N=normalized(S)
        labels=group.label_propagation(N) if n>2 else np.arange(n)
        result['sides'][s]=dict(coins=[i for i,_ in items],labels=[int(l) for l in labels],scores=_table(S),pairs_compared=len(pairs))
    number(result);stamp(result)
    if singles:
        new=[dict(id=coins[i]['id'],files=dict(coins[i]['files'])) for i in singles]
        for i in singles:coins[i]['removed']=True;coins[i]['source']={}
        add_coins(result,new,say=say,cancel=cancel)
    # photos that look like they have obverse and reverse the wrong way round are only suggested (To Review)
    nside={s:len(d['coins']) for s,d in result['sides'].items()}
    def say2(w,i,n):
        say(w,i,n)
        if w.startswith('Checking for swapped'):
            cands=n//2;tot=cands*sum(min(SWAP_K,v) for v in nside.values());T.set('swap','pair',tot)
            T.frac=cands/max(1,min(nside.values()))
            T.tick(2,'swap',int(tot*i/max(1,n)),f'checking {cands:,} coins for swapped sides')
    T.set('swap','pair',0)          # replaced by the real number once the candidates are known
    result['swap_suggest']=detect_swaps(result,progress=say2,cancel=cancel,apply=False,store=P)
    if T.plan['swap'][1]==0 and len(nside)==2:T.frac=0.     # no coin needed the check this time
    result['seconds']=round(time.time()-t0,1)
    T.tick(2,None,0,'saving the study',force=True)
    save(result,out);P.clear();return result

@whole
def number(result,renumber=False):
    """Die numbers. A new study is numbered 1, 2, 3 ...: obverse dies largest first; reverse dies grouped by the
    obverse die most of their coins share (reverses of Ob 1 first, then Ob 2 ...), largest first within each group.
    From then on a die KEEPS its number (since Dec 22 2026): a new die gets the next number never used before
    (numbers_max), and the number of a die merged away stays empty. renumber=True closes the gaps, keeping the order."""
    coins=result['coins'];nums=result.setdefault('numbers',{'obv':{},'rev':{}})
    for c in coins:c['die']={}
    for s,d in result['sides'].items():
        for i,l in zip(d['coins'],d['labels']):coins[i]['die'][s]=l
    def members(s):
        m={}
        for i,l in zip(result['sides'][s]['coins'],result['sides'][s]['labels']):m.setdefault(l,[]).append(i)
        return m
    def old_rank(v):
        # earlier studies stored reverse numbers as [obverse, k]; keep their order
        return (v[0]*100000+v[1] if len(v)>1 else v[0]) if isinstance(v,list) else v
    top=result.setdefault('numbers_max',{})
    def assign(s,order,old):
        """{label: number} for the dies in this order."""
        if renumber or not old or any(isinstance(v,list) for v in nums[s].values()):
            top[s]=len(order);return {l:k for k,l in enumerate(order,1)}
        n=max([top.get(s,0)]+[int(v) for v in old.values()]);out={}
        for l in order:
            if l in old:out[l]=int(old[l])
            else:n+=1;out[l]=n
        top[s]=n;return out
    obnum={}
    if 'obv' in result['sides']:
        m=members('obv');old={int(k):old_rank(v) for k,v in nums['obv'].items()}
        order=sorted(m,key=lambda l:(old.get(l,1e12),-len(m[l]),min(coins[i]['id'] for i in m[l])))
        obnum=assign('obv',order,old);nums['obv']={str(l):v for l,v in obnum.items()}
    renum={};links={};parents={}
    if 'rev' in result['sides']:
        m=members('rev');old={int(k):old_rank(v) for k,v in nums['rev'].items()}
        for l,idx in m.items():
            votes={}
            for i in idx:
                o=coins[i]['die'].get('obv')
                if o is not None:votes[obnum[o]]=votes.get(obnum[o],0)+1
            parents[l]=max(votes,key=lambda k:(votes[k],-k)) if votes else 0
            if len(votes)>1:links[l]=sorted(votes)
        order=sorted(m,key=lambda l:(parents[l] or 1e9,old.get(l,1e12),-len(m[l]),min(coins[i]['id'] for i in m[l])))
        renum=assign('rev',order,old);nums['rev']={str(l):v for l,v in renum.items()}
    result['reverse_parent']={str(l):p for l,p in parents.items()}
    checked={s:set(d.get('checked',[])) for s,d in result['sides'].items()}
    for c in coins:
        d=c['die']
        c['obverse']=obnum.get(d.get('obv'))
        c['reverse']=str(renum[d['rev']]) if 'rev' in d else None
        c['die_link']=links.get(d.get('rev'))
        c['checked']=bool(d) and all(l in checked[s] for s,l in d.items())
    groups={}
    for c in coins:groups.setdefault((c['reverse'],c['obverse']) if c['reverse'] else ('ob',c['obverse']),[]).append(c)
    for g in groups.values():
        # photos marked as the same coin (e.g. sold twice) share their coin's letter
        roots=[c for c in sorted(g,key=lambda c:c['id']) if not c.get('same_coin_as')]
        for k,c in enumerate(roots):c['letter']=_letters(k)
        byid={c['id']:c for c in g}
        for c in g:
            if c.get('same_coin_as'):c['letter']=byid[c['same_coin_as']]['letter'] if c['same_coin_as'] in byid else _letters(len(roots))

def _letters(k):
    s='';k+=1
    while k:k,r=divmod(k-1,26);s=string.ascii_lowercase[r]+s
    return s

def _table(S):
    """A side's score table as kept in memory: float array, one decimal (studies saved before October 2026
    hold it in study.json as nested lists)."""
    return np.round(np.asarray(S,np.float64),1)

SCORES_KEEP=3             # older score-table files kept next to study.json (another computer may still be syncing)
_OLD_FORMAT=set()         # study folders opened from the old single-file format: backed up once before the first save

def save(result,out):
    """study.json holds everything except the score tables, which go to 'scores-<fingerprint>.npz' next to it and
    are written only when they change (they were 80 MB of the JSON in a 2,800-coin study, rewritten on every click).
    study.json names its table file, so a copy whose files are only half synced is noticed instead of mixing
    old scores with new dies."""
    anchors.remember(result)
    out=Path(out);tabs={s:np.rint(np.asarray(d['scores'],np.float64)*10).astype(np.int32) for s,d in result['sides'].items()}
    h=hashlib.sha256()
    for s in sorted(tabs):h.update(f'{s}{tabs[s].shape}'.encode());h.update(tabs[s].tobytes())
    name=f'scores-{h.hexdigest()[:16]}.npz';f=out/name
    key=str(out.resolve())
    if key in _OLD_FORMAT:
        old=out/'study.json'
        if old.exists():
            keep=Path(os.environ.get('DIESTUDY_STATE',Path.home()/'Library/Application Support/Die Study'))/'Backups'
            keep.mkdir(parents=True,exist_ok=True);shutil.copy2(old,keep/f"{result.get('name','study')} {time.strftime('%Y-%m-%d %H.%M')} study.json")
        _OLD_FORMAT.discard(key)
    if not f.exists():
        tmp=out/(name+'.tmp.npz');np.savez_compressed(tmp,**tabs);os.replace(tmp,f)
    doc=dict(result,scores_file=name);doc['sides']={s:{k:v for k,v in d.items() if k!='scores'} for s,d in result['sides'].items()}
    p=out/'study.json';tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(doc));tmp.replace(p)
    old=sorted((x for x in out.glob('scores-*.npz') if x.name!=name),key=lambda x:x.stat().st_mtime,reverse=True)
    for x in old[SCORES_KEEP:]:
        try:x.unlink()
        except OSError:pass

def _swap_prefix(x,old,new):
    if isinstance(x,str):return new+x[len(old):] if x==old or x.startswith(old+os.sep) else x
    if isinstance(x,list):return [_swap_prefix(v,old,new) for v in x]
    if isinstance(x,dict):return {_swap_prefix(k,old,new):_swap_prefix(v,old,new) for k,v in x.items()}
    return x

def relocate(r,out):
    """Photo paths are stored in full. When the study is opened on another computer (or the folders moved),
    find the photo folder again next to the study and rewrite the paths in memory. Returns True if changed."""
    old=r.get('folder')
    if not old or Path(old).exists():return False
    sample=[]
    for c in r['coins'][:200]:
        for f in c.get('files',{}).values():
            if f.startswith(old+os.sep):sample.append(os.path.relpath(f,old))
        if len(sample)>=20:break
    if not sample:return False
    out=Path(out).resolve();cands=[out.parent,out]+list(out.parent.parents)[:4]
    # Google Drive: the same folder under this computer's Drive (the part after 'My Drive…' stays the same)
    parts=Path(old).parts;k=next((j for j,x in enumerate(parts) if x.startswith('My Drive')),None)
    if k is not None:
        tail=Path(*parts[k+1:]) if k+1<len(parts) else Path('.');home=Path.home()
        roots=[p for p in home.glob('My Drive*')]+[p for p in (home/'Library/CloudStorage').glob('*/My Drive')]
        cands+=[d/tail for d in roots]
    return try_folder(r,old,cands,sample)

def try_folder(r,old,cands,sample=None):
    """Use the first candidate folder that holds most of the study's photos (checked on a sample)."""
    if sample is None:
        sample=[os.path.relpath(f,old) for c in r['coins'][:200] for f in c.get('files',{}).values() if f.startswith(old+os.sep)][:20]
    for cand in map(Path,cands):
        hits=sum((cand/rel).exists() for rel in sample)
        if hits>=max(1,len(sample)//2):
            new=str(cand);r.update(_swap_prefix({k:v for k,v in r.items() if k in ('folder','coins','stamps','problems','swap_suggest')},old,new))
            r['relocated_from']=old;return True
    return False

def load(out):
    out=Path(out)
    try:r=json.loads((out/'study.json').read_text())
    except ValueError:raise ValueError('its file study.json is damaged or not completely synced yet. Copies from before are in Library › Application Support › Die Study › Backups.') from None
    name=r.pop('scores_file',None)
    if name:
        f=out/name
        if not f.exists():raise FileNotFoundError(f'its score tables ({name}) are not in the study folder yet. If the study was just saved on another computer, wait until Google Drive has finished syncing and open it again.')
        with np.load(f) as z:
            for s,d in r['sides'].items():d['scores']=z[s].astype(np.float64)/10
    else:
        _OLD_FORMAT.add(str(out.resolve()))
    for s,d in r['sides'].items():
        n=len(d['coins']);d['scores']=_table(d['scores']).reshape(n,n)       # also checks the table fits the coins
    relocate(r,out);rename_ids(r)
    if 'numbers' not in r:
        # studies saved before numbers were stored: keep the numbers they were shown with
        nums={'obv':{},'rev':{}};coins=r['coins']
        for s,d in r['sides'].items():
            for i,l in zip(d['coins'],d['labels']):
                c=coins[i]
                if s=='obv' and c.get('obverse'):nums['obv'][str(l)]=c['obverse']
                if s=='rev' and c.get('reverse'):nums['rev'][str(l)]=[int(x) for x in c['reverse'].split('.')]
        r['numbers']=nums
    if 'stamps' not in r:stamp(r);save(r,out)   # older studies: take today's files as the reference, and keep it
    anchors.follow(r);tidy_same(r);number(r);return r

def tidy_same(r):
    """Same-specimen marks must point straight at the coin that is kept: a mark pointing at the coin itself, in a
    circle, or at a coin that is itself marked (possible before Dec 22 2026) left coins out of the count."""
    by={c['id']:c for c in r['coins'] if not c.get('removed')}
    for c in r['coins']:
        if not c.get('same_coin_as'):continue
        seen=[c['id']];x=c['same_coin_as']
        while x in by and by[x].get('same_coin_as') and x not in seen:seen.append(x);x=by[x]['same_coin_as']
        if x==c['id'] or x not in by:c.pop('same_coin_as')
        elif x!=c['same_coin_as'] and x not in seen:c['same_coin_as']=x

def rename_ids(r):
    """Coins whose name was taken from the file name by an older rule (full die label kept, or a stray space):
    give them the name the current rule gives, everywhere the study refers to them. Returns {old: new}."""
    have={c['id'] for c in r['coins']};ren={}
    for c in r['coins']:
        f=c.get('files',{});p=f.get('photo') or f.get('obv') or f.get('rev')
        if not p:continue
        new=coin_id(p)
        if new and new!=c['id'] and new not in have and new not in ren.values():ren[c['id']]=new
    if not ren:return ren
    for c in r['coins']:
        c['id']=ren.get(c['id'],c['id'])
        if c.get('same_coin_as') in ren:c['same_coin_as']=ren[c['same_coin_as']]
    for d in r['sides'].values():
        for v in d.get('verdicts',[]):v['coins']=[ren.get(x,x) for x in v['coins']]
    for k in ('new_review','swap_suggest','swapped_found'):
        if k in r:r[k]=[ren.get(x,x) for x in r[k]]
    for g in r.get('anchors',{}).values():
        for k in g:g[k]=[ren.get(x,x) for x in g[k]]
    for a in r.get('states',{}).values():
        for k in ('coins','members'):
            if k in a:a[k]=[ren.get(x,x) for x in a[k]]
        if 'members' in a:a['members']=sorted(a['members'])
    for d in r['sides'].values():
        if 'best' in d:d['best']=[ren.get(x,x) for x in d['best']]
    for a in r.get('small_states',{}).values():
        if 'order' in a:a['order']=[ren.get(x,x) for x in a['order']]
    for a in (*r.get('stages',{}).values(),*r.get('stages_rev',{}).values()):
        if 'none' in a:a['none']=[ren.get(x,x) for x in a['none']]
        for q in a.get('places',[]):
            q['ref']=ren.get(q['ref'],q['ref']);q['put']={ren.get(k,k):v for k,v in q['put'].items()};q['ex']={k:ren.get(v,v) for k,v in q['ex'].items()}
    for p_ in r.get('problems',[]):
        if p_.get('coin') in ren:p_['coin']=ren[p_['coin']]
    return ren

OTHER={'obv':'rev','rev':'obv'}

def _face(result,i,side):
    """Which half of a pair photo holds this side: the other half when the photo's sides were swapped."""
    c=result['coins'][i]
    return OTHER[side] if c.get('swapped') and c['source'][side]==c['files'].get('photo') else side

def crop(result,i,side):
    """(image, mask) of one coin side, cut from its source photo the same way the study did."""
    c=result['coins'][i];src=c['source'][side];lay=c.get('layout',{}).get(side,result['layout'])
    if src!=c['files'].get('photo'):return images.coins_in(src,{'obv':'Obverse only','rev':'Reverse only'}[side])[side]
    return images.coins_in(src,'Pairs' if lay=='Auto' else lay)[_face(result,i,side)]

def feats(result,i,side):
    c=result['coins'][i];lay=c.get('layout',{}).get(side,result['layout'])
    return features.load_or_extract(c['source'][side],_face(result,i,side),lay,lambda:crop(result,i,side))

NO_FEATS=dict(keypoints=np.zeros((0,2),np.float32),descriptors=np.zeros((0,64),np.float16),scales=np.zeros(0,np.float32))

def side_batch(result,s,coins=None):
    """match.Batch of every coin on a side (or of `coins`). A coin whose photo is missing right now (deleted,
    moved, Google Drive not synced) gets no features, so it scores 0 instead of stopping the whole job.
    Returns (batch, positions of those coins), so callers can keep their old scores."""
    coins=result['sides'][s]['coins'] if coins is None else coins;fs=[];gone=[]
    for k,j in enumerate(coins):
        try:fs.append(feats(result,j,s))
        except FileNotFoundError:fs.append(NO_FEATS);gone.append(k)
    return match.Batch(fs),gone

@whole
def swap_coin(result,i,rows):
    """Treat coin i's photo as having obverse and reverse the wrong way round.
    rows[side]: the coin's scores against every coin on that side, for its corrected face.
    The coin is put in a die of its own on each side; 'To Review' then suggests where it belongs."""
    c=result['coins'][i];c['swapped']=not c.get('swapped')
    c['source']={OTHER[k]:v for k,v in c['source'].items()};c['layout']={OTHER[k]:v for k,v in c.get('layout',{}).items()}
    for s,d in result['sides'].items():
        if i not in d['coins']:continue
        k=d['coins'].index(i);S=np.array(d['scores'],np.float64);r=np.array(rows[s],np.float64);r[k]=0
        S[k,:]=r;S[:,k]=r;d['scores']=_table(S)
        old=d['labels'][k];d['checked']=[l for l in d.get('checked',[]) if l!=old]
        d['labels'][k]=max(d['labels'])+1
        d['verdicts']=[v for v in d.get('verdicts',[]) if c['id'] not in v['coins']]
    number(result)

def coin_state(result,coins):
    """What swapping changes for these coins (which side is which, and their score rows), to put back for undo."""
    out={}
    for i in coins:
        c=result['coins'][i];out[i]=dict(coin={k:(dict(c[k]) if isinstance(c.get(k),dict) else c.get(k)) for k in ('swapped','source','layout')},
            rows={s:np.array(d['scores'][d['coins'].index(i)],np.float64) for s,d in result['sides'].items() if i in d['coins']})
    return out

def put_coin_state(result,state):
    for i,x in state.items():
        result['coins'][i].update({k:(dict(v) if isinstance(v,dict) else v) for k,v in x['coin'].items()})
        for s,row in x['rows'].items():
            d=result['sides'][s];k=d['coins'].index(i);S=np.array(d['scores'],np.float64);S[k,:]=row;S[:,k]=row;d['scores']=_table(S)

SWAP_K=60           # swapped-sides check: each doubtful coin is compared in full with its 60 most promising coins only
def swap_rows(result,coins,say=None,cancel=None,store=None,quick=False):
    """For each coin, the scores its two faces would get if exchanged: {coin: {side: scores against that side}}.
    store: a Progress, so a paused new study keeps the coins already compared.
    quick: compare in full only with the SWAP_K coins a fast look finds most promising (the others get 0)."""
    say=say or (lambda *a:None);cross={}
    for side_k,(s,d) in enumerate(result['sides'].items()):
        fp=_fp('swap-quick' if quick else 'swap',s,[(result['coins'][i]['id'],result['coins'][i]['source']) for i in d['coins']],list(coins))
        ck=store.load(f'swap-{s}',fp) if store else None
        if ck is not None:
            for i,r in zip(ck['done'],ck['R']):cross.setdefault(int(i),{})[s]=r
        todo=[i for i in coins if s not in cross.get(i,{})]
        def keep(force=False):
            if store:
                dn=[i for i in coins if s in cross.get(i,{})]
                store.save(f'swap-{s}',fp,force=force,done=np.array(dn,np.int32),R=np.array([cross[i][s] for i in dn],np.float32).reshape(len(dn),len(d['coins'])))
        if not todo:continue
        batch,_=side_batch(result,s);js=list(range(len(d['coins'])))
        try:
            for t,i in enumerate(todo):
                if cancel and cancel():raise Cancelled()
                say('Checking for swapped sides',side_k*len(coins)+len(coins)-len(todo)+t+1,2*len(coins))
                r=batch.query(feats(result,i,OTHER[s]),js,top=SWAP_K if quick else None)
                if i in d['coins']:r[d['coins'].index(i)]=0      # its own other face
                cross.setdefault(i,{})[s]=r;keep()
            keep(True)
        except Cancelled:keep(True);raise
        del batch
    return cross

def one_photo(c):
    """True when both sides of this coin come from the same photo (the only case a swap is allowed)."""
    src=c.get('source',{});return 'obv' in src and 'rev' in src and src['obv']==src['rev']

def detect_swaps(result,progress=None,cancel=None,apply=True,only=None,store=None):
    """Find pair photos whose obverse and reverse are the wrong way round: coins that match almost nothing
    on either side, but match well when their two faces are exchanged. Returns the coin ids found."""
    if not ('obv' in result['sides'] and 'rev' in result['sides']):return []
    say=progress or (lambda *a:None)
    both=set(result['sides']['obv']['coins'])&set(result['sides']['rev']['coins'])
    best={};usual={}
    for s,d in result['sides'].items():
        S=np.array(d['scores']);b=S.max(1) if len(S) else np.zeros(0)
        best[s]={i:float(b[k]) for k,i in enumerate(d['coins'])};usual[s]=float(np.median(b)) if len(b) else 0
    cands=[i for i in sorted(both) if (only is None or i in only) and one_photo(result['coins'][i]) and not result['coins'][i].get('swapped') and best['obv'][i]<.3*usual['obv'] and best['rev'][i]<.3*usual['rev']]
    if not cands:return []
    cross=swap_rows(result,cands,say,cancel,store,quick=not apply)
    found=[]
    for i in cands:
        now=best['obv'][i]+best['rev'][i];r=cross[i];then=max(r['obv'])+max(r['rev'])
        if then>2*now and min(max(r['obv']),max(r['rev']))>=20:
            found.append(result['coins'][i]['id'])
            if apply:swap_coin(result,i,r)
    return found

def regroup(result):
    for s,d in result['sides'].items():
        S=np.array(d['scores']);n=len(S)
        d['labels']=[int(l) for l in (group.label_propagation(normalized(S)) if n>2 else np.arange(n))]
    result['numbers']={'obv':{},'rev':{}};number(result)

def _stat(path):
    try:st=Path(path).stat();return [st.st_size,st.st_mtime_ns]
    except OSError:return None

def stamp(result,coins=None):
    """Remember size and modification time of every photo a coin uses, to notice later edits."""
    st=result.setdefault('stamps',{})
    for i,c in enumerate(result['coins']):
        if coins is not None and i not in coins:continue
        for p in set(c.get('source',{}).values()):
            now=_stat(p);was=st.get(p)
            if now and was and list(was)!=now:features.forget(p,was)
            st[p]=now

def changed(result):
    """Coins whose photo file was edited (or went missing) since the study compared it.
    If many photos are missing at once the folder is simply not reachable (another computer, a drive not
    synced yet): nothing is reported, so no coins are taken out of the study by mistake."""
    st=result.get('stamps',{});out=[];gone=0
    for i,c in enumerate(result['coins']):
        now={p:_stat(p) for p in set(c.get('source',{}).values())}
        if any(v is None for v in now.values()):gone+=1
        elif c.get('missing_since'):c.pop('missing_since')        # back in place: its 10-minute clock stops
        if any(v!=st.get(p) for p,v in now.items()):out.append(i)
    n=len(result['coins'])
    if gone>max(3,.05*n):return []
    if len(out)>max(10,.2*n):stamp(result);return []    # most photos 'changed' at once: dates differ on this computer, not real edits
    return out

def rows_for(result,coins,say=None,cancel=None):
    """Fresh scores for these coins against every coin on each side (their photos are read again)."""
    say=say or (lambda *a:None);rows={}
    if not coins:return rows
    for s,d in result['sides'].items():
        batch,gone=side_batch(result,s);js=list(range(len(d['coins'])));S=np.asarray(d['scores'],np.float64)
        for n,i in enumerate(coins):
            if i not in d['coins']:continue
            if cancel and cancel():raise Cancelled()
            say('Comparing edited photos again',n+1,len(coins))
            k=d['coins'].index(i);r=np.array(batch.query(feats(result,i,s),js),np.float64);r[k]=0
            r[gone]=S[k,gone]                     # coins whose photo is missing right now keep their old scores
            rows.setdefault(i,{})[s]=r
        del batch
    return rows

def relink(result,i,found):
    """Point coin i at its photos' new place (same coin id, moved or renamed). Its scores are kept:
    the pictures are the same. Returns False if the new files lack a side the coin had."""
    c=result['coins'][i];files=dict(found['files']);src={}
    for side in c.get('source',{}):
        p=files.get(OTHER[side] if c.get('swapped') else side) or files.get('photo')       # swapped: what the file calls the obverse is the reverse
        if not p or _stat(p) is None:return False
        src[side]=p
    c['files']=files;c['source']=src;stamp(result,{i});return True

def renamed(result,found):
    """Photos that got a new name in Finder: {coin index: coin of collect()}. found: {coin id: coin} of the photo folder.
    A renamed file keeps its size and its date (to the billionth of a second), so it is recognised without reading it.
    Anything that is not certain (equal files, a name another coin of the study still uses) is left out."""
    cs=result['coins'];st=result.get('stamps',{});lost={};count={}
    for i,c in enumerate(cs):
        ps=set(c.get('source',{}).values())
        if c.get('removed') or not ps:continue
        was=[tuple(st[p]) if st.get(p) else None for p in ps]
        for w in was:count[w]=count.get(w,0)+1
        if None not in was and all((_stat(p) or [])!=list(st[p]) for p in ps):lost[i]=was
    if not lost:return {}
    at={}
    for f in found.values():
        for p in set(f['files'].values()):
            now=_stat(p)
            if now:at.setdefault(tuple(now),set()).add(f['id'])
    out={}
    for i,was in lost.items():
        ids=set.intersection(*(at.get(w,set()) for w in was))
        if len(ids)==1 and all(count[w]==1 and len(at[w])==1 for w in was) and ids!={cs[i]['id']}:out[i]=found[ids.pop()]
    while True:             # a new name must be free, or its coin gets a new name too
        used={c['id'] for i,c in enumerate(cs) if not c.get('removed') and i not in out};to=[f['id'] for f in out.values()]
        bad=[i for i,f in out.items() if f['id'] in used or to.count(f['id'])>1]
        if not bad:return out
        for i in bad:del out[i]

@whole
def rename_coins(result,ren):
    """Coins whose photos have new names (from renamed()) are called by them from now on. Dies, numbers, answers and
    notes stay: every place in the study that names these coins is changed."""
    cs=result['coins'];st=result.setdefault('stamps',{});to={cs[i]['id']:f['id'] for i,f in ren.items()}
    free=[o for o in to if o not in set(to.values())]
    for c in cs:            # a coin taken out earlier had this name: it gets a name that is free now
        if c.get('removed') and c['id'] in set(to.values()) and c['id'] not in to and free:to[c['id']]=free.pop()
    n=lambda x:to.get(x,x) if isinstance(x,str) else x;L=lambda v:[n(x) for x in v]
    for c in cs:
        c['id']=n(c['id'])
        if c.get('same_coin_as'):c['same_coin_as']=n(c['same_coin_as'])
    for d in result['sides'].values():
        for k in ('verdicts','ask'):
            for v in d.get(k,[]):v['coins']=L(v['coins'])
    for k in ('new_review','swap_suggest'):
        if k in result:result[k]=L(result[k])
    for by in result.get('anchors',{}).values():
        for l in by:by[l]=sorted(n(x) for x in by[l])
    for book in ('stages','stages_rev'):
        for e in result.get(book,{}).values():
            if 'none' in e:e['none']=L(e['none'])
            for p in e.get('places',[]):
                p['ref']=n(p['ref']);p['put']={n(k):v for k,v in p['put'].items()}
                if 'ex' in p:p['ex']={k:n(v) for k,v in p['ex'].items()}
    al={}
    for k,v in result.get('alignments',{}).items():
        s,_,r=k.partition('|');b=r.split('|')
        for m in range(1,len(b)):           # a name may hold a | itself
            x,y='|'.join(b[:m]),'|'.join(b[m:])
            if x in to or y in to:k=f'{s}|{n(x)}|{n(y)}';break
        al[k]=v
    if 'alignments' in result:result['alignments']=al
    old={i:{p:tuple(st[p]) for p in set(cs[i]['source'].values())} for i in ren}
    for ps in old.values():
        for p in ps:st.pop(p,None)
    for i,f in ren.items():
        c=cs[i];now={tuple(_stat(p) or ()):p for p in f['files'].values()};new={p:now.get(w) for p,w in old[i].items()}
        for p,q in new.items():
            if q:features.renamed(p,q)
        c['source']={s:new[p] or p for s,p in c['source'].items()};c['files']=dict(f['files']);c.pop('missing_since',None)
    stamp(result,set(ren));return [cs[i]['id'] for i in ren]

def relink_moved(result,found=None):
    """Coins whose photos are not where the study expects, but whose file is elsewhere in the photo folder (moved
    or reorganised in Finder, however many at once): point them at the new place. Never takes a coin out.
    found: collect() of the photo folder (made here when not given). Returns the coin indexes followed."""
    miss=[i for i,c in enumerate(result['coins']) if not c.get('removed') and any(_stat(p) is None for p in set(c.get('source',{}).values()))]
    if not miss or not Path(result['folder']).is_dir():return []
    found=found if found is not None else {c['id']:c for c in collect(result['folder'],result.get('layout','Auto'))}
    moved=[i for i in miss if result['coins'][i]['id'] in found and relink(result,i,found[result['coins'][i]['id']])]
    for i in moved:result['coins'][i].pop('missing_since',None)
    return moved

def follow_missing(result,gone,found):
    """Coins whose photo is missing (gone: coin indexes). found: {coin id: coin} from collect() of the photo
    folder, made beforehand (slow on Google Drive, so the app makes it in the background). A coin whose id
    turns up elsewhere follows its photo (moved or renamed in Finder); the others are taken out once their photo
    has been missing for 10 minutes (Google Drive can take a while to show a moved photo in its new place).
    Reads no photos, so it is quick. Returns (moved, removed, waiting), as coin indexes."""
    moved,removed,waiting=[],[],[];now=time.time()
    for i in gone:
        c=result['coins'][i];f=found.get(c['id'])
        if f and relink(result,i,f):c.pop('missing_since',None);moved.append(i);continue
        if now-c.setdefault('missing_since',now)>=600:remove_coin(result,i);removed.append(i)
        else:waiting.append(i)
    if moved or removed:number(result)
    return moved,removed,waiting

def update_changed(result,coins,say=None,cancel=None):
    """Bring edited photos up to date: their scores are recomputed; die groups and your decisions are kept,
    and the coins appear in To Review if they now fit elsewhere. For a coin marked 'sides swapped',
    both ways round are compared and the better one kept, so fixing the photo file itself is recognised.
    Returns the ids of coins whose swap mark was removed because the file is now the right way round."""
    gone=[i for i in coins if any(_stat(p) is None for p in set(result['coins'][i].get('source',{}).values()))]
    if gone:
        follow_missing(result,gone,{c['id']:c for c in collect(result['folder'],result.get('layout','Auto'))})
        coins=[i for i in coins if i not in gone]
    was=[i for i in coins if result['coins'][i].get('swapped')]
    for i in was:
        c=result['coins'][i];c['swapped']=False;c['source']={OTHER[k]:v for k,v in c['source'].items()}
        c['layout']={OTHER[k]:v for k,v in c.get('layout',{}).items()}
    rows=rows_for(result,coins,say,cancel);unswapped=[]
    if was:
        cross=swap_rows(result,was,say,cancel)
        for i in was:
            if i not in rows or i not in cross:continue
            straight=sum(max(rows[i][s]) for s in rows[i]);exchanged=sum(max(cross[i][s]) for s in cross[i])
            if exchanged>straight:
                c=result['coins'][i];c['swapped']=True;c['source']={OTHER[k]:v for k,v in c['source'].items()}
                c['layout']={OTHER[k]:v for k,v in c.get('layout',{}).items()};rows[i]=cross[i]
            else:unswapped.append(result['coins'][i]['id'])
    for i,r in rows.items():
        for s,row in r.items():
            d=result['sides'][s];k=d['coins'].index(i);S=np.array(d['scores'],np.float64);v=np.array(row,np.float64)
            S[k,:]=v;S[:,k]=v;d['scores']=_table(S)
    stamp(result,set(coins));number(result)
    return unswapped

CROP_VERSION=3      # 2: backdrop-colour finder for pale coins (Sep 2026); 3: pair photos split at the gap between the coins (Nov 2026)
def recrop(result,say=None,cancel=None):
    """Coins the improved crop finder cuts differently (pale coins on white used to be cut to a piece):
    their cached features are dropped and their scores recomputed. Die groups and decisions are kept;
    coins that now fit elsewhere show up in To Review. Runs once per study."""
    say=say or (lambda *a:None);hit={'obv':[],'rev':[]};cc=result['coins']
    for n,c in enumerate(cc):
        if cancel and cancel():raise Cancelled()
        if n%20==0:say('Checking coin crops',n+1,len(cc))
        for side in ('obv','rev'):
            src=c.get('source',{}).get(side)
            if not src or n not in result['sides'].get(side,{}).get('coins',[]):continue
            lay=c.get('layout',{}).get(side,result['layout'])
            one=src==c['files'].get('photo')
            mode=('Pairs' if lay=='Auto' else lay) if one else {'obv':'Obverse only','rev':'Reverse only'}[side]
            face=_face(result,n,side) if one else side
            try:moved=face in images.crop_moved(src,mode,result.get('crop_version',1))
            except OSError:continue
            if moved:
                hit[side].append(n)
                try:features.stored(src,face,lay).unlink()
                except OSError:pass
    total=sum(map(len,hit.values()));done=0
    for side,coins in hit.items():                       # only the side whose crop moved is compared again
        if not coins:continue
        d=result['sides'][side];batch,gone=side_batch(result,side);js=list(range(len(d['coins'])))
        S=np.array(d['scores'],np.float64)
        for i in coins:
            if cancel and cancel():raise Cancelled()
            done+=1;say('Comparing better-cropped coins again',done,total)
            k=d['coins'].index(i);v=np.array(batch.query(feats(result,i,side),js),np.float64);v[k]=0;v[gone]=S[k,gone];S[k,:]=v;S[:,k]=v
        del batch;d['scores']=_table(S)
    if total:number(result)
    result['crop_version']=CROP_VERSION
    return [cc[i]['id'] for i in sorted(set(hit['obv'])|set(hit['rev']))]

def misread(result):
    """Coins whose photos the current rules read differently from when they were added (e.g. a pair photo in a
    folder named 'z same rev die' was taken as a reverse-only photo before Dec 2026). {coin index: new files}."""
    lay=result.get('layout','Auto');out={}
    for i,c in enumerate(result['coins']):
        if c.get('removed') or not c.get('files') or c.get('side_guess'):continue
        if lay=='Auto' and set(c['files'])=={'photo'}:
            try:single=not images.is_pair(c['files']['photo'])
            except (OSError,ValueError):continue                 # photo gone or unreadable: the missing-photo check deals with it
            if single:out[i]=dict(c['files']);continue
        new={}
        for p in c['files'].values():
            hint=images.side_hint(p) if lay=='Auto' else None
            if hint:new[hint]=p
            else:new.setdefault('photo',p)
        if new!=c['files']:out[i]=new
    return out

def unknown_sides(result):
    """Photos of one coin that could not be placed because their side is unknown (and are not in the study):
    [(coin id, photo path)]. The app asks the user which side each one shows."""
    have={c['id'] for c in result['coins'] if not c.get('removed')}
    return [(p['coin'],p['file']) for p in result.get('problems',[]) if p.get('side')=='?' and p['coin'] not in have]

def guess_side(result,path):
    """Which side a photo of one coin shows, when neither its folder nor its name says: it is matched against one
    coin of every die on each side (the one that matches the rest of its die best). Returns (side, None), or
    (None, reason) when the two sides are not clearly told apart."""
    try:img,mask=images.coins_in(path,'Obverse only')['obv']
    except Exception as e:return None,str(e)
    f=features.extract(img,mask);best={}
    for s,d in result['sides'].items():
        S=np.asarray(d['scores']);g={}
        for k,l in enumerate(d['labels']):g.setdefault(l,[]).append(k)
        reps=[max(ks,key=lambda k:S[k,ks].sum()) for ks in g.values()]
        if not reps:continue
        batch,_=side_batch(result,s,[d['coins'][k] for k in reps]);best[s]=max(batch.query(f,list(range(len(reps)))));del batch
    if not best:return None,'single coin photo, side unknown'
    s=max(best,key=best.get);other=max([v for k,v in best.items() if k!=s],default=0)
    if best[s]>=20 and best[s]>=1.5*other:return s,None
    return None,f"single coin photo, side unknown (matches obverses {best.get('obv',0):.0f}, reverses {best.get('rev',0):.0f}): put it in an OBVs or REVs folder, or end its name with o or r"

def reread(result,fix,say=None,cancel=None):
    """Read these coins again with their corrected files ({coin index: files}): each leaves its die and is compared
    and placed again like a newly added coin (listed under New specimens). Answers given about the wrongly read
    face are dropped. Returns the coin ids."""
    ids={result['coins'][i]['id'] for i in fix}
    for d in result['sides'].values():
        d['verdicts']=[v for v in d.get('verdicts',[]) if not (set(v['coins'])&ids)]
    new=[dict(id=result['coins'][i]['id'],files=files) for i,files in fix.items()]
    for i in fix:remove_coin(result,i)
    return add_coins(result,new,say=say,cancel=cancel)

@whole
def remove_coin(result,i):
    """A photo deleted or moved out of the folder: the coin leaves the study (its record stays, marked removed)."""
    c=result['coins'][i];c['removed']=True
    for s,d in result['sides'].items():
        if i not in d['coins']:continue
        k=d['coins'].index(i);S=np.asarray(d['scores'],np.float64)
        d['scores']=_table(np.delete(np.delete(S,k,0),k,1))
        del d['coins'][k];del d['labels'][k]
    for other in result['coins']:
        if other.get('same_coin_as')==c['id']:other.pop('same_coin_as')
    c.pop('obverse',None);c.pop('reverse',None);c['source']={}

split_column=images.split_column

def swap_halves(img):
    """The same photo with its two coins exchanged, cut at the empty gap between them."""
    x=split_column(img)
    if x is None:raise ValueError('the two coins touch in the photo, so they cannot be separated safely; the file was not changed')
    new=np.hstack([img[:,x:],img[:,:x]])
    # both coins must still be found whole after the exchange
    g=cv2.cvtColor(new,cv2.COLOR_BGR2GRAY);w=new.shape[1]
    if images.best_disc(g[:,:w//2]) is None or images.best_disc(g[:,w//2:]) is None:raise ValueError('could not find both coins after exchanging; the file was not changed')
    return new

def fix_photo_file(result,i,out):
    """Rewrite coin i's photo so its two halves are exchanged (the file itself becomes right), after the study
    already treats it as swapped. The original is kept in '<study folder>/Original photos'. The swap mark is cleared;
    scores stay, because the study already compared the coin the right way round."""
    import shutil
    c=result['coins'][i]
    if not one_photo(c):raise ValueError(f"{c['id']}: obverse and reverse are separate photos")
    if not c.get('swapped'):raise ValueError(f"{c['id']}: swap it in the study first")
    p=Path(c['source']['obv']);new=swap_halves(images.read(str(p)))      # checked first: on failure nothing changes
    keep=Path(out)/'Original photos';keep.mkdir(parents=True,exist_ok=True)
    dest=keep/p.name;n=2
    while dest.exists():dest=keep/f'{p.stem} ({n}){p.suffix}';n+=1
    shutil.copy2(p,dest)
    ext=p.suffix.lower();params=[cv2.IMWRITE_JPEG_QUALITY,97] if ext in ('.jpg','.jpeg') else []
    ok,buf=cv2.imencode(ext if ext in ('.jpg','.jpeg','.png','.tif','.tiff','.webp') else '.jpg',new,params)
    if not ok:raise ValueError('Could not write the photo')
    tmp=p.with_name(p.name+'.tmp');buf.tofile(str(tmp));os.replace(tmp,p)
    c['swapped']=False;c['layout']={OTHER[k]:v for k,v in c.get('layout',{}).items()}
    c['original_photo']=str(dest);stamp(result,{i})
    return str(dest)


def passed_over(result,left):
    """Photos that are not in the study although a coin of it has their name: another photo, in another folder of the photo folder,
    has the same one. left: from collect(). Exact copies, and photos you chose to leave out, are not counted. [(coin id, path)]."""
    mine={c['id']:{*c.get('source',{}).values(),*c.get('files',{}).values()} for c in result['coins'] if not c.get('removed')};ok=set(result.get('left_out',[]));out={}
    for cid,x,y in left:
        if cid not in mine or not mine[cid]&{x,y}:continue
        for p in (x,y):
            a,b=_stat(p),_stat(y if p==x else x)
            if p not in mine[cid] and a and b and a[0]!=b[0] and os.path.relpath(p,result['folder']) not in ok:out[p]=cid
    return [(c,p) for p,c in out.items()]

# ---------------------------------------------------------------- adding coins to a finished study
def new_photos(result):
    """Coins in the photo folder that the study does not have yet (by coin id)."""
    have={c['id'] for c in result['coins'] if not c.get('removed')}
    return [c for c in collect(result['folder'],result.get('layout','Auto')) if c['id'] not in have]

def _read_coin(c,layout,result=None):
    """Features for each side of a new coin, read the same way a new study reads them. Returns problems."""
    photo=c['files'].get('photo');got=None;probs=[]
    if result is not None and layout=='Auto' and set(c['files'])=={'photo'} and not images.is_pair(photo):
        s,why=guess_side(result,photo)
        if s is None:return [dict(coin=c['id'],side='?',file=photo,problem=why)]
        c['files']={s:photo};c['side_guess']=s;photo=None
    for s in ('obv','rev'):
        src=c['files'].get(s) or photo
        if not src:continue
        lay='Auto' if s in c['files'] else layout
        def load(src=src,s=s,lay=lay):
            nonlocal got
            if src==photo and s not in c['files']:
                got=got or images.coins_in(src,'Pairs' if lay=='Auto' else lay)
                if s not in got:raise ValueError('side not in photo')
                return got[s]
            return images.coins_in(src,{'obv':'Obverse only','rev':'Reverse only'}[s])[s]
        try:
            features.load_or_extract(src,s,lay,load);c.setdefault('source',{})[s]=src;c.setdefault('layout',{})[s]=lay
        except Exception as e:probs.append(dict(coin=c['id'],side=s,file=src,problem=str(e)))
    return probs

def add_coins(result,new,say=None,cancel=None):
    """Add new coins to a finished study without touching anything already there: each new coin is compared
    with every coin on each side and put into the die it clearly matches, or a new die of its own.
    Dies, numbers, decisions and same-specimen marks stay as they are. Returns the ids added."""
    say=say or (lambda *a:None);before=list(result['coins'])
    try:return _add_coins(result,new,say,cancel)
    except BaseException:
        # stopped or failed half-way: the new coins must not stay in the list without a place on any side
        # (they would be invisible, and never offered again because the study 'has' them)
        if all(len(d['coins'])==len(d['labels'])==len(d['scores']) and max(d['coins'],default=-1)<len(before) for d in result['sides'].values()):
            result['coins'][:]=before
        raise

def _add_coins(result,new,say,cancel):
    layout=result.get('layout','Auto');added=[]
    for n,c in enumerate(new):
        if cancel and cancel():raise Cancelled()
        say('Reading new coins',n+1,len(new))
        sg=c.get('side_guess');c=dict(id=c['id'],files=dict(c['files']),**({'side_guess':sg} if sg else {}))
        result['problems']=[p for p in result.get('problems',[]) if p.get('coin')!=c['id']]          # tried again now
        probs=_read_coin(c,layout,result);result['problems'].extend(probs)
        if not c.get('source'):continue
        c['added']=time.strftime('%Y-%m-%d')
        old=next((j for j,x in enumerate(result['coins']) if x['id']==c['id'] and x.get('removed')),None)
        if old is not None:result['coins'][old]=c;added.append(old)          # a coin taken out earlier comes back
        else:result['coins'].append(c);added.append(len(result['coins'])-1)
    ready={}
    # a side the study does not have yet (a study that began with photos of one side, or of an unknown side)
    for s in ('obv','rev'):
        if s not in result['sides'] and any(s in result['coins'][i].get('source',{}) for i in added):
            result['sides'][s]=dict(coins=[],labels=[],scores=_table(np.zeros((0,0))),pairs_compared=0)
    result['sides']={s:result['sides'][s] for s in ('obv','rev') if s in result['sides']}
    for s,d in result['sides'].items():
        mine=[i for i in added if s in result['coins'][i].get('source',{})]
        if not mine:continue
        old=len(d['coins']);S=np.asarray(d['scores'],np.float64)
        # typical strength of a link between two coins of one die in this study
        best=S.max(1) if old else np.zeros(0);usual=float(np.median(best)) if old else 100.
        # the side is changed in one step at the end, so the window never sees half of the new coins
        coins=d['coins']+mine;n=len(coins);S2=np.zeros((n,n));S2[:old,:old]=S
        batch,_=side_batch(result,s,coins);js=list(range(n))
        for t,i in enumerate(mine):
            if cancel and cancel():raise Cancelled()
            say('Comparing new '+('obverses' if s=='obv' else 'reverses'),t+1,len(mine))
            k=old+t;r=np.array(batch.query(feats(result,i,s),js),np.float64);r[k]=0;S2[k,:]=r;S2[:,k]=r
        del batch
        # placement: the die of the best existing match if the link is as strong as usual links, else a die of its own
        # (new coins that match each other strongly share a new die)
        nxt=max(d['labels'])+1 if d['labels'] else 0;labels=list(d['labels'])
        for t in range(len(mine)):
            k=old+t;row=S2[k,:old]
            if old and row.max()>=max(20.,.35*usual):labels.append(int(labels[int(row.argmax())]))
            else:
                prev=[old+u for u in range(t) if S2[k,old+u]>=max(20.,.35*usual)]
                labels.append(labels[max(prev,key=lambda q:S2[k,q])] if prev else nxt);nxt+=0 if prev else 1
        if not old and n>2:labels=[int(l) for l in group.label_propagation(normalized(S2))]      # all of this side is new: grouped like a new study
        ready[s]=dict(coins=coins,scores=_table(S2),labels=labels,pairs_compared=d.get('pairs_compared',0)+len(mine)*n)
    with CHANGE:
        for s,x in ready.items():result['sides'][s].update(x)       # both sides at once, and numbered straight away
        number(result)
    stamp(result,set(added));number(result)
    ids=[result['coins'][i]['id'] for i in added]
    result['new_review']=list(dict.fromkeys(result.get('new_review',[])+ids))
    sw=detect_swaps(result,apply=False,only=set(added))
    result['swap_suggest']=list(dict.fromkeys(result.get('swap_suggest',[])+sw))
    return ids
