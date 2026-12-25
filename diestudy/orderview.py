"""'Die order' view: the timeline of an obverse die, shown as averaged close-ups per reverse die."""
import threading
import tkinter as tk
from tkinter import ttk,messagebox
import numpy as np,cv2
_CLA=cv2.createCLAHE(2.0,(8,8))
def _CL(g):return _CLA.apply(g)
from PIL import Image,ImageTk,ImageDraw
from . import states,review,features
from .widgets import Link

T=112          # tile size
def _rounded_photo(gray,size,r=8,bg=(255,255,255)):
    im=Image.fromarray(cv2.resize(gray,(size,size),interpolation=cv2.INTER_CUBIC)).convert('RGB')
    S=3;m=Image.new('L',(size*S,size*S),0);ImageDraw.Draw(m).rounded_rectangle((0,0,size*S-1,size*S-1),radius=r*S,fill=255)
    out=Image.new('RGB',(size,size),bg);out.paste(im,(0,0),m.resize((size,size),Image.LANCZOS));return ImageTk.PhotoImage(out)

class OrderView:
    def __init__(self,app,parent,sidebar,C):
        self.app=app;self.C=C;self.label=None;self.a=None;self.st=None;self.spot=0;self.sel=None;self.imgs={};self.drag=None;self.loading=False
        BG,MUTED,TEXT,ACCENT,LINE=C['BG'],C['MUTED'],C['TEXT'],C['ACCENT'],C['LINE']
        f=self.frame=ttk.Frame(parent)
        # right panel: the chosen reverse die
        right=ttk.Frame(f,width=400,padding=(16,12,18,0));right.pack(side='right',fill='y');right.pack_propagate(False)
        ttk.Separator(f,orient='vertical').pack(side='right',fill='y')
        ttk.Label(right,text='SELECTED',style='Caps.TLabel').pack(anchor='w')
        self.sel_title=tk.StringVar();ttk.Label(right,textvariable=self.sel_title,style='Die.TLabel').pack(anchor='w',pady=(2,0))
        self.sel_info=tk.StringVar();ttk.Label(right,textvariable=self.sel_info,style='Muted.TLabel',wraplength=360).pack(anchor='w')
        self.big=tk.Label(right,bg=BG,bd=0);self.big.pack(anchor='w',pady=(8,10))
        self.nb_title=tk.StringVar(value='COMPARE WITH THE ONE BEFORE');ttk.Label(right,textvariable=self.nb_title,style='Caps.TLabel').pack(anchor='w')
        nb=ttk.Frame(right);nb.pack(anchor='w',pady=(4,10))
        self.nb_imgs=[]
        self.nb=[tk.Label(nb,bg=BG,bd=0,compound='top',font=C['F_SMALL'],fg=TEXT) for _ in range(2)]
        for k,w in enumerate(self.nb):w.grid(row=0,column=k,padx=(0,14))
        self.comes=tk.StringVar(value='THIS REVERSE DIE COMES');ttk.Label(right,textvariable=self.comes,style='Caps.TLabel').pack(anchor='w')
        bb=ttk.Frame(right);bb.pack(fill='x',pady=(4,6));bb.grid_columnconfigure((0,1,2),weight=1,uniform='b')
        self.b_early=ttk.Button(bb,text='◀ Earlier',command=lambda:self.move(-1));self.b_early.grid(row=0,column=0,sticky='we',padx=(0,3))
        self.b_late=ttk.Button(bb,text='Later ▶',command=lambda:self.move(1));self.b_late.grid(row=0,column=1,sticky='we',padx=3)
        self.b_keep=ttk.Button(bb,text='Keep here',command=self.keep,default='active');self.b_keep.grid(row=0,column=2,sticky='we',padx=(3,0))
        self.evidence=tk.StringVar();ttk.Label(right,textvariable=self.evidence,style='Muted.TLabel',wraplength=360,justify='left').pack(anchor='w',pady=(6,0))
        fl=tk.Label(right,text='Reverse the direction (oldest ↔ newest)',bg=BG,fg=ACCENT,font=C['F_SMALL']);fl.pack(anchor='w',pady=(10,0))
        fl.bind('<Button-1>',lambda e:self.flip())
        # middle: header, spot chips, timeline
        mid=ttk.Frame(f,padding=(18,12,14,0));mid.pack(side='left',fill='both',expand=True)
        Link(mid,'‹ Back to Stages',lambda:app.old_order(False),ACCENT,C['F_SMALL'],BG).pack(anchor='w',pady=(0,4))
        self.title=tk.StringVar();ttk.Label(mid,textvariable=self.title,style='Die.TLabel').pack(anchor='w')
        self.subtxt=tk.StringVar(value='Averaged close-ups, one per reverse die, oldest first.  Drag a close-up, or use Earlier / Later; your placements are kept.');ttk.Label(mid,textvariable=self.subtxt,style='Muted.TLabel').pack(anchor='w',pady=(2,8))
        self.chips=tk.Frame(mid,bg=BG);self.chips.pack(fill='x',pady=(0,8))
        cf=ttk.Frame(mid);cf.pack(fill='both',expand=True)
        self.cv=tk.Canvas(cf,bg=BG,highlightthickness=0);sb=ttk.Scrollbar(cf,command=self.cv.yview)
        self.cv.configure(yscrollcommand=sb.set);sb.pack(side='right',fill='y');self.cv.pack(side='left',fill='both',expand=True)
        self.cv.bind('<Configure>',lambda e:self.draw());self.cv.bind('<MouseWheel>',lambda e:self.cv.yview_scroll(-int(e.delta),'units'))
        self.cv.bind('<ButtonRelease-1>',lambda e:self.small_drop(e) if getattr(self,'small_mode',False) else self.drop(e));self.cv.bind('<B1-Motion>',lambda e:None if getattr(self,'small_mode',False) else self.dragging(e))
        self.foot=tk.StringVar();ttk.Label(mid,textvariable=self.foot,style='Muted.TLabel').pack(anchor='w',pady=(6,0))
        # sidebar part (shown only in this view): where the close-ups come from, and the user's decisions
        sp=self.side=tk.Frame(sidebar,bg=C['SIDE'])
        tk.Label(sp,text='YOUR DECISIONS',bg=C['SIDE'],fg=MUTED,font=C['F_SECTION']).pack(anchor='w',pady=(10,2))
        self.dec=tk.Label(sp,text='',bg=C['SIDE'],fg=TEXT,font=C['F_SMALL'],justify='left',anchor='w',wraplength=250);self.dec.pack(anchor='w',fill='x')
        self.clear=tk.Label(sp,text='Clear my placements',bg=C['SIDE'],fg=ACCENT,font=C['F_SMALL']);self.clear.pack(anchor='w',pady=(2,0))
        self.clear.bind('<Button-1>',lambda e:self.clear_rules())
        tk.Label(sp,text='WHERE THE CLOSE-UPS ARE FROM',bg=C['SIDE'],fg=MUTED,font=C['F_SECTION']).pack(anchor='w',pady=(12,4))
        self.loc=tk.Canvas(sp,width=200,height=200,bg=C['SIDE'],highlightthickness=0);self.loc.pack(anchor='w',padx=(12,0))
        self.loc.bind('<Button-1>',self.add_spot)
        tk.Label(sp,text='Red: the spot shown.  Click the coin to add a spot of your own.',bg=C['SIDE'],fg=MUTED,font=C['F_SMALL'],wraplength=250,justify='left').pack(anchor='w',pady=(4,0))

    # ------------------------------------------------------------ data
    @property
    def r(self):return self.app.result
    def spots(self):
        a=self.a;hid={tuple(x) for x in a.get('hidden_spots',[])}
        return [tuple(s) for s in a['spots'] if tuple(s) not in hid]+[tuple(s) for s in a.get('user_spots',[])]
    def name(self,l):return review.die_name(self.r,'rev',l)
    def show(self,label):
        self.label=label;self.sel=None;self.imgs={};self.st=None;self.spot=0;self.small_mode=False;self.sm=None
        self.title.set(f"{review.die_name(self.r,'obv',label)}  ·  die timeline");self.comes.set('THIS REVERSE DIE COMES')
        self.subtxt.set('Averaged close-ups, one per reverse die, oldest first.  Drag a close-up, or use Earlier / Later; your placements are kept.')
        for w in self.side.winfo_children()[3:]:
            if not w.winfo_manager():w.pack(anchor='w',**({'padx':(12,0)} if isinstance(w,tk.Canvas) else {'pady':(4,0)}))
        self.a=states.state(self.r,label)
        ok,why=states.eligible(self.r,label)
        self.small_mode=False
        if not ok:
            n=len(states.members(self.r,label))
            if n>=2:return self.small(label)
            return self.message(f"{review.die_name(self.r,'obv',label)} has one coin, so there is nothing to put in order.")
        if self.a is None or self.a.get('stale'):
            return self.message(('The coins of this die have changed since its timeline was made.\n' if self.a else '')+
                                'Building the timeline compares every coin of this die at thousands of small spots. It takes a few minutes.',button='Build timeline')
        self.load()
    def load(self):
        self.message('Loading…');self.loading=True
        def work():
            with features.GPU:                      # one thread at a time on the GPU (see features.GPU)
                try:st=states.stack(self.r,self.label)
                except Exception as e:st=RuntimeError(str(e))
            self.app.q.put(('call',lambda:self.loaded(st)))
        threading.Thread(target=work,daemon=True).start()
    def loaded(self,st):
        self.loading=False
        if isinstance(st,Exception):return self.message('Could not load the coins: '+str(st))
        # the analysis refers to coins by id; map them to rows of the stack
        ids=[self.r['coins'][i]['id'] for i in st['coins']]
        if ids!=self.a['coins']:return self.message('The saved timeline no longer matches the photos.',button='Build timeline')
        self.st=st;self.draw_all()
    def build(self):
        lab=self.label;self.message('Building the timeline…')
        def work():
            with features.GPU:
                try:
                    states.run(self.r,lab,progress=lambda w,i,n:self.app.q.put(('progress',w,i,n)));out=None
                except Exception as e:
                    import traceback;traceback.print_exc();out=RuntimeError(str(e))
            self.app.q.put(('call',lambda:self.built(lab,out)))
        threading.Thread(target=work,daemon=True).start()
    def built(self,lab,out):
        self.app.bar.configure(value=0)
        if isinstance(out,Exception):self.app.status.set('Could not build the timeline: '+str(out));return
        self.app.save();self.app.status.set('Timeline ready.');self.app.refresh(keep=self.app.current)
        if self.label==lab:self.show(lab)

    # ------------------------------------------------------------ drawing
    def message(self,text,button=None):
        cv=self.cv;cv.delete('all');self.imgs={}
        cv.create_text(20,30,text=text,anchor='nw',font=self.C['F_BODY'],fill=self.C['TEXT'],width=max(300,cv.winfo_width()-40))
        for w in self.chips.winfo_children():w.destroy()
        if button:
            b=ttk.Button(cv,text=button,command=self.build,default='active');cv.create_window(20,110,window=b,anchor='nw')
        self.sel_title.set('');self.sel_info.set('');self.evidence.set('');self.big.configure(image='');[w.configure(image='',text='') for w in self.nb]
        self.foot.set('');self.loc.delete('all');self.dec.configure(text='')
    def draw_all(self):
        self.order,self.auto,self.groups=states.order(self.r,self.a);self.rg=states.reverse_groups(self.r,self.a)
        if self.sel not in self.order:self.sel=self.order[0] if self.order else None
        self.draw_chips();self.draw();self.draw_side();self.draw_selected();self.draw_locator()
        rel=self.a.get('reliability')
        word='good' if rel is not None and rel>=.75 else 'fair' if rel is not None and rel>=.6 else 'weak: treat the order as rough'
        self.foot.set(f'Timeline check on the hidden half of the coins: {rel:.2f} ({word}).  Random would be about 0.15.' if rel is not None else '')
    def draw_chips(self):
        C=self.C
        for w in self.chips.winfo_children():w.destroy()
        tk.Label(self.chips,text='LOOK AT',bg=C['BG'],fg=C['MUTED'],font=C['F_SECTION']).pack(side='left',padx=(0,8))
        nauto=len([s for s in self.a['spots'] if tuple(s) not in {tuple(x) for x in self.a.get('hidden_spots',[])}])
        from tkinter import font as tkfont
        fnt=tkfont.Font(font=C['F_SMALL'])
        for k,s in enumerate(self.spots()):
            on=k==self.spot;t=f'Spot {chr(65+k)}' if k<nauto else f'Your spot {k-nauto+1}'
            w=fnt.measure(t)+24;h=24
            l=tk.Canvas(self.chips,width=w,height=h,bg=C['BG'],highlightthickness=0)
            img=self.pill(w,h,C['ACCENT'] if on else '#ececf0');l.img=img;l.create_image(0,0,image=img,anchor='nw')
            l.create_text(w/2,h/2,text=t,fill='white' if on else C['TEXT'],font=C['F_SMALL'])
            l.pack(side='left',padx=3);l.bind('<Button-1>',lambda e,k=k:self.pick_spot(k));l.bind('<Button-2>',lambda e,k=k:self.remove_spot(k));l.bind('<Control-Button-1>',lambda e,k=k:self.remove_spot(k))
        tk.Label(self.chips,text='Right-click a spot to remove it.',bg=C['BG'],fg=C['MUTED'],font=C['F_SMALL']).pack(side='left',padx=10)
    def pill(self,w,h,color):
        """Smooth rounded pill (drawn 3x and scaled down, like the segmented control)."""
        S=3;bg=tuple(v//257 for v in self.cv.winfo_rgb(self.C['BG']));fg=tuple(v//257 for v in self.cv.winfo_rgb(color))
        im=Image.new('RGB',(w*S,h*S),bg);ImageDraw.Draw(im).rounded_rectangle((0,0,w*S-1,h*S-1),radius=h*S//2,fill=fg)
        return ImageTk.PhotoImage(im.resize((w,h),Image.LANCZOS))
    def tile(self,l,size=T):
        key=(l,self.spot,size)
        if key not in self.imgs:
            sp=self.spots()[self.spot];g=states.tile(self.st,self.rg[l],sp,self.a['q'])
            self.imgs[key]=_rounded_photo(g,size)
        return self.imgs[key]
    def draw(self):
        if getattr(self,'small_mode',False):
            if getattr(self,'sm',None) is not None and self.sm.get('st') is not None and self.label is not None and not self.loading:
                try:self.small_draw()
                except Exception:pass
            return
        self.b_keep.configure(text='Keep here');self.b_keep.grid()
        if not self.st or not self.a:return
        cv=self.cv;cv.delete('all');C=self.C;w=max(400,cv.winfo_width());cols=max(1,(w-28)//(T+12));y=6;self.pos={}
        placed={int(v) for c in self.a.get('constraints',[]) for v in c}
        names=['EARLY','MIDDLE','LATE'] if len(self.groups)==3 else ['ALL REVERSE DIES']
        for gi,grp in enumerate(self.groups):
            rows=(len(grp)+cols-1)//cols;h=36+rows*(T+30)+4
            cv.create_rectangle(0,y,w-4,y+h,outline=C['LINE'],fill='#fafafc')
            cv.create_text(14,y+18,text=names[gi],anchor='w',font=C['F_SECTION'],fill=C['TEXT'])
            cv.create_text(14+len(names[gi])*8+14,y+18,anchor='w',font=C['F_SMALL'],fill=C['MUTED'],
                           text=f'{len(grp)} reverse dies  ·  '+('order inside the group is a suggestion' if gi!=1 else 'less certain'))
            for k,l in enumerate(grp):
                tx=14+(k%cols)*(T+12);ty=y+34+(k//cols)*(T+30);self.pos[l]=(tx,ty)
                tag=f'r{l}';cv.create_image(tx,ty,image=self.tile(l),anchor='nw',tags=(tag,))
                if l==self.sel:cv.create_rectangle(tx-3,ty-3,tx+T+3,ty+T+3,outline=C['ACCENT'],width=3,tags=(tag,))
                if l in placed:cv.create_oval(tx+T-24,ty+6,tx+T-6,ty+24,fill=C['ACCENT'],outline='',tags=(tag,));cv.create_text(tx+T-15,ty+15,text='✓',fill='white',font=C['F_SMALL'],tags=(tag,))
                cv.create_text(tx,ty+T+13,text=self.name(l),anchor='w',font=C['F_TILE'],fill=C['TEXT'],tags=(tag,))
                n=len(self.rg[l]);cv.create_text(tx+T,ty+T+13,text=f'{n} coin{"s" if n>1 else ""}',anchor='e',font=C['F_TILE2'],fill=C['MUTED'],tags=(tag,))
                cv.tag_bind(tag,'<ButtonPress-1>',lambda e,l=l:self.press(l,e))
            y+=h+10
        cv.create_text(4,y+4,anchor='nw',text='✓ = placed by you.  The rest is re-fitted around your placements.',font=C['F_SMALL'],fill=C['MUTED'])
        cv.configure(scrollregion=(0,0,w,y+30))
    def draw_selected(self):
        l=self.sel
        if l is None:return
        i=self.order.index(l);grp=next(k for k,g in enumerate(self.groups) if l in g)
        gname=(['early','middle','late'][grp] if len(self.groups)==3 else 'only')
        n=len(self.rg[l]);self.sel_title.set(self.name(l))
        self.sel_info.set(f'{n} coin{"s" if n>1 else ""} averaged  ·  {gname} group  ·  {i+1} of {len(self.order)}')
        self.big_img=self.tile(l,300);self.big.configure(image=self.big_img)
        prev=self.order[i-1] if i>0 else None;self.nb_imgs=[]
        self.nb_title.set('COMPARE WITH THE ONE BEFORE' if prev is not None else 'THE OLDEST IN THIS TIMELINE')
        for w,x in zip(self.nb,[prev,l]):
            if x is None:w.configure(image='',text='');continue
            im=self.tile(x,150);self.nb_imgs.append(im);w.configure(image=im,text=self.name(x))
        rules=[c for c in self.a.get('constraints',[]) if l in c]
        txt=[f'Placed by you: '+'; '.join(('before ' if c[0]==l else 'after ')+self.name(c[1] if c[0]==l else c[0]) for c in rules)] if rules else ['Position suggested by the die surface.']
        if n<3:txt.append('Few coins: its place is less certain.')
        self.evidence.set('\n'.join(txt))
        self.b_early.configure(state='normal' if i>0 else 'disabled');self.b_late.configure(state='normal' if i<len(self.order)-1 else 'disabled')
    def draw_side(self):
        cs=self.a.get('constraints',[])
        self.dec.configure(text='\n'.join(f'•  {self.name(x)} before {self.name(y)}' for x,y in cs if x in self.rg and y in self.rg) or 'None yet.')
    def draw_locator(self):
        c=self.loc;c.delete('all');g=states.overview(self.st,self.a['q']);S=200
        im=Image.fromarray(cv2.resize(g,(S,S),interpolation=cv2.INTER_AREA)).convert('RGB')
        m=Image.new('L',(S*3,S*3),0);ImageDraw.Draw(m).ellipse((0,0,S*3-1,S*3-1),fill=255)
        out=Image.new('RGB',(S,S),tuple(v//257 for v in c.winfo_rgb(self.C['SIDE'])));out.paste(im,(0,0),m.resize((S,S),Image.LANCZOS))
        self.loc_img=ImageTk.PhotoImage(out);c.create_image(0,0,image=self.loc_img,anchor='nw')
        k=S/self.st['grey'].shape[1]
        for j,(x,y) in enumerate(self.spots()):
            r=states.SPOT_R*k*1.2;on=j==self.spot
            c.create_oval(x*k-r,y*k-r,x*k+r,y*k+r,outline='#e0301e' if on else '#9a9aa0',width=3 if on else 1.5)

    # ------------------------------------------------------------ actions
    def pick_spot(self,k):self.spot=k;self.draw_chips();self.draw();self.draw_selected();self.draw_locator()
    def add_spot(self,e):
        if not self.st:return
        k=self.st['grey'].shape[1]/200;x,y=int(e.x*k),int(e.y*k);R=states.SPOT_R;W=self.st['grey'].shape[1]
        if not (R<=x<W-R and R<=y<W-R):return
        self.a.setdefault('user_spots',[]).append([x,y]);self.app.save();self.spot=len(self.spots())-1;self.pick_spot(self.spot)
    def remove_spot(self,k):
        s=list(self.spots()[k])
        if s in self.a.get('user_spots',[]):self.a['user_spots'].remove(s)
        else:self.a.setdefault('hidden_spots',[]).append(s)
        if not self.spots():self.a['hidden_spots']=[];
        self.spot=0;self.imgs={};self.app.save();self.pick_spot(0)
    def press(self,l,e):
        self.drag=(l,e.x,e.y,False)
        if l!=self.sel:self.sel=l;self.draw();self.draw_selected()
    def dragging(self,e):
        if not self.drag:return
        l,x0,y0,moved=self.drag
        if abs(e.x-x0)+abs(e.y-y0)>6:
            self.drag=(l,x0,y0,True);self.cv.delete('ghost');x,y=self.cv.canvasx(e.x),self.cv.canvasy(e.y)
            self.cv.create_image(x-T/2,y-T/2,image=self.tile(l),anchor='nw',tags=('ghost',));self.cv.config(cursor='')
    def drop(self,e):
        d=self.drag;self.drag=None;self.cv.delete('ghost')
        if not d or not d[3]:return
        l=d[0];x,y=self.cv.canvasx(e.x),self.cv.canvasy(e.y)
        best=min(((abs(x-(tx+T/2))+abs(y-(ty+T/2)),m,tx) for m,(tx,ty) in self.pos.items() if m!=l),default=None)
        if not best:return
        _,target,tx=best;rest=[m for m in self.order if m!=l];j=rest.index(target)
        if x>tx+T/2:j+=1
        after=rest[j-1] if j>0 else None;before=rest[j] if j<len(rest) else None
        self.rule(l,before,after)
    def rule(self,l,before,after):
        states.place(self.a,l,before=before,after=after);self.app.save();self.draw_all()
        self.app.status.set(f'{self.name(l)} placed'+(f' after {self.name(after)}' if after is not None else '')+(f' and before {self.name(before)}' if before is not None else '')+'.')
    def move(self,step):
        if getattr(self,'small_mode',False):return self.small_move(step)
        l=self.sel;o=self.order;i=o.index(l);j=i+step
        if not 0<=j<len(o):return
        rest=[m for m in o if m!=l]
        # new place: just past the neighbour in that direction
        k=rest.index(o[j])+(1 if step>0 else 0)
        self.rule(l,rest[k] if k<len(rest) else None,rest[k-1] if k>0 else None)
    def keep(self):
        if getattr(self,'small_mode',False):return self.small_keep()
        l=self.sel;o=self.order;i=o.index(l)
        self.rule(l,o[i+1] if i+1<len(o) else None,o[i-1] if i>0 else None)
    def clear_rules(self):
        if not self.a or not self.a.get('constraints'):return
        if messagebox.askyesno('Die Study','Remove all your placements for this die? The automatic order comes back.'):
            self.a['constraints']=[];self.app.save();self.draw_all()
    def flip(self):
        if getattr(self,'small_mode',False):
            self.sm['order']=self.sm['order'][::-1];self.small_keep();return
        if not self.a:return
        self.a['flip']=not self.a.get('flip');self.app.save();self.draw_all()

    # ------------------------------------------------------------ small dies (2 to ~40 coins): order by eye, with a difference view
    def small(self,label):
        self.small_mode=True;self.message('Lining up the coins of this die…');lab=label
        cache=getattr(self,'small_cache',{})
        def work():
            with features.GPU:
                try:
                    st=states.stack(self.r,lab);G,Mk=states.refine(st['grey'],st['mask']);P,ok=states.relief(G,Mk)
                    order,agree=states.small_order(P,ok);return dict(st=st,G=G,P=P,ok=ok,auto=order,agree=agree)
                except Exception as e:return RuntimeError(str(e))
        def done(out):
            if self.label!=lab:return
            if isinstance(out,Exception):return self.message('Could not line up the coins: '+str(out))
            ids=[self.r['coins'][i]['id'] for i in out['st']['coins']];out['ids']=ids
            saved=self.r.setdefault('small_states',{}).get(str(lab))
            if saved and sorted(saved.get('order',[]))==sorted(ids):out['order']=[ids.index(x) for x in saved['order']];out['user']=True
            else:out['order']=list(out['auto']);out['user']=False
            self.sm=out;self.ssel=out['order'][min(1,len(out['order'])-1)];self.zoom=None;self.blink_on=False;self.small_draw()
        if lab in cache and sorted(cache[lab]['ids'])==sorted(self.r['coins'][i]['id'] for i in states.members(self.r,lab)):return done(cache[lab])
        def run():
            out=work()
            if not isinstance(out,Exception):self.small_cache=getattr(self,'small_cache',{});self.small_cache[lab]=dict(out,ids=[self.r['coins'][i]['id'] for i in out['st']['coins']])
            self.app.q.put(('call',lambda:done(self.small_cache.get(lab,out) if not isinstance(out,Exception) else out)))
        threading.Thread(target=run,daemon=True).start()
    def small_draw(self):
        C=self.C;cv=self.cv;cv.delete('all');sm=self.sm;G=sm['G'];order=sm['order'];n=len(order)
        for w in self.chips.winfo_children():w.destroy()
        self.title.set(f"{review.die_name(self.r,'obv',self.label)}  ·  within the die");self.comes.set('THIS COIN COMES')
        loose=[self.r['coins'][i]['id'] for i in states.members(self.r,self.label) if i not in sm['st']['coins']]
        self.subtxt.set(f'{n} coins lined up, in order of striking (left = earlier). You judge the order; the colours show where two coins differ.'
                        +(f"   Could not be lined up, so left out: {', '.join(loose)}. Check {'it is' if len(loose)==1 else 'they are'} really this die." if loose else ''))
        for w in self.side.winfo_children()[3:]:w.pack_forget()
        T=112 if n<=7 else 84;x=6;y=6;self.spos={}
        w=max(400,cv.winfo_width());cols=max(1,(w-10)//(T+26))
        for t,k in enumerate(order):
            xx=6+(t%cols)*(T+26);yy=6+(t//cols)*(T+40);self.spos[k]=(xx,yy)
            key=('s',k,T)
            if key not in self.imgs:self.imgs[key]=_rounded_photo(G[k],T,r=T//2)
            tag=f's{k}';cv.create_image(xx,yy,image=self.imgs[key],anchor='nw',tags=(tag,))
            if k==self.ssel:cv.create_oval(xx-3,yy-3,xx+T+3,yy+T+3,outline=C['ACCENT'],width=3,tags=(tag,))
            cv.create_text(xx,yy+T+12,text=f"{t+1}. {sm['ids'][k][-8:]}",anchor='w',font=C['F_TILE'],fill=C['TEXT'],tags=(tag,))
            if t<n-1 and (t%cols)<cols-1:cv.create_text(xx+T+13,yy+T/2,text='›',font=C['F_BODY'],fill=C['MUTED'])
            cv.tag_bind(tag,'<ButtonPress-1>',lambda e,k=k:self.small_press(k,e))
        rows=(n-1)//cols+1;by=6+rows*(T+40)+10
        cv.create_text(6,by,anchor='nw',font=C['F_SMALL'],fill=C['MUTED'],
                       text=('Your order.' if sm['user'] else f"Suggested order: agrees with {sm['agree']:.0%} of the pairs.")+'  Drag a coin, or use Earlier / Later.  Click the big picture to zoom there, click again to zoom out.')
        # big view: selected coin against the one before it (or after, for the first)
        i=order.index(self.ssel);j=order[i-1] if i>0 else (order[1] if n>1 else None)
        self.big_y=by+26;BS=min(460,max(280,cv.winfo_height()-self.big_y-20));self.BS=BS
        if j is not None:
            d=states.difference(sm['P'],sm['ok'],self.ssel,j)
            src=G[j] if self.blink_on else G[self.ssel]
            rgb=cv2.cvtColor(src,cv2.COLOR_GRAY2RGB).astype(np.float32)
            pos=np.clip(d,0,3)/3;neg=np.clip(-d,0,3)/3
            for m,col in ((pos,(255,149,0)),(neg,(10,132,255))):
                for ch in range(3):rgb[...,ch]=rgb[...,ch]*(1-.8*m)+col[ch]*.8*m
            img=np.clip(rgb,0,255).astype(np.uint8)
            if self.zoom:
                zx,zy=self.zoom;R=int(img.shape[0]/5);zx=min(max(R,zx),img.shape[1]-R);zy=min(max(R,zy),img.shape[0]-R);img=img[zy-R:zy+R,zx-R:zx+R]
            im=Image.fromarray(img).resize((BS,BS),Image.LANCZOS);self.big_img=ImageTk.PhotoImage(im)
            cv.create_image(6,self.big_y,image=self.big_img,anchor='nw',tags=('big',))
            cv.tag_bind('big','<Button-1>',self.small_zoom)
            cv.create_text(BS+30,self.big_y,anchor='nw',font=C['F_BODY'],fill=C['TEXT'],width=360,
                text=f"Coin {i+1} compared with coin {order.index(j)+1}" + ('  (showing coin '+str(order.index(j)+1)+')' if self.blink_on else ''))
            yy=self.big_y+30
            for col,t in (('#ff9500',f'Raised on coin {i+1} only: a possible new die break, so coin {i+1} is later'),('#0a84ff',f'Raised on coin {order.index(j)+1} only: filled or worn since'),('#c8c8cd','The highest parts of the design are left out: that is where coins wear')):
                cv.create_oval(BS+30,yy+3,BS+42,yy+15,fill=col,outline='');cv.create_text(BS+50,yy,anchor='nw',text=t,font=C['F_SMALL'],fill=C['TEXT'],width=330);yy+=34
            bl=tk.Label(cv,text='Blink the two',bg=C['BG'],fg=C['ACCENT'],font=C['F_SMALL']);bl.bind('<Button-1>',lambda e:self.small_blink())
            cv.create_window(BS+30,yy+6,window=bl,anchor='nw')
        cv.configure(scrollregion=(0,0,w,self.big_y+BS+20))
        # right panel and sidebar
        cid=sm['ids'][self.ssel];self.sel_title.set(cid);self.sel_info.set(f'{i+1} of {n} in this die')
        self.big.configure(image='');[x.configure(image='',text='') for x in self.nb];self.nb_title.set('')
        self.b_early.configure(state='normal' if i>0 else 'disabled');self.b_late.configure(state='normal' if i<n-1 else 'disabled')
        if sm['user']:self.b_keep.grid_remove()
        else:self.b_keep.configure(text='Accept order');self.b_keep.grid()
        self.evidence.set('Order kept as you set it. Moves save on their own.' if sm['user'] else 'Order suggested from the marks each coin shows. Moving a coin saves your order; Accept order keeps this one as it is.')
        self.dec.configure(text='Order set by you.' if sm['user'] else 'None yet.');self.loc.delete('all')
        self.foot.set('For dies with few coins the order is judged by eye; the colours only point to where the coins differ.')
    def small_press(self,k,e):
        self.sdrag=(k,e.x,e.y)
        if k!=self.ssel:self.ssel=k;self.zoom=None;self.blink_on=False;self.small_draw()
    def small_zoom(self,e):
        if self.zoom:self.zoom=None
        else:
            f=self.sm['G'].shape[1]/self.BS;self.zoom=(int((self.cv.canvasx(e.x)-6)*f),int((self.cv.canvasy(e.y)-self.big_y)*f))
        self.small_draw()
    def small_blink(self):self.blink_on=not self.blink_on;self.small_draw()
    def small_move(self,step):
        o=self.sm['order'];i=o.index(self.ssel);j=i+step
        if 0<=j<len(o):o[i],o[j]=o[j],o[i];self.small_keep()
    def small_keep(self):
        sm=self.sm;sm['user']=True
        self.r.setdefault('small_states',{})[str(self.label)]={'order':[sm['ids'][k] for k in sm['order']]}
        self.app.save();self.small_draw();self.app.status.set('Saved. Order of the coins in this die kept.')
    def small_drop(self,e):
        d=getattr(self,'sdrag',None);self.sdrag=None
        if not d or abs(e.x-d[1])+abs(e.y-d[2])<8:return
        k=d[0];x,y=self.cv.canvasx(e.x),self.cv.canvasy(e.y)
        best=min(((abs(x-(px+50))+abs(y-(py+50)),m) for m,(px,py) in self.spos.items() if m!=k),default=None)
        if not best:return
        o=[m for m in self.sm['order'] if m!=k];t=o.index(best[1])+(1 if x>self.spos[best[1]][0]+50 else 0);o.insert(t,k);self.sm['order']=o;self.small_keep()
