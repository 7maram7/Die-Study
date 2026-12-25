"""The New study page, in three steps: choose the photos, see how the app reads them, watch it run."""
from pathlib import Path
import os,threading,time,math
import tkinter as tk
from tkinter import ttk
import cv2,numpy as np
from PIL import Image,ImageTk
from . import images,study,startview
from .widgets import BigButton,Link,RoundCard

BLUE='#0a84ff';DONE='#1d6f52';W=820;FACE=92;SHOWN=6

# ---------------------------------------------------------------- two drawn coins (no real photo is shipped with the app)
def example(side,size):
    """A made-up coin as an RGB picture: a head on the obverse, a star on the reverse, drawn as relief and lit from the upper left."""
    n=300;y,x=np.mgrid[0:n,0:n].astype(np.float32);x=(x-n/2)/(n/2);y=(y-n/2)/(n/2);r=np.hypot(x,y);t=np.arctan2(y,x)
    h=np.zeros((n,n),np.uint8);P=lambda *p:np.array([[int((a+1)*n/2),int((b+1)*n/2)] for a,b in p],np.int32);C=lambda a,b,q,v=255:cv2.circle(h,(int((a+1)*n/2),int((b+1)*n/2)),int(q*n/2),v,-1,cv2.LINE_AA)
    for k in range(44):a=2*math.pi*k/44;C(.8*math.cos(a),.8*math.sin(a),.032,190)
    if side=='obv':
        head=[(-.30,-.12),(-.27,-.33),(-.12,-.46),(.06,-.47),(.18,-.38),(.215,-.27),(.225,-.2),(.30,-.07),(.225,-.035),(.245,.02),(.215,.05),(.23,.09),(.19,.165),(.06,.17),(.05,.27),(.16,.39),(.30,.50),(0,.57),(-.32,.52),(-.22,.36),(-.17,.2),(-.27,.04)]
        cv2.fillPoly(h,[P(*head)],205,cv2.LINE_AA)
        for a,b,q in((-.17,-.27,.115),(-.05,-.35,.1),(-.22,-.12,.1),(.07,-.38,.075),(-.2,.02,.075)):C(a,b,q,250)                 # curls
        cv2.polylines(h,[P((.2,-.31),(.0,-.25),(-.3,-.2))],False,150,8,cv2.LINE_AA);cv2.polylines(h,[P((-.3,-.2),(-.45,-.08),(-.42,.08))],False,215,9,cv2.LINE_AA)      # diadem and its ribbon
        cv2.ellipse(h,(int(1.12*n/2),int(.8*n/2)),(7,4),0,0,360,120,-1,cv2.LINE_AA)
    else:
        for k in range(8):
            a=math.pi*k/4;L=.56 if k%2==0 else .4;b=a+math.pi/2;cv2.fillPoly(h,[P((L*math.cos(a),L*math.sin(a)),(.1*math.cos(b),.1*math.sin(b)),(-.1*math.cos(b),-.1*math.sin(b)))],225,cv2.LINE_AA)
        C(0,0,.15,255)
    H=cv2.GaussianBlur(h.astype(np.float32),(0,0),2.2)/255;gy,gx=np.gradient(H*11);light=(1-.85*gx-.85*gy)/np.sqrt(1+gx**2+gy**2)
    rng=np.random.default_rng(3 if side=='obv' else 4);edge=.945+.018*np.sin(3*t+rng.random()*6)+.01*np.sin(7*t+2);v=158+62*(light-1)+26*H+5*cv2.GaussianBlur(rng.standard_normal((n,n)).astype(np.float32),(0,0),2)*3
    a=np.clip((edge-r)*n/2/1.5,0,1);v=v*(1-.35*np.clip((r-.88)/.08,0,1));im=np.clip(v[...,None]*a[...,None]*np.array([1.,.985,.95])+255*(1-a[...,None]),0,255)
    return Image.fromarray(im.astype(np.uint8)).resize((size,size),Image.LANCZOS)

def folder_icon(cv,x,y,k=1.):
    p=[(3,7),(3,4),(6,3),(17,3),(21,8),(40,8),(43,9),(43,31),(42,35),(39,35),(6,35),(3,34),(3,31)]
    cv.create_polygon([c for a,b in p for c in (x+a*k,y+b*k)],fill='#d6e9ff',outline=BLUE,width=1.4,joinstyle='round')

def minutes(s):
    """'About 9 minutes', from seconds."""
    if s<60:return 'Less than a minute'
    if s<3600:m=max(1,int(round(s/60)));return f"About {m} minute{'s' if m!=1 else ''}"
    m=int(round(s/300)*5);return f"About {m//60} h {m%60:02d} min" if m%60 else f"About {m//60} hour{'s' if m//60!=1 else ''}"

def other_coins(twice):
    """Names of photos left out because of an equal name elsewhere. Exact copies of the photo used do not count."""
    def size(p):
        try:return os.path.getsize(p)
        except OSError:return None
    return list(dict.fromkeys(cid for cid,out,used in twice if size(out)!=size(used)))

def plain(n):
    """A folder name without its number: '1. AR Dram' -> 'AR Dram'."""
    a,_,b=n.partition('. ');return b if a.isdigit() and b else n

class NewStudy:
    """app: the window. It keeps folder, name, layout, dest, start_btn and stop_btn there; this class draws them."""
    def __init__(self,app,parent,C,layouts,settings,save_settings):
        self.app=app;self.C=C;self.layouts=layouts;self.settings=settings;self.save_settings=save_settings
        self.job=0;self.keep=[];self.info=None;self.run=None;self.seen_t=0;self.page=None
        BG=C['BG'];f=self.f=ttk.Frame(parent)
        app.folder=tk.StringVar(value='');app.name=tk.StringVar(value='');app.layout=tk.StringVar(value=layouts[0][0]);app.dest=tk.StringVar(value='')
        col=self.col=tk.Frame(f,bg=BG,width=W);col.pack(anchor='n',pady=(14,0));tk.Frame(col,bg=BG,width=W,height=0).pack()
        self.back_row=tk.Frame(col,bg=BG);app.back_link=Link(self.back_row,'',app.back_to_study,C['ACCENT'],C['F_BODY'],BG);self.back_note=self.text(self.back_row,'(this study keeps going)',C['MUTED'])
        app.setup_box=self.box=tk.Frame(col,bg=BG);self.box.pack(fill='x')
        self.pages={k:tk.Frame(self.box,bg=BG) for k in ('choose','check','run')}
        self.build_choose();self.build_check();self.build_run();self.show('choose')
    def text(self,parent,t='',color=None,font='F_BODY',**k):
        v=dict(textvariable=t) if isinstance(t,tk.Variable) else dict(text=t)
        return tk.Label(parent,bg=k.pop('bg',self.C['BG']),fg=color or self.C['TEXT'],font=self.C[font],**v,**k)
    def picture(self,im):self.keep.append(ImageTk.PhotoImage(im,master=self.f));return self.keep[-1]
    def show(self,page):
        self.page=page
        for k,p in self.pages.items():
            if k!=page:p.pack_forget()
        self.pages[page].pack(fill='x')
        if page=='choose':self.fill_paused()
        self.back();self.app.setup_title()
    def back(self):
        """The way back to the study that is open, at the top of the page."""
        r=self.app.result;b=self.app.back_link;b.pack_forget();self.back_note.pack_forget();self.back_row.pack_forget()
        if r:
            b.configure(text=f"‹ Back to {r['name']}");self.back_row.pack(fill='x',pady=(0,14),before=self.box);b.pack(side='left')
            if getattr(self.app,'running',False):self.back_note.pack(side='left',padx=6)

    # ---------------------------------------------------------------- 1 choose
    def build_choose(self):
        C=self.C;BG=C['BG'];p=self.pages['choose'];SOFT='#fafafb'
        card=RoundCard(p,W,C['LINE'],SOFT,BG);card.pack();c=card.inner
        ic=tk.Canvas(c,width=48,height=40,bg=SOFT,highlightthickness=0);ic.pack(pady=(14,6));folder_icon(ic,1,1)
        self.text(c,'Choose the folder with your coin photos',font='F_HEAD',bg=SOFT).pack()
        self.pick_btn=BigButton(c,'Choose folder…',self.app.pick_folder,BLUE,C['F_HEAD'],SOFT,34,150);self.pick_btn.pack(pady=(10,8))
        self.text(c,'Photos in its subfolders come in too. Your photos are only read, never changed.',C['MUTED'],'F_SMALL',bg=SOFT).pack(pady=(0,13))
        card=RoundCard(p,W,C['LINE'],BG,BG);card.pack(pady=(12,0));r=tk.Frame(card.inner,bg=BG);r.pack(fill='x',padx=16,pady=9)
        self.text(r,'Already have a study?',font='F_HEAD').pack(side='left');self.text(r,'Go on with one you started before.',C['MUTED']).pack(side='left',padx=14)
        self.have_btn=ttk.Button(r,text='Open a study…',command=self.app.pick_study);self.have_btn.pack(side='right');self.paused_box=tk.Frame(card.inner,bg=BG);self.paused_box.pack(fill='x',padx=16)
        self.text(p,'HOW THE PHOTOS CAN LOOK',C['MUTED'],'F_SECTION').pack(anchor='w',pady=(16,7))
        row=tk.Frame(p,bg=BG);row.pack(fill='x');O,R=(self.picture(example(s,58)) for s in('obv','rev'))
        ways=[([[O,R]],'Both sides in one photo','Obverse on the left, reverse on the right'),([[O],[R]],'One photo for each side','Named coin-12o and coin-12r,\nor in folders named OBVs and REVs'),([[R]],'Only one side','For example a study of reverses only')]
        w=(W-32)//3
        for i,(ph,t,s) in enumerate(ways):
            card=RoundCard(row,w,C['LINE'],BG,BG,height=166);card.pack(side='left',padx=(0 if i==0 else 16,0));c=card.inner
            pics=tk.Frame(c,bg=BG);pics.pack(pady=(14,8))
            for one in ph:
                b=tk.Frame(pics,bg=BG,highlightthickness=1,highlightbackground='#d5d8de');b.pack(side='left',padx=3)
                for im in one:tk.Label(b,image=im,bg=BG,bd=0).pack(side='left',padx=4,pady=4)
            self.text(c,t,font='F_HEAD').pack();self.text(c,s,C['MUTED'],'F_SMALL',justify='center').pack(pady=(3,0))
    def paused(self):
        """Studies that were started but not finished: [{folder, dest, name, layout, share, left, when}], the latest first."""
        return [x for x in self.settings().get('paused',[]) if Path(x['folder']).is_dir()]
    def remember(self,share=None,left=None):
        """Keep how far the running study is, so it can be continued from this page, also after quitting."""
        if self.run:
            if share is not None:self.run['share'],self.run['left']=share,left
            me={k:self.run[k] for k in ('folder','dest','name','layout','share','left')};me['when']=time.strftime('%Y-%m-%d %H:%M')
            self.save_settings(paused=[me]+[x for x in self.settings().get('paused',[]) if x['dest']!=me['dest']][:9])
    def forget(self,dest):self.save_settings(paused=[x for x in self.settings().get('paused',[]) if x['dest']!=str(dest)])
    def fill_paused(self):
        C=self.C;BG=C['BG'];b=self.paused_box
        for w in b.winfo_children():w.destroy()
        L=self.paused()[:3]
        for k,x in enumerate(L):
            tk.Frame(b,bg=C['LINE'],height=1).pack(fill='x');r=tk.Frame(b,bg=BG);r.pack(fill='x',pady=(3,7 if k==len(L)-1 else 3));w=startview.when(x.get('when'));w=w[:1].lower()+w[1:] if w.startswith(('Today','Yesterday')) else w
            self.text(r,x['name'],font='F_HEAD').pack(side='left')
            self.text(r,f"{int(100*(x.get('share') or 0))}% done"+(f', paused {w}' if w else ''),C['MUTED']).pack(side='left',padx=14)
            ttk.Button(r,text='Continue',command=lambda x=x:self.resume(x)).pack(side='right')
            Link(r,'Remove',lambda x=x:self.drop(x),C['MUTED'],C['F_BODY'],BG).pack(side='right',padx=14)
        if not L:b.configure(height=1)
    def drop(self,x):
        if self.app.ask(f"Remove “{x['name']}” from this list?",'What the app has compared so far for it is thrown away. Your photos are not touched.',[('Remove',True)]):
            study.Progress(x['dest']).clear();self.forget(x['dest']);self.fill_paused()
    def resume(self,x):
        a=self.app;a.dest_chosen=True;a.folder.set(x['folder']);a.layout.set(next((l for l,v in self.layouts if v==x['layout']),self.layouts[0][0]));a.name.set(x['name']);a.dest.set(x['dest']);self.look();a.start()

    # ---------------------------------------------------------------- 2 check
    def build_check(self):
        C=self.C;BG=C['BG'];p=self.pages['check'];a=self.app
        top=tk.Frame(p,bg=BG);top.pack(fill='x',pady=(0,14));ic=tk.Canvas(top,width=36,height=30,bg=BG,highlightthickness=0);ic.pack(side='left',padx=(0,10));folder_icon(ic,1,1,.74)
        ttk.Button(top,text='Choose another…',command=a.pick_folder).pack(side='right')
        t=tk.Frame(top,bg=BG);t.pack(side='left');self.f_name=self.text(t,font='F_HEAD');self.f_name.pack(anchor='w');self.f_path=self.text(t,color=C['MUTED'],font='F_SMALL');self.f_path.pack(anchor='w')
        card=RoundCard(p,W,C['LINE'],BG,BG);card.pack();c=tk.Frame(card.inner,bg=BG);c.pack(fill='x',padx=18,pady=(14,11))
        h=tk.Frame(c,bg=BG);h.pack(fill='x');self.found=self.text(h,font='F_HEAD');self.found.pack(side='left');self.kinds=self.text(h,color=C['MUTED']);self.kinds.pack(side='right')
        self.faces=tk.Canvas(c,width=W-38,height=2*FACE+24,bg=BG,highlightthickness=0);self.faces.pack(pady=(8,0))
        self.trouble=self.text(c,color='#b25e00',font='F_BODY',justify='left',wraplength=W-60)
        self.rule=tk.Frame(c,bg=C['LINE'],height=1);self.rule.pack(fill='x',pady=(8,10));b=tk.Frame(c,bg=BG);b.pack(fill='x')
        self.how=self.text(b,color=C['MUTED']);self.how.pack(side='left');self.change=Link(b,'Not right? Change…',self.layout_menu,C['ACCENT'],C['F_BODY'],BG);self.change.pack(side='right')
        g=tk.Frame(p,bg=BG);g.pack(fill='x',pady=(18,0));g.grid_columnconfigure(0,weight=1,uniform='x');g.grid_columnconfigure(1,weight=1,uniform='x')
        l=tk.Frame(g,bg=BG);l.grid(row=0,column=0,sticky='nwe',padx=(0,18));self.text(l,'STUDY NAME',C['MUTED'],'F_SECTION').pack(anchor='w',pady=(0,5));q=tk.Frame(l,bg=BG,highlightthickness=1,highlightbackground='#c9c9cf',highlightcolor=C['ACCENT']);q.pack(fill='x');self.name_box=tk.Entry(q,textvariable=a.name,bd=0,highlightthickness=0,relief='flat',bg=BG,fg=C['TEXT'],insertbackground=C['TEXT'],font=C['F_BODY']);self.name_box.pack(fill='x',padx=9,pady=6)
        r=tk.Frame(g,bg=BG);r.grid(row=0,column=1,sticky='nwe');self.text(r,'SAVED IN',C['MUTED'],'F_SECTION').pack(anchor='w',pady=(0,5));q=tk.Frame(r,bg=BG);q.pack(fill='x',pady=6)
        Link(q,'Change…',a.pick_dest,C['ACCENT'],C['F_BODY'],BG).pack(side='right');self.place=self.text(q);self.place.pack(side='left')
        go=self.go=tk.Frame(p,bg=BG);go.pack(fill='x',pady=(16,0))
        a.start_btn=BigButton(go,'Start',a.start,BLUE,C['F_HEAD'],BG,38,130);self.open_btn=BigButton(go,'Open this study',lambda:a.load_study(a.dest.get()),BLUE,C['F_HEAD'],BG,38,160)
        self.say=tk.Frame(go,bg=BG);self.t1=self.text(self.say,font='F_HEAD');self.t1.pack(anchor='w');self.t2=self.text(self.say,color=C['MUTED'],font='F_SMALL');self.t2.pack(anchor='w',pady=(2,0))
        self.again=Link(self.say,'Start again from the beginning…',a.start,C['ACCENT'],C['F_SMALL'],BG)
        a.dest.trace_add('write',lambda *x:self.ready());a.name.trace_add('write',lambda *x:a.default_dest())
    def layout_menu(self):
        a=self.app;m=self.menu=tk.Menu(self.f,tearoff=0)
        for l,_ in self.layouts:m.add_radiobutton(label=l,variable=a.layout,value=l,command=self.look)
        m.tk_popup(self.change.winfo_rootx(),self.change.winfo_rooty()+self.change.winfo_height()+4)
    def look(self):
        """Find the photos of the chosen folder and show how they are read: counts, and some coins cut out, side by side."""
        a=self.app;d=a.folder.get();lay=dict(self.layouts)[a.layout.get()];self.job+=1;job=self.job;self.info=None;self.face={};P=Path(d)
        self.f_name.configure(text=P.name);self.f_path.configure(text='  ›  '.join(P.parts[-4:-1]) or str(P));self.found.configure(text='Looking through the folder…');self.kinds.configure(text='');self.trouble.pack_forget()
        self.how.configure(text='');self.faces.configure(height=2*FACE+24);self.faces.delete('all');self.grid=[];self.ready();self.show('check')
        speed=dict(self.settings().get('speed',{}));tell=lambda fn:a.q.put(('call',lambda:job==self.job and fn()))
        def work():
            stop=lambda:job!=self.job
            try:
                twice=[];coins=study.collect(d,lay,twice)
                if stop():return
                info=dict(n=len(coins),kinds=None,bad=[],secs=None,dirs=len({os.path.dirname(f) for c in coins for f in c['files'].values()}),twice=other_coins(twice));tell(lambda:self.counted(info))
                if not coins:return
                kind={}
                def sides(c):
                    """Which sides of a coin its photos show: {'obv','rev'}, one of them, or '?' (one side, not said which)."""
                    F=c['files']
                    if c['id'] not in kind:
                        s={x for x in('obv','rev') if x in F}
                        if 'photo' in F and len(s)<2:
                            if lay in('Obverse only','Reverse only'):s={'obv' if lay[0]=='O' else 'rev'}
                            elif lay=='Pairs' or s:s={'obv','rev'}
                            else:
                                try:s={'obv','rev'} if images.is_pair(F['photo']) else {'?'}
                                except Exception:s=set()
                        kind[c['id']]=s
                    return kind[c['id']]
                # some coins from all over the folder, cut out as the study will do it
                n=len(coins);order=list(dict.fromkeys([int((k+.5)*n/SHOWN) for k in range(min(SHOWN,n))]+[int((k+.5)*n/24) for k in range(min(24,n))]+list(range(min(n,12)))));k=0
                for i in order:
                    if stop() or k>=SHOWN:break
                    c=coins[i];s=sides(c)&{'obv','rev'};got={}
                    try:
                        for x in s:
                            own=c['files'].get(x);src=own or c['files']['photo'];got[x]=images.coins_in(src,{'obv':'Obverse only','rev':'Reverse only'}[x] if own else 'Pairs' if lay=='Auto' else lay)[x]
                    except Exception:continue
                    if got:
                        pic={x:cut(*v) for x,v in got.items()};tell(lambda k=k,pic=pic:self.put(k,pic));k+=1
                for c in coins:
                    if stop():return
                    sides(c)
                v=list(kind.values());info['kinds']=(sum(x=={'obv','rev'} for x in v),sum(x=={'obv'} for x in v),sum(x=={'rev'} for x in v),sum(x=={'?'} for x in v));info['bad']=[c['id'] for c in coins if not kind[c['id']]]
                info['secs']=study.estimate(coins,lay,speed);info['known']=bool(speed);tell(lambda:self.counted(info,k))
            except Exception as e:
                m=str(e);tell(lambda:self.found.configure(text='This folder could not be read: '+m))
        threading.Thread(target=work,daemon=True).start()
    def put(self,k,pic):
        """One coin in the two rows."""
        cv=self.faces;left=104
        for s,y in(('obv',FACE//2+2),('rev',FACE+14+FACE//2)):
            if s in pic:
                if s not in self.face:self.face[s]=[];cv.create_text(0,y,text={'obv':'OBVERSE','rev':'REVERSE'}[s],font=self.C['F_SECTION'],fill=self.C['MUTED'],anchor='w',tags='row-'+s)
                im=self.picture(Image.fromarray(pic[s]));self.face[s].append(im);cv.create_image(left+FACE//2+k*(FACE+18),y,image=im,tags='row-'+s)
        if set(self.face)=={'rev'} :cv.moveto('row-rev','',2) if k==0 else None
    def counted(self,i,shown=None):
        """What was found. shown: how many coins could be cut out (None: still looking)."""
        self.info=i;n=i['n'];C=self.C
        if not n:
            self.found.configure(text='No coin photos in this folder');self.how.configure(text='');self.faces.configure(height=1);self.trouble.configure(text='The app looks for jpg, png, tif and webp photos, also in the folders inside it. Choose another folder.',fg=C['MUTED']);self.trouble.pack(anchor='w',pady=(6,0),before=self.rule);self.ready();return
        self.found.configure(text=f"{n:,} coin{'s' if n!=1 else ''} found"+(f", in {i['dirs']:,} folders" if i.get('dirs',1)>1 else ''))
        if i['kinds'] is None:self.kinds.configure(text='Checking the photos…');self.ready();return
        both,ob,rv,q=i['kinds'];self.kinds.configure(text='   ·   '.join(t for t in (f'{both:,} with both sides' if both else '',f'{ob:,} obverse only' if ob else '',f'{rv:,} reverse only' if rv else '') if t))
        note=[]
        if q:note.append(f"{q:,} photo{'s show' if q!=1 else ' shows'} one side and {'do' if q!=1 else 'does'} not say which. The app asks you at the end.")
        if i['bad']:b=i['bad'];note.append(f"{len(b):,} photo{'s' if len(b)!=1 else ''} cannot be read and will be left out: "+', '.join(b[:3])+(' …' if len(b)>3 else ''))
        if i.get('twice'):b=i['twice'];note.append(f"{len(b):,} photo{'s are' if len(b)!=1 else ' is'} left out, because another folder has a photo with the same name: "+', '.join(b[:3])+(' …' if len(b)>3 else '')+f". If {'they show' if len(b)!=1 else 'it shows'} a different coin, rename {'them' if len(b)!=1 else 'it'} in Finder and choose the folder again.")
        if shown==0 and not q and len(i['bad'])<n:note.append('No coin could be found in the photos that were tried.')
        self.trouble.configure(text='\n'.join(note),fg=C['WARN'])
        if note:self.trouble.pack(anchor='w',pady=(4,0),before=self.rule)
        if len(self.face)==1:self.faces.configure(height=FACE+10)
        elif not self.face:self.faces.configure(height=1)
        self.how.configure(text='This is how the app reads your photos. Is each side in the right row?' if len(self.face)==2 else f"The app reads these as {'obverses' if 'obv' in self.face else 'reverses'}. Is that right?" if self.face else '')
        self.ready()
    def ready(self):
        """The bottom of the page: Start with the expected time, Continue for a paused study, or the study that is already there."""
        if not hasattr(self,'again'):return
        a=self.app;d=a.dest.get();i=self.info;f=a.folder.get();P=Path(d) if d else None
        self.place.configure(text='' if not d else '“Die Study” folder, inside the photo folder' if f and P==Path(f)/'Die Study' else short(d))
        for w in(a.start_btn,self.open_btn,self.say):w.pack_forget()
        self.again.pack_forget();old=bool(d) and (P/'study.json').exists();x=next((x for x in self.paused() if x['dest']==d and x['folder']==f),None)
        a.start_btn.configure(state='disabled' if i and not i['n'] else 'normal',text='Continue' if x else 'Start')
        if old and not x:
            t=time.strftime('%Y-%m-%d %H:%M',time.localtime((P/'study.json').stat().st_mtime));self.open_btn.pack(side='left');self.t1.configure(text='A study is already saved here');self.t2.configure(text=f'Last saved: {startview.when(t)}.');self.again.pack(anchor='w',pady=(3,0))
        else:
            a.start_btn.pack(side='left')
            if x:self.t1.configure(text=f"{int(100*(x.get('share') or 0))}% is already done");self.t2.configure(text='It continues where it was paused.')
            elif i and not i['n']:self.t1.configure(text='');self.t2.configure(text='')
            else:self.t1.configure(text=minutes(i['secs'])+(' on this Mac' if i['known'] else ' (first estimate)') if i and i['secs'] is not None else 'Working out the time…');self.t2.configure(text='You can pause at any time and continue later.')
        self.say.pack(side='left',padx=18)

    # ---------------------------------------------------------------- 3 run
    def build_run(self):
        C=self.C;BG=C['BG'];p=self.pages['run'];a=self.app
        top=tk.Frame(p,bg=BG);top.pack(fill='x',pady=(4,18));self.two=tk.Canvas(top,width=2*FACE+8,height=FACE,bg=BG,highlightthickness=0);self.two.pack(side='left',padx=(0,18))
        b=tk.Frame(top,bg=BG);b.pack(side='right');a.stop_btn=ttk.Button(b,text='Pause',command=a.stop,state='disabled');self.go_btn=BigButton(b,'Continue',a.start,BLUE,C['F_HEAD'],BG,36,120)
        t=tk.Frame(top,bg=BG);t.pack(side='left',fill='x',expand=True);self.big=self.text(t,font='F_TITLE',anchor='w');self.big.pack(anchor='w');self.sub=self.text(t,color=C['MUTED'],justify='left',wraplength=430);self.sub.pack(anchor='w',pady=(4,0))
        self.line=tk.Canvas(p,width=W,height=8,bg=BG,highlightthickness=0);self.line.pack(pady=(0,8));self.rows=[]
        for k,name in enumerate(study.Tracker.PARTS):
            r=tk.Frame(p,bg=BG);r.pack(fill='x',pady=11);c=tk.Canvas(r,width=26,height=26,bg=BG,highlightthickness=0);c.pack(side='left',anchor='n',padx=(0,12))
            m=self.text(r,color=C['MUTED']);m.pack(side='right',anchor='n');q=tk.Frame(r,bg=BG);q.pack(side='left');n=self.text(q,name,font='F_HEAD');n.pack(anchor='w');s=self.text(q,color=C['MUTED']);s.pack(anchor='w',pady=(2,0))
            tk.Frame(p,bg=C['LINE'],height=1).pack(fill='x');self.rows.append((c,n,s,m))
        self.foot=self.text(p,color=C['MUTED'],justify='left',wraplength=W-10);self.foot.pack(anchor='w',pady=(16,0))
        self.links=tk.Frame(p,bg=BG);self.links.pack(anchor='w',pady=(10,0));self.other=Link(self.links,'Start with other photos',self.leave,C['ACCENT'],C['F_BODY'],BG);self.fix=Link(self.links,'Change the settings of this study',self.settings_again,C['ACCENT'],C['F_BODY'],BG)
    NEXT=('Finds each coin and cuts it out','Every coin with every other coin, one side at a time','Looks for photos with the sides swapped')
    def begin(self,folder,dest,name,layout):
        """The study starts (or continues)."""
        old=next((x for x in self.paused() if x['dest']==str(dest)),{})
        self.run=dict(folder=folder,dest=str(dest),name=name,layout=layout,share=old.get('share') or 0,left=old.get('left'),t0=time.time(),part=0,since=time.time(),took={},state='run',cont=bool(old));self.kept=time.time();self.remember()
        self.big.configure(text='Starting…');self.sub.configure(text='',fg=self.C['MUTED']);self.foot.configure(text='When it is done, the study opens by itself. If you quit the app, you can continue from here another day.')
        self.other.pack_forget();self.fix.pack_forget();self.go_btn.pack_forget();self.app.stop_btn.pack();self.show('run');self.parts();self.fill(0)
    def fill(self,x):
        c=self.line;c.delete('all');c.create_line(4,4,W-4,4,width=7,fill='#e9ecef',capstyle='round')
        if x>0:c.create_line(4,4,4+(W-8)*min(1,x),4,width=7,fill=BLUE,capstyle='round')
    def parts(self,what=''):
        R=self.run;C=self.C
        for k,(c,n,s,m) in enumerate(self.rows):
            done=k<R['part'];now=k==R['part'];c.delete('all');c.create_oval(1,1,25,25,fill=DONE if done else BLUE if now else '#eef0f2',outline='')
            c.create_text(13,13,text='✓' if done else str(k+1),fill='white' if done or now else '#8a949c',font=C['F_HEAD']);n.configure(fg=C['TEXT'] if done or now else '#8a949c')
            s.configure(text=(what[:1].upper()+what[1:]) if now and what else R.get('last',{}).get(k,'Done') if done else self.NEXT[k]);t=R['took'].get(k);m.configure(text='' if not done or t is None else f'{int(t//60)} min' if t>=60 else f'{int(t)} s')
    def faces_in(self):
        """The first coin of the study, beside the time left."""
        self.two.delete('all')
        for j,s in enumerate(x for x in('obv','rev') if self.face.get(x)):self.two.create_image(FACE//2+j*(FACE+8),FACE//2,image=self.face[s][0])
    def tick(self,k,part,what,left,el):
        """Progress from the study: part, what it is doing, seconds left, seconds since it was started."""
        R=self.run
        if not R:return
        now=time.time()
        if k!=R['part']:
            for j in range(R['part'],k):R['took'][j]=now-R['since']
            R.setdefault('last',{})[R['part']]=(f"{self.info['n']:,} coins read" if self.info and self.info['n'] else 'All photos read') if R['part']==0 else 'Obverses and reverses compared' if len(getattr(self,'face',{}))!=1 else 'All coins compared';R['part']=k;R['since']=now
        # a continued study: what was done before counts too
        share=el/max(1e-6,el+left) if not R['cont'] or not R.get('left0') else 1-left/max(left,R['left0'])
        if R['cont'] and 'left0' not in R and left>0:R['left0']=left/max(.02,1-R['share'])
        looking=k==0 and left<=0;share=R['share'] if looking else max(R['share'],min(.99,share))      # nothing can be said before the photos are found
        if now-self.kept>30 and not looking:self.kept=now;self.remember(share,left)
        if not looking:R['share'],R['left']=share,left
        if not self.app.on_setup() or R['state']!='run':return
        self.big.configure(text='Looking at the photos…' if looking else minutes(left)+' left');e=int(now-R['t0']);n=self.info['n'] if self.info else 0
        self.sub.configure(text='   ·   '.join(t for t in (f'{n:,} coins' if n else '',f"{'continued' if R['cont'] else 'started'} {'just now' if e<60 else f'{e//60} min ago' if e<3600 else f'{e//3600} h {e%3600//60:02d} min ago'}",'first estimate' if el<20 and not looking else '') if t))
        self.fill(share);self.parts(what);self.faces_in()
    def stopping(self):self.big.configure(text='Pausing…');self.sub.configure(text='Saving what is done so far.')
    def ended(self,state,why=''):
        """The study was paused, could not finish, or is done."""
        R=self.run
        if not R:return
        R['state']=state;self.app.stop_btn.pack_forget()
        if state=='done':self.forget(R['dest']);self.run=None;self.app.folder.set('');self.app.name.set('');self.app.dest_chosen=False;self.app.default_dest();self.app.layout.set(self.layouts[0][0]);self.page='choose';return
        self.remember();self.go_btn.configure(text='Continue' if state=='paused' else 'Try again');self.go_btn.pack();self.back_note.pack_forget()
        if state=='paused':self.big.configure(text='Paused');self.sub.configure(text=f"{int(100*R['share'])}% done. This is saved, so you can also quit the app and continue another day.",fg=self.C['MUTED']);self.foot.configure(text='')
        else:
            if R['share']<=0:self.forget(R['dest'])
            self.big.configure(text='Could not finish');self.sub.configure(text=why,fg=self.C['WARN']);self.foot.configure(text='');self.fix.pack(side='left',padx=(0,20))
        self.other.pack(side='left')
    def leave(self):
        a=self.app;self.run=None;a.folder.set('');a.name.set('');a.dest_chosen=False;a.default_dest();a.layout.set(self.layouts[0][0]);self.show('choose')
    def settings_again(self):self.run=None;self.look()

def cut(im,mask):
    """A coin on white, small, as RGB."""
    a=cv2.resize((mask>0).astype(np.float32),(FACE,FACE),interpolation=cv2.INTER_AREA)[...,None];v=cv2.resize(im,(FACE,FACE),interpolation=cv2.INTER_AREA).astype(np.float32)
    return cv2.cvtColor((v*a+255*(1-a)).astype(np.uint8),cv2.COLOR_BGR2RGB)

def short(p,n=44):
    """A folder's path, its beginning left out when it is long."""
    P=Path(p);t=str(P).replace(str(Path.home()),'~',1)
    return t if len(t)<=n else '…/'+'/'.join(P.parts[-2:]) if len('/'.join(P.parts[-2:]))<=n else '…'+t[-n:]
