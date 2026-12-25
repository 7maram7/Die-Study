"""'Links' page: the die-link network (dots or coin photos), the diagonal table and the two-row diagram, with the key numbers.
All of them show the same dies in the same order (Sequence page), and a die clicked or typed in stays chosen from one to the other."""
import tkinter as tk,threading,queue,math
from tkinter import ttk,filedialog,font as tkfont
from pathlib import Path
from PIL import Image,ImageTk
from . import network,linkchart,printrows,sequence,study,widgets,naming
from .bigview import wheel

HEX=lambda c:'#%02x%02x%02x'%c
GREEN,RED=HEX(network.OBV),HEX(network.REV)
DARK,PALE,FAINT='#1e7e64','#8fc7b7','#dfe5e8'          # cells of the diagonal table: 2 or more coins, 1 coin, not part of the choice
STEP,ROW=34,232                                         # the diagram in rows: from one reverse die to the next, height of a row
CW,CH=34,23                                            # a cell at full zoom
LEFT,TOP=66,30                                         # room for the die numbers beside the table
side_of=lambda v:'obv' if v[0]=='o' else 'rev'

class LinksView:
    def __init__(self,app,parent,sidebar,C,Segmented):
        self.app=app;self.C=C;self.r=app.result;self.places={};self.faces={};self.failed=set();self.tk={};self.sel=None;self.mark=None;self.pl=None;self.hits=[];self.g=None;self.u2=None;self.want=[[],[]];self.tree=None;self.chains=None;self.drag=None;self.sc=None;self.sig=None;self.full=True;self.job=0;self.todo=queue.Queue();self.done=queue.Queue()
        w=self.win=tk.Frame(parent,bg=C['BG']);self.stale=False
        bar=ttk.Frame(w,padding=(16,12,16,10));bar.pack(fill='x')
        self.view=tk.StringVar(value='Network');s=Segmented(bar,[(x,x) for x in ('Network','Diagonal','Diagram')],self.view,self.show,bg=C['BG']);s.configure(width=270);self.view_seg=s
        ttk.Button(bar,text='Save…',width=6,command=self.save).pack(side='right')          # packed first: always in view, however narrow the window
        self.fit_btn=ttk.Button(bar,text='Fit',width=4,command=self.fit);self.fit_btn.pack(side='right',padx=(10,2));s.pack(side='left')
        self.chain=ttk.Combobox(bar,state='readonly',width=19);self.chain.pack(side='left',padx=(12,0));self.chain.bind('<<ComboboxSelected>>',lambda e:(self.chain.selection_clear(),self.choose(None,draw=False),self.show()))
        self.which=tk.StringVar(value='all');q=self.which_seg=Segmented(bar,[('All reverses','all'),('Shared only','shared')],self.which,self.switched,bg=C['BG']);q.configure(width=190);q.pack(side='left',padx=(12,0))
        self.look=tk.StringVar(value='Dots');self.look_seg=Segmented(w,[('Dots','Dots'),('Photos','Photos')],self.look,self.looked,bg=C['BG']);self.look_seg.configure(width=126)
        tk.Frame(w,height=1,bg=C['LINE']).pack(fill='x')
        self.side=tk.Frame(sidebar,bg=C['SIDE']);self._tall=None;self.side.bind('<Configure>',lambda e:self.win.after_idle(self.reshape));self.finder=Finder(self,self.side);self.finder.box.pack(fill='x',pady=(0,12));self.panel=tk.Frame(self.side,bg=C['SIDE']);self.panel.pack(fill='both',expand=True)      # the die you clicked, or the numbers of the study
        box=ttk.Frame(w);box.pack(fill='both',expand=True)
        self.foot=tk.StringVar();ttk.Label(box,textvariable=self.foot,style='Muted.TLabel').pack(side='bottom',anchor='w',padx=16,pady=(4,8))
        cv=self.cv=tk.Canvas(box,bg=C['BG'],highlightthickness=0);self.sb=ttk.Scrollbar(box,command=self.bar_moved);cv.pack(fill='both',expand=True);self.step=STEP;self.ry=0;self.laid=None;self.hot=None;self.back=None
        cv.bind('<ButtonPress-1>',self.press);cv.bind('<B1-Motion>',self.motion);cv.bind('<ButtonRelease-1>',self.release);cv.bind('<Double-Button-1>',self.double);cv.bind('<Configure>',self.resized)
        wheel(cv,self.wheeled);cv.bind('<Shift-MouseWheel>',lambda e:self.along(e.delta*3 if abs(e.delta)<40 else e.delta/120*40))
        cv.bind('<Command-MouseWheel>',lambda e:self.closer(-e.delta*3 if abs(e.delta)<40 else -e.delta/120*40))
        try:
            cv.bind('<Command-TouchpadScroll>',lambda e:self.closer(-((int(e.delta)&0xffff)-(0x10000 if int(e.delta)&0x8000 else 0))))
            cv.bind('<TouchpadScroll>',lambda e:self.along((int(e.delta)>>16)-(0x10000 if (int(e.delta)>>16)&0x8000 else 0)),add='+')
        except tk.TclError:pass
        cv.bind('<Escape>',lambda e:self.pick(None));cv.bind('<Motion>',self.hover);cv.bind('<Leave>',lambda e:(self.heat(None),self.hint()))
        self.alive=True;threading.Thread(target=self.reader,daemon=True).start();self.update(first=True);self.poll()
    def close(self):self.alive=False;self.todo.put(None);self.win.destroy();self.side.destroy()

    # ---------------------------------------------------------- what is shown
    def update(self,first=False):
        """The study changed (or the page just opened)."""
        self.stale=False
        r=self.r=self.app.result;self.chains=network.build(r);self.names=network.names(r);self.nums=network.numbers(r);self.ex=network.examples(r);sig=repr([c['edges'] for c in self.chains])
        ids={v:r['coins'][x[0]]['id'] for v,x in self.ex.items()}                # another star, another photo
        for v in [v for v in self.faces if self.faces[v][0]!=ids.get(v)]:self.faces.pop(v);self.tk={k:i for k,i in self.tk.items() if k[0]!=v}
        self.failed&=set()
        self.big=[k for k,c in enumerate(self.chains) if len(c['nodes'])>2];pairs=len(self.chains)-len(self.big)
        obs=lambda c:sum(v[0]=='o' for v in c['nodes'])
        self.options=['all']+self.big+(['pairs'] if pairs else [])
        self.chain.configure(values=[f"All ({len(self.chains)} groups)"]+[f"Chain {i}:  {obs(self.chains[k])} obv, {len(self.chains[k]['nodes'])-obs(self.chains[k])} rev" for i,k in enumerate(self.big,1)]+([f'{pairs} single pairs'] if pairs else []))
        if first or self.chain.current()<0 or self.chain.current()>=len(self.options):self.chain.current(1 if self.big and sum(len(c['nodes']) for c in self.chains)>150 else 0)
        if any(v not in self.names for v in self.chosen()):self.sel=None
        self.count={v:0 for v in self.names};self.at_home={v:k for k,c in enumerate(self.chains) for v in c['nodes']}
        for c in r['coins']:
            if c.get('same_coin_as') or c.get('removed'):continue
            for s,k in (('obv','o'),('rev','r')):
                if s in c.get('die',{}):self.count[f"{k}{int(c['die'][s])}"]=self.count.get(f"{k}{int(c['die'][s])}",0)+1
        self.partners={}
        for c in self.chains:
            for o,rv,v in c['edges']:self.partners.setdefault(o,{})[rv]=v;self.partners.setdefault(rv,{})[o]=v
        order=repr([sequence.state(r).get(k) for k in ('flip','moves','rules')]);same=order==getattr(self,'_order',None);self._order=order
        if sig!=self.sig or not same:self.sig=sig;self.show(keep=not first)
        else:
            if self.sc:self.sc['names']=self.names
            self.draw();self.fill()
    def shown(self):
        k=self.options[self.chain.current()] if self.chains else 'all'
        return list(self.chains) if k=='all' else [c for c in self.chains if len(c['nodes'])==2] if k=='pairs' else [self.chains[k]]
    def obs(self):return {int(v[1:]) for c in self.shown() for v in c['nodes'] if v[0]=='o'}
    def chosen(self):
        """The dies chosen now: none, one, or the two of a pair."""
        return () if self.sel is None else self.sel if isinstance(self.sel,tuple) else (self.sel,)
    def marked(self):
        """The dies to stand out: those chosen, or those of the bar clicked in the panel."""
        if self.sel is not None:return set(self.chosen())
        return set(self.group(self.mark)) if self.mark else None
    def lone(self,v):return v[0]=='r' and len(self.partners.get(v,()))<2
    def switched(self):
        if self.which.get()=='shared' and any(self.lone(v) for v in self.chosen()):self.sel=None
        self.show(keep=True)
    def show(self,keep=False):
        """Draw the view from scratch. keep: stay where the user was looking, as far as the picture is still the same."""
        v=self.view.get();net=v=='Network';cv=self.cv;self.finder.close()
        if net:self.look_seg.place(in_=cv,relx=1,x=-14,y=12,anchor='ne');tk.Misc.lift(self.look_seg)
        else:self.look_seg.place_forget()
        self.fill();cv.delete('all');self.hits=[]
        if not self.chains:cv.create_text(30,40,anchor='nw',text='No coin has both an obverse and a reverse die yet.',font=self.C['F_BODY'],fill=self.C['MUTED']);self.foot.set('');return
        self.job+=1;job=self.job
        if not net:return self.ordered(job,keep)
        C=self.shown();need=[c for c in C if self.key(c) not in self.places and network.stored(self.r,c) is None]
        if sum(len(c['nodes']) for c in need)<120:
            for c in need:self.places[self.key(c)]=network.layout(c)
            return self.placed(C,keep)
        self.sc=None;self.foot.set('');cv.create_text(30,40,anchor='nw',text='Arranging the dies…',font=self.C['F_BODY'],fill=self.C['MUTED'])
        def work():
            out={self.key(c):network.layout(c) for c in need};self.done.put(('layout',job,out,C))
        threading.Thread(target=work,daemon=True).start()
    def ordered(self,job,keep):
        """The order of the Sequence page. A long chain takes a second or two the first time, so that is done in the background."""
        P=sequence.links(self.r);todo=[]
        for c in self.shown():
            o=[int(v[1:]) for v in c['nodes'] if v[0]=='o'];p=sequence.only(P,o)
            if len(o)>60 and not sequence.known(self.r,p):todo.append((o,p))
        if not todo:
            old=self.pl;self.pl=linkchart.plan(self.r,self.obs(),self.which.get()=='shared');self.win.update_idletasks()
            if not (keep and old and (old['rows'],old['cols'])==(self.pl['rows'],self.pl['cols'])):self.g=self.u2=None;self.ry=0
            self.arr=linkchart.arrows(self.r,self.pl['rows']);self.index();self.draw()
            if self.sel is not None and self.g_new:self.look_at()
            return
        self.pl=None;self.foot.set('');self.cv.create_text(30,40,anchor='nw',text='Working out the order…',font=self.C['F_BODY'],fill=self.C['MUTED'])
        threading.Thread(target=lambda:self.done.put(('order',job,[(p,sequence.auto_order(o,p)) for o,p in todo],keep)),daemon=True).start()
    def index(self):
        self.laid=None;self.away=False;self.hot=None;pl=self.pl;self.row={f'o{o}':i for i,o in enumerate(pl['rows'])};self.col={f'r{r}':j for j,r in enumerate(pl['cols'])};self.cells=[(self.row[f'o{o}'],self.col[f'r{r}'],v) for (o,r),v in pl['links'].items()]
        xr,xo,self.wide=linkchart.spots(pl);self.spot={**{f'r{r}':x for r,x in xr.items()},**{f'o{o}':x for o,x in xo.items()}};self.g_new=self.g is None and self.u2 is None
    def key(self,c):return tuple(c['edges'])
    def placed(self,C,keep=False):
        self.sc=network.scene(C,[network.stored(self.r,c) or self.places[self.key(c)] for c in C],self.r);self.adj={}
        for o,r,v in self.sc['edges']:self.adj.setdefault(o,{})[r]=v;self.adj.setdefault(r,{})[o]=v
        self.sc['all']=dict(self.sc['pos'])
        if self.which.get()=='shared' and any(not self.lone(v) for v in self.sc['pos'] if v[0]=='r'):           # the same picture without the reverse dies found with one obverse
            gone={v for v in self.sc['pos'] if self.lone(v)};self.sc['pos']={v:p for v,p in self.sc['pos'].items() if v not in gone};self.sc['edges']=[e for e in self.sc['edges'] if e[1] not in gone]
            for c in C:                                           # a chain with nothing shared has nothing to show here
                if all(r in gone for _,r,_ in c['edges']):
                    for v in c['nodes']:self.sc['pos'].pop(v,None)
        self.win.update_idletasks()
        if keep and not self.full:self.draw()
        else:
            self.fit()
            if self.sel is not None and not all(v in self.sc['pos'] for v in self.chosen()):self.sel=None;self.fill();self.draw()
    def looked(self):self.draw()

    # ---------------------------------------------------------- where we look
    def fit(self):
        v=self.view.get();W,H=max(200,self.cv.winfo_width()),max(200,self.cv.winfo_height())
        if v=='Network':
            if not self.sc or not self.sc['pos']:return
            xs,ys=zip(*self.sc['pos'].values());x0,x1,y0,y1=min(xs)-1,max(xs)+1,min(ys)-1,max(ys)+1.2;w,h=x1-x0,y1-y0
            self.u=min(150,(W-20)/w,(H-20)/h);self.o=[(W-w*self.u)/2-x0*self.u,(H-h*self.u)/2-y0*self.u];self.full=True;return self.draw()
        if not self.pl:return
        if v=='Diagonal':self.g=None
        else:
            if self.sel is not None:self.sel=None;self.fill()
            self.u2=[0,self.least()];self.step=28;self.ry=0
        self.draw()
    def resized(self,e):
        v=self.view.get()
        if v=='Network':
            if self.sc:self.fit() if self.full else self.draw()
        elif self.pl:
            if v=='Diagonal' and self.g and self.g['full']:self.g=None
            self.draw_soon()
    def zoom(self,f,at=None):
        x,y=at or (self.cv.winfo_width()/2,self.cv.winfo_height()/2);v=self.view.get()
        if v=='Diagonal':
            g=self.g
            if not g:return
            cw,ch=min(CW,max(g['cw0'],g['cw']*f)),min(CH,max(g['ch0'],g['ch']*f));g['x']=x-(x-g['x'])*cw/g['cw'];g['y']=y-(y-g['y'])*ch/g['ch'];g.update(cw=cw,ch=ch,full=cw<=g['cw0'] and ch<=g['ch0']);self.keep_in();return self.draw_soon()
        if v=='Diagram' and self.in_rows():
            if self.sel is not None:return
            L,H=self.layout();top=(self.ry+y)/max(1,len(L)*ROW);self.step=max(28,min(64,self.step*f));L,H=self.layout();self.ry=top*len(L)*ROW-y;return self.draw_soon()
        if v=='Diagram':
            if not self.u2 or self.sel is not None:return
            u=min(64,max(self.least(),self.u2[1]*f));self.u2=[x-(x-self.u2[0])*u/self.u2[1],u];self.keep_in();return self.draw_soon()
        if not self.sc:return
        u=min(420,max(5,self.u*f));k=u/self.u;self.o=[x-(x-self.o[0])*k,y-(y-self.o[1])*k];self.u=u;self.full=False;self.draw_soon()
    def closer(self,px):self.zoom(math.exp(-max(-60,min(60,px))*.006),(self.cv.winfo_pointerx()-self.cv.winfo_rootx(),self.cv.winfo_pointery()-self.cv.winfo_rooty()))
    def wheeled(self,px):
        if self.view.get()=='Diagram' and self.sel is None and self.in_rows():self.ry+=px;self.hot=None;return self.draw_soon()
        self.zoom(math.exp(-max(-60,min(60,px))*.006),(self.cv.winfo_pointerx()-self.cv.winfo_rootx(),self.cv.winfo_pointery()-self.cv.winfo_rooty()))
    def along(self,dx):
        """Two fingers sideways, or Shift and the wheel: along the diagram."""
        if dx and self.view.get()=='Diagram' and self.u2 and self.sel is None and not self.in_rows():self.u2[0]+=dx;self.keep_in();self.draw_soon()
    def least(self):return max(.5,min(64,(self.cv.winfo_width()-70)/max(1,self.wide)))          # the whole diagram in the window
    def keep_in(self):
        """The table or diagram cannot be dragged out of the window."""
        W,H=self.cv.winfo_width(),self.cv.winfo_height()
        if self.view.get()=='Diagonal':
            g=self.g;w,h=len(self.pl['cols'])*g['cw'],len(self.pl['rows'])*g['ch'];g['x']=LEFT if w<=W-LEFT-14 else min(LEFT,max(W-14-w,g['x']));g['y']=TOP if h<=H-TOP-8 else min(TOP,max(H-8-h,g['y']))
        else:w=self.wide*self.u2[1];self.u2[0]=(W-w)/2 if w<=W-70 else min(40,max(W-40-w,self.u2[0]))
    def look_at(self):
        """Bring the chosen die or pair into view, close enough to read."""
        c=[v for v in self.chosen()]
        if not c or not self.pl:return
        W,H=self.cv.winfo_width(),self.cv.winfo_height()
        if self.view.get()=='Diagonal' and self.g:
            v=c[0];n=lambda x:self.row.get(x,self.col.get(x));other=c[1] if len(c)>1 else None
            if any(n(x) is None for x in c):return
            near=[n(x) for x in self.partners.get(v,()) if n(x) is not None];m=n(other) if other else (sorted(near)[len(near)//2] if near else 0);i,j=(n(v),m) if v[0]=='o' else (m,n(v))
            g=self.g;g.update(cw=max(g['cw'],CW),ch=max(g['ch'],CH),full=False);g['x']=LEFT+(W-LEFT)/2-(j+.5)*g['cw'];g['y']=TOP+(H-TOP)/2-(i+.5)*g['ch'];self.keep_in();self.draw()
    def move(self,dx,dy,o):
        v=self.view.get()
        if v=='Diagonal' and self.g:self.g['x'],self.g['y']=o[0]+dx,o[1]+dy;self.g['full']=False;self.keep_in()
        elif v=='Diagram' and self.in_rows():self.ry=(o[1]-dy) if self.sel is None else self.ry
        elif v=='Diagram' and self.u2:self.u2[0]=o[0]+dx;self.keep_in()
        elif v=='Network':self.o=[o[0]+dx,o[1]+dy];self.full=False
    def draw_soon(self):
        if not getattr(self,'_soon',None):self._soon=self.win.after(12,lambda:(setattr(self,'_soon',None),self.draw()))
    def xy(self,v):x,y=self.sc['pos'][v];return self.o[0]+x*self.u,self.o[1]+y*self.u

    # ---------------------------------------------------------- drawing
    def draw(self):
        v=self.view.get()
        if v=='Network':
            if self.sb.winfo_manager():self.sb.pack_forget()
            return self.draw_net()
        rows=v=='Diagram' and self.pl and self.sel is None and self.in_rows()
        if rows and not self.sb.winfo_manager():self.sb.pack(side='right',fill='y',before=self.cv);self.win.update_idletasks()
        if not rows and self.sb.winfo_manager():self.sb.pack_forget()
        if rows and self.back:self.show_row(self.back)          # after the scroll bar is there: it makes the rows narrower
        if rows:self.back=None
        if not self.pl:return
        self.cv.delete('all');self.hits=[];self.want[0]=[]
        if v=='Diagonal':self.draw_grid()
        elif self.sel is not None:self.draw_one()
        elif rows:self.draw_lines()
        else:self.draw_rows()
        self.request();self.hint()
    def num(self,v):return self.nums[v]
    def draw_grid(self):
        """The diagonal table: a row for every obverse die, a column for every reverse die, both in order of use."""
        c=self.cv;C=self.C;pl=self.pl;W,H=c.winfo_width(),c.winfo_height();R,K=len(pl['rows']),len(pl['cols'])
        if self.g is None:
            cw,ch=min(CW,(W-LEFT-14)/max(1,K)),min(CH,(H-TOP-8)/max(1,R));self.g=dict(x=LEFT,y=TOP,cw=cw,ch=ch,cw0=cw,ch0=ch,full=True)
        g=self.g;g['cw0'],g['ch0']=min(CW,(W-LEFT-14)/max(1,K)),min(CH,(H-TOP-8)/max(1,R))
        if g['cw']<g['cw0']:g['cw']=g['cw0']
        if g['ch']<g['ch0']:g['ch']=g['ch0']
        self.keep_in();cw,ch,x0,y0=g['cw'],g['ch'],g['x'],g['y'];X=lambda j:x0+j*cw;Y=lambda i:y0+i*ch;xe,ye=min(W,X(K)),min(H,Y(R))
        i0,i1=max(0,int((TOP-y0)/ch)),min(R,int((H-y0)/ch)+1);j0,j1=max(0,int((LEFT-x0)/cw)),min(K,int((W-x0)/cw)+1)
        m=self.marked();one=self.sel if isinstance(self.sel,str) else None;pair=self.sel if isinstance(self.sel,tuple) else None;near=set(self.partners.get(one,())) if one else set();small=(C['F_SMALL'][0],10);bold=(C['F_SMALL'][0],11,'bold')
        band='#eaf4f0'
        for v in (m or ()) if self.sel is not None else ():
            if v in self.row:i=self.row[v];c.create_rectangle(LEFT,Y(i),xe,max(Y(i+1),Y(i)+1.5),fill=band,outline='')
            if v in self.col:j=self.col[v];c.create_rectangle(X(j),TOP,max(X(j+1),X(j)+1.5),ye,fill=band,outline='')
        for i in near if ch>=12 else ():
            if i in self.row:c.create_rectangle(LEFT,Y(self.row[i]),xe,Y(self.row[i]+1),fill=band,outline='')
        k=1 if ch>=12 else next(s for s in (10,20,50,100,500) if s*ch>=24)
        for i in range(i0-i0%k,i1,k):
            if Y(i)>=TOP-1:c.create_line(LEFT,Y(i),xe,Y(i),fill='#eef0f2')
        for i,j in pl['cuts']:
            if len(pl['cuts'])<60 or ch>=6:c.create_line(LEFT,Y(i),xe,Y(i),fill='#c3cbd0');c.create_line(X(j),TOP,X(j),ye,fill='#c3cbd0')
        gap=1.5 if cw>=12 and ch>=9 else .6 if min(cw,ch)>=5 else 0;grow=max(0,(2.6-min(cw,ch))/2);text=cw>=17 and ch>=13
        for i,j,n in self.cells:
            if not (i0<=i<i1 and j0<=j<j1):continue
            o,r=f"o{pl['rows'][i]}",f"r{pl['cols'][j]}";on=m is None or o in m or r in m
            if pair:on=(o,r)==pair
            f=(DARK if n>1 or one or pair else PALE) if on else ('#a9cfc3' if (o in near or r in near or (pair and (o in pair or r in pair))) else FAINT);big=grow+(1 if on and m is not None and ch<8 else 0)
            c.create_rectangle(X(j)+gap-big,Y(i)+gap-big,X(j+1)-gap+big,Y(i+1)-gap+big,fill=f,outline='')
            if text:c.create_text((X(j)+X(j+1))/2,(Y(i)+Y(i+1))/2,text=str(n),font=bold if on and m is not None else small,fill='white' if f==DARK else C['TEXT'] if f!=FAINT else '#75808a')
        if pair and pair[0] in self.row and pair[1] in self.col:
            x,y=X(self.col[pair[1]]+.5),Y(self.row[pair[0]]+.5);q=max(8,cw*.62)
            if ch<16:c.create_oval(x-q,y-q,x+q,y+q,outline=C['TEXT'],width=2)
        # the die numbers stay in view while the table moves under them
        c.create_rectangle(0,0,W,TOP-1,fill=C['BG'],outline='');c.create_rectangle(0,0,LEFT-1,H,fill=C['BG'],outline='')
        pick=set(self.chosen());last=-99
        for i in range(i0,i1):
            v=f"o{pl['rows'][i]}";y=Y(i)+ch/2
            if y<TOP or (v not in pick and (ch<12 and i%k)) or (pick and v not in pick and ch<12 and any(abs(Y(self.row[p]+.5)-y)<13 for p in pick if p in self.row)):continue
            c.create_text(LEFT-8,max(y,TOP+8),anchor='e',text=self.names[v],font=bold if v in pick or v in near else small,fill=C['TEXT'] if v in pick or v in near else C['MUTED'])
        for j in range(j0,j1):
            v=f"r{pl['cols'][j]}";x=X(j)+cw/2
            if x<LEFT-2:continue
            if v in pick:c.create_text(min(W-22,max(LEFT+14,x)),TOP-10,text=self.names[v] if cw<20 else self.num(v),font=bold,fill=C['TEXT'])
            elif cw>=20:c.create_text(x,TOP-10,text=self.num(v),font=(small[0],10 if len(self.num(v))<5 else 8) if v not in near else bold,fill=C['MUTED'] if v not in near else C['TEXT'])
        if cw<20 and not any(v in self.col for v in pick):c.create_text(LEFT,TOP-12,anchor='w',text='REVERSE DIES, IN THE ORDER OF THE SEQUENCE',font=C['F_SECTION'],fill=C['MUTED'])
        c.create_text(12,TOP-12,anchor='w',text='OBV',font=C['F_SECTION'],fill=C['MUTED'])
    def arrow(self,x,x2,y):
        d=min(26,9+abs(x2-x)*.09);self.cv.create_line(x,y,(x+x2)/2,y+2*d,x2,y,smooth=True,fill=self.C['TEXT'],width=2,arrow='last',arrowshape=(9,10,4))
    def draw_rows(self):
        """The two-row diagram of everything shown: reverse dies above, obverse dies below."""
        c=self.cv;C=self.C;pl=self.pl;W,H=c.winfo_width(),c.winfo_height()
        if self.u2 is None:self.u2=[40,max(self.least(),32)]          # opens close enough to read; Fit shows all of it
        self.u2[1]=max(self.least(),self.u2[1]);self.keep_in();x0,u=self.u2;yt,yb=max(70,H*.2),min(H-80,H*.74);X=lambda v:x0+self.spot[v]*u;m=self.marked();small=(C['F_SMALL'][0],10);bold=(C['F_SMALL'][0],11,'bold')
        see=lambda x:-30<x<W+30
        L=[(f'o{o}',f'r{r}',n) for (o,r),n in pl['links'].items()]
        for o,r,n in sorted(L,key=lambda e:m is not None and (e[0] in m or e[1] in m)):
            a,b=X(o),X(r)
            if max(a,b)<0 or min(a,b)>W:continue
            on=m is None or o in m or r in m;c.create_line(b,yt+6,a,yb-6,fill='#93a29c' if on else '#e6e9e8',width=max(1,min(1+min(n,8)*.45,u*.35)))
        for o,A,B in self.arr:
            q=linkchart.nearest([f'r{r}' for r in A],[f'r{r}' for r in B],{v:X(v) for v in self.col})
            if q and u>=8:self.arrow(X(q[0]),X(q[1]),yt+8)
        for v in list(self.col)+list(self.row):
            x=X(v)
            if not see(x):continue
            top=v[0]=='r';y=yt if top else yb;on=m is None or v in m;q=max(1.6,min(5,u*.3));c.create_oval(x-q,y-q,x+q,y+q,fill=(RED if top else GREEN) if on else '#d5dade',outline='');self.hits.append((x,y,max(q,u/2),v))
        def labels(vs,y,make,font):
            last=-1e9;w=tkfont.Font(font=font).measure
            for v in sorted(vs,key=lambda v:(X(v))):               # a number that would touch the one before it is left out until there is room
                x=X(v)
                if not see(x):continue
                s=make(v);q=w(s)/2
                if x-q>=last+3:c.create_text(x,y,text=s,font=font,fill=C['TEXT'] if m is None or v in m else '#a5afb6');last=x+q
        if u>=8:labels(self.col,yt-14,self.num,small);labels(self.row,yb+16,lambda v:self.names[v] if u>=46 else self.num(v),bold)
        if u>=20 and not pl['none']:
            for o,n in pl['hidden'].items():
                x=X(f'o{o}')
                if see(x):c.create_text(x,yb+32,text=f'+{n}',font=small,fill=C['MUTED'])
        c.create_text(14,18,anchor='w',text='REVERSE DIES',font=C['F_SECTION'],fill=RED);c.create_text(14,H-14,anchor='w',text='OBVERSE DIES, IN THE ORDER OF THE SEQUENCE',font=C['F_SECTION'],fill=GREEN)
    # the same diagram when it is too long for the window: cut into rows that go on like lines of text (as in the PDF)
    def in_rows(self):return bool(self.pl) and self.wide*32>self.cv.winfo_width()-70
    def layout(self):
        """[(obverse dies, reverse dies, {die: x})] for the width of the window, and the height of the canvas."""
        W,H=self.cv.winfo_width(),self.cv.winfo_height();room=max(300,W-84);k=(W,round(self.step,1))
        if self.laid and self.laid[0]==k:return self.laid[1],H
        s=self.step;out=[];kr=max(6,int(room/s));ko=max(4,int(room/max(s,46)))
        for A,B in printrows.lines(self.pl,ko,kr):
            q=min(s,room/max(1,len(B)));x={f'r{r}':56+q*(j+.5) for j,r in enumerate(B)};want=[];last=0
            for o in A:
                p=[x[f'r{r}']-56 for r in B if (o,r) in self.pl['links']];last=sum(p)/len(p) if p else last;want.append(last)
            t=min(max(s,46),room/len(A));x.update({f'o{o}':56+v for o,v in zip(A,linkchart.settle(want,t,room-t/2))});out.append((A,B,x))
        self.at_row={f'o{o}':i for i,(A,B,_) in enumerate(out) for o in A}|{f'r{r}':i for i,(A,B,_) in enumerate(out) for r in B};self.laid=(k,out);return out,H
    def show_row(self,v):
        """Bring the row with this die into view (coming back from the picture of one die)."""
        if self.view.get()!='Diagram' or not self.in_rows():return
        L,H=self.layout();i=self.at_row.get(v)
        if i is not None and not self.ry<=i*ROW<=self.ry+H-ROW:self.ry=(i+.5)*ROW-H/2
    def bar_moved(self,what,n,unit=None):
        L,H=self.layout();self.ry=float(n)*len(L)*ROW if what=='moveto' else self.ry+int(n)*(ROW if unit=='units' else H*.9);self.draw_soon()
    def draw_lines(self):
        c=self.cv;C=self.C;pl=self.pl;L,H=self.layout();W=c.winfo_width();full=len(L)*ROW+16;self.ry=max(0,min(self.ry,full-H));self.sb.set(self.ry/full,min(1,(self.ry+H)/full));m=self.marked();self.away=False
        small=(C['F_SMALL'][0],10);tiny=(C['F_SMALL'][0],9);bold=(C['F_SMALL'][0],11,'bold');w=tkfont.Font(font=bold).measure;ws=tkfont.Font(font=small).measure;wt=tkfont.Font(font=tiny).measure;amber='#b26a00';GREY='#a5afb6'
        hot=self.hot if self.hot in self.at_row else None;near={hot,*self.partners.get(hot,())} if hot else None
        lit=lambda v:v in near if hot else m is None or v in m
        edge=lambda o,r:hot in (o,r) if hot else m is None or o in m or r in m
        top=lambda i:8+i*ROW-self.ry;at=lambda v:(L[self.at_row[v]][2][v],top(self.at_row[v])+(66 if v[0]=='r' else 174))
        for i,(A,B,x) in enumerate(L):
            y0=top(i)
            if y0>H or y0+ROW<0:continue
            yt,yb=y0+66,y0+174;here={f'o{o}' for o in A};c.create_text(24,(yt+yb)/2,text=str(i+1),font=(C['F_HEAD'][0],15,'bold'),fill=GREY)
            if i:c.create_line(16,y0-4,W-12,y0-4,fill='#eef0f2')
            E=[(o,f'r{r}',n) for r in B for o,n in self.partners.get(f'r{r}',{}).items() if o in here]
            for o,r,n in sorted(E,key=lambda e:edge(*e[:2])):c.create_line(x[r],yt+6,x[o],yb-6,fill='#93a29c' if edge(o,r) else '#e6e9e8',width=1+min(n,8)*.45)
            for o,P,Q in self.arr:
                if f'o{o}' in here:
                    q=linkchart.nearest([f'r{r}' for r in P],[f'r{r}' for r in Q],{v:p for v,p in x.items() if v[0]=='r'})
                    if q:self.arrow(x[q[0]],x[q[1]],yt+8)
            step=(x[f'r{B[1]}']-x[f'r{B[0]}']) if len(B)>1 else 99
            flat=max([ws(self.num(f'r{r}')) for r in B],default=0)+2<=step
            far={f'r{r}':sorted((o for o in self.partners.get(f'r{r}',()) if o in self.at_row and o not in here),key=self.at_row.get) for r in B};F=[x[v] for v in far if far[v]]
            for r in B:
                v=f'r{r}';on=lit(v);p=x[v];c.create_oval(p-4.5,yt-4.5,p+4.5,yt+4.5,fill=RED if on else '#d5dade',outline='');self.hits.append((p,yt,max(8,min(15,step/2)),v));t=self.num(v)
                c.create_text(p,yt-14,text=t,font=small,fill=C['TEXT'] if on else GREY) if flat else c.create_text(p,yt-9,text=t,font=tiny,fill=C['TEXT'] if on else GREY,angle=90,anchor='w')
                if far[v]:                                      # goes on in another row: a dashed line with the name of the obverse die; pointing at it shows the whole line
                    self.away=True
                    if v==hot:continue
                    k=len(far[v])-1;o=far[v][0];room=min([abs(q-p) for q in F if q!=p]+[2*(p-28),2*(W-8-p)])-4;more=f' +{k}' if k else '';y1=yt-(22 if flat else 13+wt(t))
                    s=next((q for q in (self.names[o]+more,self.num(o)+more,f'+{k+1}') if wt(q)<=room),'');f=amber if on else '#e3d3bd'
                    c.create_line(p,y1,p,y1-15,fill=f,width=1.5,dash=(3,3));c.create_text(p,y1-22,text=s,font=tiny,fill=f);self.hits.append((p,y1-15,max(8,min(14,step/2)),v))
            last=-1e9
            for o in sorted(A,key=lambda o:x[f'o{o}']):
                v=f'o{o}';on=lit(v);p=x[v];c.create_oval(p-5,yb-5,p+5,yb+5,fill=GREEN if on else '#d5dade',outline='');self.hits.append((p,yb,16,v));t=self.names[v]
                if p-w(t)/2<last+3:t=self.num(v)
                if p-w(t)/2>=last+2:c.create_text(p,yb+15,text=t,font=bold,fill=C['TEXT'] if on else GREY);last=p+w(t)/2
                if not any(q in x for q in self.partners.get(v,())):         # its reverse dies all stand in other rows
                    k=sorted((q for q in self.partners.get(v,()) if q in self.at_row),key=self.at_row.get)
                    if k:
                        self.away=True
                        if v!=hot:s=self.names[k[0]]+(f' +{len(k)-1}' if len(k)>1 else '');s=s if wt(s)<=42 else self.num(k[0]);f=amber if on else '#e3d3bd';c.create_line(p,yb+24,p,yb+36,fill=f,width=1.5,dash=(3,3));c.create_text(p,yb+43,text=s,font=tiny,fill=f)
                elif pl['hidden'].get(o) and not pl['none']:c.create_text(p,yb+29,text=f"+{pl['hidden'][o]}",font=small,fill=C['MUTED'])
        if hot:                                                 # the whole lines to the partners in other rows, as far as the window goes
            ends=[]
            for v in sorted((v for v in self.partners.get(hot,()) if v in self.at_row and self.at_row[v]!=self.at_row[hot]),key=lambda v:at(v)[0]):
                (a,b),(d,e)=at(hot),at(v);y=max(0,min(H,e))
                if y!=e and e!=b:d=a+(d-a)*(y-b)/(e-b);ends.append((d,y,v))
                c.create_line(a,b,d,y,fill=amber,width=2.5);c.create_oval(a-6,b-6,a+6,b+6,fill=RED if hot[0]=='r' else GREEN,outline='')
                if y==e:c.create_oval(d-6,e-6,d+6,e+6,fill=RED if v[0]=='r' else GREEN,outline='')
            for up in (True,False):                              # out of sight: where the line is going, at the edge of the window
                last=30
                for d,y,v in sorted(q for q in ends if (q[1]==0)==up):
                    s=f'{self.names[v]}, row {self.at_row[v]+1}';k=w(s)/2+6;d=max(last+k,min(W-k-6,d));last=d+k+4
                    if d+k>W:continue
                    y=14 if up else H-14;c.create_rectangle(d-k,y-9,d+k,y+9,fill=C['BG'],outline=amber);c.create_text(d,y,text=s,font=bold,fill=amber)
    def heat(self,v):
        """The die under the pointer stands out in the rows, with the whole lines to its partners in other rows."""
        v=v if isinstance(v,str) and self.view.get()=='Diagram' and self.sel is None and self.in_rows() and not self.drag else None
        if v!=self.hot:self.hot=v;self.draw()
    def draw_one(self):
        """The diagram of one die (or pair): the die, its partners with their photos, and what these were used with as well."""
        c=self.cv;C=self.C;W,H=c.winfo_width(),c.winfo_height();me=self.chosen()[-1] if isinstance(self.sel,tuple) else self.sel;up=me[0]=='r';mine=self.partners.get(me,{})
        place=lambda v:(self.spot.get(v,1e9),int(v[1:]));mates=sorted(mine,key=place);others=sorted({x for v in mates for x in self.partners[v] if x==me or self.which.get()=='all' or not (x[0]=='r' and self.lone(x))},key=place)
        if not mates:c.create_text(30,40,anchor='nw',text=f'{self.names[me]} has no coin with a known die on the other side.',font=C['F_BODY'],fill=C['MUTED']);return
        big=min(140,H*.24,(W-40)/len(mates)*.92);photo=big>=26;big=big if photo else 9;q=min(112,H*.2);ya=q/2+48;yb=H-big/2-64
        if not up:ya,yb=H-q/2-60,big/2+44
        x={v:20+(W-40)*(k+.5)/len(mates) for k,v in enumerate(mates)};s=min(150,(W-60-q)/max(1,len(others)-1));k0=others.index(me);left=(W-q-20-s*(len(others)-1))/2
        xo={v:left+(k+.5)*s if k<k0 else left+k0*s+q/2+10 if k==k0 else left+(k-.5)*s+q+20 for k,v in enumerate(others)};sg=1 if up else -1;ry=ya+sg*(q/2-8)              # the dots stand level with the inner edge of the photo
        y1=lambda v:ya+sg*q/2 if v==me else ry;y2=yb-sg*big/2;pair=self.sel if isinstance(self.sel,tuple) else None
        for v in others:
            if v!=me:
                for w,n in self.partners[v].items():
                    if w in x:c.create_line(xo[v],ry,x[w],y2,fill='#dde2e4',width=.8+.4*min(n,6))
        for w,n in mine.items():
            on=not pair or w in pair;c.create_line(xo[me],y1(me),x[w],y2,fill=DARK if on else '#a9cfc3',width=1+.7*min(n,6))
        each=(W-40)/len(mates);t=.7 if each*.7>=22 else .88
        if each*t>=9:
            for w,n in mine.items():
                if n<2 and each*t<20:continue                      # no room for every number: those of one coin are left out
                a,b=xo[me]+(x[w]-xo[me])*t,y1(me)+(y2-y1(me))*t;c.create_oval(a-10,b-10,a+10,b+10,fill=C['BG'],outline=DARK,width=1.5);c.create_text(a,b,text=str(n),font=(C['F_SMALL'][0],11,'bold'),fill=C['TEXT'])
        for v in others:
            if v==me:continue
            c.create_oval(xo[v]-5,ry-5,xo[v]+5,ry+5,fill=RED if up else GREEN,outline=C['BG']);self.hits.append((xo[v],ry,max(8,min(16,s/2)),v))
        last=-1e9
        for v in others:
            if v==me or xo[v]-last<(24 if s>=24 else 26):continue
            c.create_text(xo[v],ry-sg*15,text=self.num(v),font=(C['F_SMALL'][0],10),fill=C['MUTED']);last=xo[v]
        def coin(v,x_,y,d):
            col=RED if v[0]=='r' else GREEN;r=d/2;im=self.image(v,int(d*.95));c.create_oval(x_-r,y-r,x_+r,y+r,fill=C['BG'],outline=DARK if v in self.chosen() else '#cfd5da',width=3 if v in self.chosen() else 1)
            if im:c.create_image(x_,y,image=im)
            elif v in self.failed:c.create_oval(x_-6,y-6,x_+6,y+6,fill=col,outline='')
            if v not in self.faces:self.want[0].append(v)
            self.hits.append((x_,y,r,v))
        coin(me,xo[me],ya,q);bold=(C['F_BODY'][0],C['F_BODY'][1],'bold');c.create_text(xo[me],ya-sg*(q/2+13),text=self.names[me],font=bold,fill=C['TEXT'])
        room=(W-40)/len(mates);last=-1e9
        for v in mates:
            if photo:coin(v,x[v],yb,big)
            else:c.create_oval(x[v]-5,yb-5,x[v]+5,yb+5,fill=GREEN if up else RED,outline=C['BG']);self.hits.append((x[v],yb,max(7,room/2),v))
            if x[v]-last>=(26 if room<44 else 0):c.create_text(x[v],yb+sg*(big/2+13),text=self.names[v] if room>=52 else self.num(v),font=bold if room>=60 else (C['F_SMALL'][0],10,'bold'),fill=C['TEXT']);last=x[v]
            n=sum(1 for z in self.partners[v] if self.lone(z)) if up and self.which.get()=='shared' else 0
            if n and room>=52:c.create_text(x[v],yb+big/2+30,text=f'+{n} used only here' if room>=110 else f'+{n}',font=(C['F_SMALL'][0],10),fill=C['MUTED'])
        for o,A,B in self.arr:
            if not up and f'o{o}'==me and photo:
                z=linkchart.nearest([f'r{r}' for r in A],[f'r{r}' for r in B],x)
                if z:self.arrow(x[z[0]],x[z[1]],yb+big/2+4)
    def near_net(self):
        m=self.marked()
        if m is None or not m&set(self.sc['pos']):return None
        return m if self.sel is None or isinstance(self.sel,tuple) else m|set(self.adj.get(self.sel,{}))
    def draw_net(self):
        c=self.cv;C=self.C;sc=self.sc
        if not sc:return
        c.delete('all');u=self.u;W,H=c.winfo_width(),c.winfo_height();n=sc['n'];photos=self.look.get()=='Photos';near=self.near_net()
        small=photos and .8*u<24;photos=photos and not small;P={v:self.xy(v) for v in sc['pos']}
        for o,r,v in sc['edges']:
            on=near is None or (self.sel==(o,r) if isinstance(self.sel,tuple) else self.sel in (o,r) if self.sel else o in near or r in near);c.create_line(*P[o],*P[r],width=max(1,network.width(v)*u*(1.25 if near and on else 1)),fill='#8f9891' if on else '#e6e9e6')
        fs=max(8,min(15,int(.23*u)));font=(C['F_SMALL'][0],fs);labels=.23*u>=6.5;want=[]
        for v,(x,y) in P.items():
            R=max(2.5,network.radius(v,n,photos)*u)
            if x<-R-60 or y<-R-30 or x>W+R+60 or y>H+R:continue
            on=near is None or v in near;col=GREEN if v[0]=='o' else RED
            im=self.image(v,int(1.86*R)) if photos else None
            if photos and v not in self.faces and v not in self.failed:want.append(v)
            if im:
                c.create_oval(x-R,y-R,x+R,y+R,fill=C['BG'],outline=col if on else '#d9dcd9',width=max(2,.035*u) if v not in self.chosen() else max(4,.07*u));c.create_image(x,y,image=im)
                if not on:c.create_oval(x-R,y-R,x+R,y+R,fill=C['BG'],outline='',stipple='gray50')
            else:c.create_oval(x-R,y-R,x+R,y+R,fill=col if on else ('#cfe6da' if v[0]=='o' else '#f7d5cd'),outline=C['TEXT'] if v in self.chosen() else C['BG'],width=2 if v in self.chosen() else 1)
            if labels or (near and on):c.create_text(x,y+R+2,anchor='n',text=network.label(sc,v),font=font if labels else (font[0],10),fill=C['TEXT'] if on else '#b9bfc5')
        self.want[0]=want;self.request()
        moved=any(v in self.r.get('network',{}).get('pos',{}) for v in sc['pos'])
        self.small=small;self.hint()
        if moved:
            t=c.create_text(W-14,H-12,anchor='se',text='Undo my arrangement',font=C['F_SMALL'],fill=C['ACCENT'],tags=('tidy',));c.tag_raise(t)
    def image(self,v,px):
        f=self.faces.get(v)
        if not f or px<12:return None
        q=px if px<80 else px//8*8;k=(v,q)
        if k not in self.tk:
            if len(self.tk)>1500:self.tk.clear()
            self.tk[k]=ImageTk.PhotoImage(f[1].resize((q,q),Image.LANCZOS))
        return self.tk[k]

    # ---------------------------------------------------------- photos, read in the background
    def request(self):
        """The photos of the panel and of the picture, those on screen first; what was asked for an earlier view is dropped."""
        want=[v for v in dict.fromkeys(self.want[1][:3]+self.want[0]+self.want[1]) if v not in self.faces and v not in self.failed]
        if want==getattr(self,'_asked',None):return
        self._asked=want
        while True:
            try:self.todo.get_nowait()
            except queue.Empty:break
        for v in want:self.todo.put((v,[(i,self.r['coins'][i]['id']) for i in self.ex.get(v,[])[:4]]))
    def reader(self):
        while self.alive:
            x=self.todo.get()
            if x is None:return
            v,tries=x;got=None
            if v in self.faces:continue
            for i,cid in tries:                     # the next best coin when a photo cannot be read
                try:got=(tries[0][1],network.face(*study.crop(self.r,i,'obv' if v[0]=='o' else 'rev')));break
                except Exception:pass
            self.done.put(('face',v,got))
    def poll(self):
        if not self.alive or not self.win.winfo_exists():return
        new=[]
        for _ in range(40):
            try:x=self.done.get_nowait()
            except queue.Empty:break
            if x[0]=='layout':
                self.places.update(x[2])
                if x[1]==self.job and self.view.get()=='Network':self.placed(x[3])
            elif x[0]=='order':
                for p,o in x[2]:sequence.learn(self.r,p,o)
                if x[1]==self.job and self.view.get()!='Network':self.ordered(x[1],x[3])
            else:
                if x[2]:self.faces[x[1]]=x[2]
                else:self.failed.add(x[1])
                new.append(x[1])
        if new:
            if set(new)&set(self.want[0]):self.draw()
            self.painted(new)
        self.win.after(200,self.poll)

    # ---------------------------------------------------------- mouse
    def at(self,e):
        """What is under the mouse: a die, a pair (a cell of the diagonal table), or nothing."""
        view=self.view.get()
        if view=='Network':
            if not self.sc:return None
            ph=self.look.get()=='Photos' and .8*self.u>=24;best=None
            for v in self.sc['pos']:
                x,y=self.xy(v);d=math.hypot(e.x-x,e.y-y)
                if d<=max(7,network.radius(v,self.sc['n'],ph)*self.u)+2 and (best is None or d<best[0]):best=(d,v)
            return best and best[1]
        if not self.pl:return None
        if view=='Diagram':
            best=min(((math.hypot(e.x-x,e.y-y),v) for x,y,r,v in self.hits if math.hypot(e.x-x,e.y-y)<=max(r,7)),default=None);return best and best[1]
        g=self.g
        if not g:return None
        i,j=(e.y-g['y'])/g['ch'],(e.x-g['x'])/g['cw'];R,K=self.pl['rows'],self.pl['cols']
        if e.x<LEFT:return f'o{R[int(i)]}' if e.y>=TOP and 0<=i<len(R) and g['ch']>=9 else None
        if e.y<TOP:return f'r{K[int(j)]}' if 0<=j<len(K) and g['cw']>=9 else None
        tol=max(0,(5-min(g['cw'],g['ch'])/2));best=None               # small cells: the nearest one within a few pixels
        for a,b,_ in self.cells:
            d=max(abs(i-a-.5)*g['ch']-g['ch']/2,abs(j-b-.5)*g['cw']-g['cw']/2)
            if d<=tol and (best is None or d<best[0]):best=(d,(f'o{R[a]}',f'r{K[b]}'))
        return best and best[1]
    def press(self,e):
        self.hot=None
        self.cv.focus_set();self.finder.close();v=self.view.get()
        if v=='Network':
            if not self.sc:return
            if 'tidy' in self.cv.gettags('current'):
                for c in self.shown():network.forget(self.r,c)
                self.app.save();self.drag=None;return self.show()
        self.drag=dict(v=self.at(e),x=e.x,y=e.y,o=list(self.o) if v=='Network' else [self.g['x'],self.g['y']] if v=='Diagonal' and self.g else [0,self.ry] if v=='Diagram' and self.in_rows() else list(self.u2 or (0,0)),far=False)
        if v=='Network' and self.drag['v']:self.drag['p']=self.sc['pos'][self.drag['v']]
    def motion(self,e):
        d=self.drag
        if not d:return
        dx,dy=e.x-d['x'],e.y-d['y']
        if not d['far'] and math.hypot(dx,dy)<5:return
        d['far']=True
        if 'p' in d:self.sc['pos'][d['v']]=(d['p'][0]+dx/self.u,d['p'][1]+dy/self.u)
        else:self.move(dx,dy,d['o'])
        self.draw_soon()
    def release(self,e):
        d=self.drag;self.drag=None
        if not d:return
        if not d['far']:return self.pick(d['v'])
        if 'p' in d:
            c=next(c for c in self.shown() if d['v'] in c['nodes']);network.keep(self.r,c,{**self.sc['all'],**self.sc['pos']});self.app.save()
    def double(self,e):
        v=self.at(e)
        if isinstance(v,str):self.open(v)
    def hover(self,e):
        v=self.at(e);self.cv.configure(cursor=widgets.HAND if v else '');self.heat(v)
        if v is None:return self.hint()
        n=lambda k:f"{k} coin{'s' if k!=1 else ''}"
        if self.hot==v and v is not None:
            row=self.at_row[v];P=sorted((q for q in self.partners.get(v,()) if q in self.at_row),key=lambda q:(self.at_row[q]!=row,self.at_row[q],self.spot[q]))
            if any(self.at_row[q]!=row for q in P):
                P.sort(key=lambda q:self.at_row[q]==row);return self.foot.set(f"{self.names[v]}  ·  {n(self.count.get(v,0))}, used with "+', '.join(self.names[q]+(f' (row {self.at_row[q]+1})' if self.at_row[q]!=row else '') for q in P[:7])+(f' and {len(P)-7} more' if len(P)>7 else ''))
        self.foot.set(f"{self.names[v[0]]} + {self.names[v[1]]}  ·  {n(self.partners[v[0]][v[1]])}" if isinstance(v,tuple) else f"{self.names[v]}  ·  {n(self.count.get(v,0))}, used with {len(self.partners.get(v,()))} {'reverse' if v[0]=='o' else 'obverse'} die{'s' if len(self.partners.get(v,()))!=1 else ''}")
    def hint(self):
        """The line under the picture when the mouse is on nothing."""
        v=self.view.get()
        if not self.chains:return
        if v=='Network':t='Zoom in to see the photos.' if getattr(self,'small',False) else 'Scroll to zoom, drag to move around. Click a die to see its links; drag a die to arrange the picture.'
        elif not self.pl:return
        elif v=='Diagonal':t='Each square is a pair of dies; dark means 2 or more coins. Click a square or a die number. Scroll to zoom, drag to move around.'
        elif self.sel is not None:t='Numbers are coins. Click any die to go on to it, or an empty place to see the whole diagram.'
        elif self.in_rows():t='Rows go on like lines of text. ⌘ and scroll: larger or smaller. Click a die to see it with its partners only.'+('  Dashed: goes on in another row, point at it.' if self.away else '')
        else:t='Scroll to zoom, drag to move along. Click a die to see it with its partners only.'
        if v!='Network' and self.which.get()=='shared':
            if self.pl['none']:t='No reverse die here was used with two obverse dies, so all are shown.  '+t
            elif v=='Diagram' and self.sel is None and self.pl['hidden']:t+='  “+3”: three more reverse dies, used only with that obverse.'
        if v=='Diagram' and any(linkchart.nearest([f'r{r}' for r in A],[f'r{r}' for r in B],self.spot) for _,A,B in self.arr):t+='  Arrows: used first → used later, from Stages.'
        self.foot.set(t)
    def choose(self,v,draw=True):
        if v is None and self.sel is not None:self.back=self.chosen()[0]
        if v is not None:self.mark=None
        self.sel=v
        if draw:self.draw();self.fill()
    def pick(self,v):
        """A click on a die, a pair or nothing (nothing: back to the numbers of the study)."""
        if v is None and self.sel is None and self.mark:self.mark=None
        self.choose(v)
    def go(self,v):
        """Show a die or a pair wherever it is: its chain, and all reverse dies if it is one the picture leaves out."""
        first=v[0] if isinstance(v,tuple) else v;self.sel=v;self.mark=None
        if first not in self.at_home:self.fill();return self.draw()
        k=self.at_home[first];now=self.options[self.chain.current()];again=False
        if first not in {x for c in self.shown() for x in c['nodes']}:self.chain.current(self.options.index(k) if k in self.options else self.options.index('pairs') if 'pairs' in self.options else 0);again=True
        if self.which.get()=='shared' and (any(self.lone(x) for x in self.chosen()) or (self.view.get()=='Diagonal' and all(self.lone(x) for x in self.partners[first]) and first[0]=='o')):self.which.set('all');self.which_seg.draw();again=True
        if again:self.g=self.u2=None;self.full=True;self.show()
        else:self.draw()
        self.fill()
        if self.view.get()=='Diagonal':self.look_at()
        elif self.view.get()=='Network' and self.sc and first in self.sc['pos'] and not self.full:self.o=[self.cv.winfo_width()/2-self.sc['pos'][first][0]*self.u,self.cv.winfo_height()/2-self.sc['pos'][first][1]*self.u];self.draw()
    def open(self,v):
        a=self.app;a.view.set('dies');a.switch_view();a.side.set('obv' if v[0]=='o' else 'rev');a.seen=None;a.refresh(keep=int(v[1:]))

    # ---------------------------------------------------------- the panel at the side
    def group(self,mark):
        """The dies of one bar: (side letter, coins), 6 = six or more."""
        k,n=mark;return sorted((v for v in self.names if v[0]==k and (self.count.get(v,0)==n if n<6 else self.count.get(v,0)>5)),key=lambda v:[int(x) if x.isdigit() else 0 for x in self.num(v).split('.')])
    def rank(self,v):
        """Place of an obverse die in the order of its chain, and how many there are; for a reverse die the first and last place of its obverses."""
        k=self.at_home.get(v)
        if k is None:return None
        o=[int(x[1:]) for x in self.chains[k]['nodes'] if x[0]=='o'];p=sequence.only(sequence.links(self.r),o)
        if len(o)<2 or (len(o)>60 and not sequence.known(self.r,p)):return None
        at={f'o{x}':i for i,x in enumerate(sequence.ordered_chain(self.r,o,p),1)};q=[at[x] for x in ((v,) if v[0]=='o' else self.partners[v])];return min(q),max(q),len(o)
    def reshape(self):
        """The window became higher or lower, the sidebar wider or narrower: the numbers and bars are drawn to fit."""
        if not self.alive or not self.side.winfo_exists():return
        now=(self.tall(),self.side.winfo_width()//12)
        if now!=self._tall:
            if self._tall is not None and self.chains is not None and self.tree is None and self.sel is None:self.fill()
            self._tall=now
    def fill(self):
        p=self.panel;C=self.C;bg=C['SIDE'];self.tree=None;self.pics={};self.want[1]=[]
        for x in p.winfo_children():x.destroy()
        room=max(230,self.side.winfo_width()-14)
        L=lambda text,font=C['F_SMALL'],fg=C['TEXT'],pad=(0,0),parent=None,**k:tk.Label(parent or p,text=text,bg=bg,fg=fg,font=font,justify='left',anchor='w',wraplength=room,**k).pack(anchor='w',pady=pad)
        link=lambda text,fn,pad=(8,0):widgets.Link(p,text,fn,color=C['ACCENT'],font=C['F_SMALL'],bg=bg).pack(anchor='w',pady=pad)
        n=lambda k:f"{k:,} coin{'s' if k!=1 else ''}"
        if isinstance(self.sel,tuple):
            o,r=self.sel;L(f'{self.names[o]}  +  {self.names[r]}',C['F_DIE']);k=self.partners[o].get(r,0);L(f'{n(k)} with this pair',fg=C['MUTED'])
            f=tk.Frame(p,bg=bg);f.pack(anchor='w',pady=(10,0));w=min(150,(room-12)//2)
            for v in (o,r):
                b=tk.Frame(f,bg=bg);b.pack(side='left',padx=(0,10));self.photo(b,v,w);widgets.Link(b,self.names[v],lambda v=v:self.pick(v),color=C['ACCENT'],font=C['F_BODY'],bg=bg).pack()
            L('ITS COINS',C['F_SECTION'],C['MUTED'],(14,4));ids=[i for i,c in enumerate(self.r['coins']) if not c.get('removed') and not c.get('same_coin_as') and c.get('die',{}).get('obv')==int(o[1:]) and c.get('die',{}).get('rev')==int(r[1:])]
            t=ttk.Treeview(p,show='tree',height=min(10,max(1,len(ids))),selectmode='browse',style='Side.Treeview');t.pack(fill='x')
            m=tkfont.Font(font=C['F_BODY']).measure
            for i in ids:
                x=full=self.r['coins'][i]['id']
                while m(x)>room-34 and len(x)>8:x=x[:-2].rstrip('…')+'…'
                t.insert('','end',iid=str(i),text=x)
            t.bind('<Motion>',lambda e:self.foot.set(self.r['coins'][int(k)]['id']) if (k:=t.identify_row(e.y)) else None);t.bind('<Leave>',lambda e:self.hint())
            t.bind('<<TreeviewSelect>>',lambda e:t.selection() and self.win.after_idle(lambda i=int(t.selection()[0]):self.app.show_coin(i)));L('Click a coin to open it on the Dies page.',fg=C['MUTED'],pad=(4,0));link('Back to the numbers',lambda:self.pick(None),(12,0))
        elif self.sel is not None:
            v=self.sel;m=self.partners.get(v,{});L(self.names[v],C['F_DIE']);L(n(self.count.get(v,0)),fg=C['MUTED']);self.photo(p,v,min(170,room),(10,2))
            if v in self.ex:L(self.r['coins'][self.ex[v][0]]['id'],fg=C['MUTED'])
            q=self.rank(v)
            if q:L((f'Place {q[0]} of {q[2]} in the order' if v[0]=='o' else f'Its obverses: place {q[0]} of {q[2]} in the order' if q[0]==q[1] else f'Its obverses: places {q[0]} to {q[1]} of {q[2]} in the order'),pad=(8,0))
            # the links first, from below: the list takes the height that is left
            for text,fn in (('Back to the numbers',lambda:self.pick(None)),('Open this die on the Dies page',lambda:self.open(v))):widgets.Link(p,text,fn,color=C['ACCENT'],font=C['F_SMALL'],bg=bg).pack(side='bottom',anchor='w',pady=(6,0))
            L(('REVERSE' if v[0]=='o' else 'OBVERSE')+f" DIES USED WITH IT ({len(m)})",C['F_SECTION'],C['MUTED'],(12,4))
            if m:self.dies(sorted(m,key=lambda x:(-m[x],int(x[1:]))),lambda x:f'{self.names[x]}  ·  {n(m[x])}')
            else:L('None: the other side of its coins has no die yet.',fg=C['MUTED'])
        elif self.mark:
            k,c=self.mark;G=self.group(self.mark);self.bars(k,room);L(f"{len(G):,} {'obverse' if k=='o' else 'reverse'} die{'s' if len(G)!=1 else ''} known from {n(c) if c<6 else '6 or more coins'}",C['F_HEAD'],pad=(10,4))
            widgets.Link(p,'Back to the numbers',lambda:self.pick(None),color=C['ACCENT'],font=C['F_SMALL'],bg=bg).pack(side='bottom',anchor='w',pady=(6,0))
            def text(x):m=sorted(self.partners.get(x,()),key=lambda y:int(y[1:]));return self.names[x]+(f"  ·  with {self.names[m[0]]}"+(f' and {len(m)-1} more' if len(m)>1 else '') if m else '')
            self.dies(G,text)
        else:self.numbers(L,link,room)
        self.request()
    def photo(self,parent,v,size,pad=(0,2)):
        l=tk.Label(parent,bg=self.C['SIDE'],bd=0);l.pack(anchor='w',pady=pad);self.pics[v]=(l,size);self.want[1].append(v);self.painted([v])
        if v not in self.faces:l.blank=ImageTk.PhotoImage(Image.new('RGBA',(size,size),(0,0,0,0)));l.configure(image=l.blank)          # keeps its room until the photo is read
    def dies(self,vs,text):
        """A list of dies with their photos; only the photos in view are read."""
        ttk.Style().configure('Links.Treeview',background=self.C['SIDE'],fieldbackground=self.C['SIDE'],borderwidth=0,rowheight=46,font=self.C['F_BODY'],indent=0)
        f=tk.Frame(self.panel,bg=self.C['SIDE']);f.pack(fill='both',expand=True);t=self.tree=ttk.Treeview(f,show='tree',height=1,selectmode='browse',style='Links.Treeview');sb=ttk.Scrollbar(f,command=t.yview);sb.pack(side='right',fill='y');t.pack(side='left',fill='both',expand=True)
        t.pics={};base=list(self.want[1])
        for v in vs:t.insert('','end',iid=v,text='  '+text(v))
        def seen():
            t.job=None
            if t is not self.tree or not t.winfo_exists():return
            rows=dict.fromkeys(filter(None,(t.identify_row(y) for y in range(4,t.winfo_height(),40))));self.painted(rows);self.want[1]=base+[v for v in rows if v not in t.pics];self.request()
        t.job=None
        def later(*x):
            if t.job is None:t.job=t.after(60,seen)
        t.configure(yscrollcommand=lambda *x:(sb.set(*x),later()));t.bind('<Configure>',later)
        t.bind('<<TreeviewSelect>>',lambda e:t.selection() and self.win.after_idle(lambda s=t.selection()[0]:self.go(s)))
    def painted(self,vs):
        """Photos just read go to their places in the panel."""
        for v in vs:
            f=self.faces.get(v)
            if not f:continue
            if v in self.pics and self.pics[v][0].winfo_exists():l,q=self.pics[v];l.im=ImageTk.PhotoImage(f[1].resize((q,q),Image.LANCZOS));l.configure(image=l.im)
            t=self.tree
            if t is not None and t.winfo_exists() and t.exists(v) and v not in t.pics:t.pics[v]=ImageTk.PhotoImage(f[1].resize((40,40),Image.LANCZOS));t.item(v,image=t.pics[v])
    def bars(self,k,room):
        """How many dies are known from 1, 2, 3 … coins. A click on a bar lists its dies."""
        C=self.C;H=self.tall();c=tk.Canvas(self.panel,width=room,height=H+48,bg=C['SIDE'],highlightthickness=0);c.pack(anchor='w',pady=(12,0));v=[len(self.group((k,n))) for n in range(1,7)];m=max(v+[1]);s=room/6;base=H+30;col=DARK if k=='o' else '#c2452d'
        c.create_text(0,7,anchor='w',text=('OBVERSE' if k=='o' else 'REVERSE')+' DIES, BY NUMBER OF COINS',font=C['F_SECTION'],fill=C['MUTED'])
        for i,n in enumerate(v):
            on=self.mark in (None,(k,i+1));h=max(1.5 if n else 0,(H-14)*n/m);x=i*s;tag=f'b{i}'
            c.create_rectangle(x,16,x+s,base+18,fill=C['SIDE'],outline='',tags=(tag,));c.create_rectangle(x+4,base-h,x+s-4,base,fill=col if on else '#cfd6da',outline='',tags=(tag,))
            c.create_text(x+s/2,base-h-8,text=f'{n:,}',font=C['F_SMALL'],fill=C['TEXT'],tags=(tag,));c.create_text(x+s/2,base+10,text='1 coin' if i==0 else str(i+1) if i<5 else '6 +',font=C['F_TILE2'],fill=C['MUTED'],tags=(tag,))
            if n:c.tag_bind(tag,'<ButtonRelease-1>',lambda e,q=(k,i+1):self.stand_out(q));c.tag_bind(tag,'<Enter>',lambda e:c.configure(cursor=widgets.HAND));c.tag_bind(tag,'<Leave>',lambda e:c.configure(cursor=''))
        c.create_line(0,base,room,base,fill='#b9c2c8')
    def tall(self):return 86 if self.app.root.winfo_height()>830 else 54          # bars that leave room for the rest in a low window
    def stand_out(self,q):
        self.mark=None if self.mark==q else q;self.sel=None
        if self.mark==('r',1) and self.which.get()=='shared':self.which.set('all');self.which_seg.draw();self.fill();return self.show()       # dies with one coin are never shared
        self.fill();self.draw()
    def numbers(self,L,link,room):
        C=self.C;bg=C['SIDE'];p=self.panel
        s=linkchart.stats(self.r);L('THE WHOLE STUDY',C['F_SECTION'],C['MUTED'],(0,6));L(f"{s['coins']:,} coins, {s['pairs']:,} die pairs",C['F_BODY'])
        g=tk.Frame(p,bg=bg);g.pack(fill='x',pady=(10,0));g.grid_columnconfigure(0,weight=1)
        num=lambda x:'–' if x is None else f'{x:,}';pc=lambda x:'–' if x is None else f'{x:.0%}';rg=lambda x:'–' if not x else f'{round(x[0]):,}–{round(x[1]):,}'
        rows=[('','Obv','Rev'),('Dies found',num(s['obverse_dies']),num(s['reverse_dies'])),('Coins per die',num(s['coins_per_obverse']),num(s['coins_per_reverse'])),
              ('Likely dies in all',num(s['estimated_obverse_dies']),num(s['estimated_reverse_dies'])),('   range',rg(s['obverse_range']),rg(s['reverse_range'])),('Coverage',pc(s['obverse_coverage']),pc(s['reverse_coverage']))]
        for i,row in enumerate(rows):
            for j,x in enumerate(row):tk.Label(g,text=x,bg=bg,font=C['F_SECTION'] if i==0 else C['F_SMALL'],fg=(GREEN if j==1 else RED) if i==0 else C['MUTED'] if j==0 or i==4 else C['TEXT']).grid(row=i,column=j,sticky='w' if j==0 else 'e',padx=(0 if j==0 else 14,0),pady=1)
        if s['obverse_warnings'] or s['reverse_warnings']:L('The estimates are rough for this study.',fg='#b25e00',pad=(6,0))
        widgets.Link(p,'What do these numbers mean?',self.explain,color=C['ACCENT'],font=C['F_SMALL'],bg=bg).pack(side='bottom',anchor='w',pady=(4,0))
        self.bars('o',room);self.bars('r',room);L('Click a bar to see its dies.',fg=C['MUTED'],pad=(2,0))
        if s['largest_chain'] and self.tall()>60:
            pairs=len(self.chains)-len(self.big);L(f"{len(self.big):,} chain{'s' if len(self.big)!=1 else ''} of linked dies, and {pairs:,} pair{'s' if pairs!=1 else ''} linked to nothing else.",pad=(6,0))
    def explain(self):
        C=self.C;s=linkchart.stats(self.r);w=tk.Toplevel(self.app.root);w.title('What do these numbers mean?');w.configure(bg=C['BG']);w.transient(self.app.root);f=ttk.Frame(w,padding=22);f.pack()
        def P(h,t):ttk.Label(f,text=h,font=(C['F_BODY'][0],C['F_BODY'][1],'bold')).pack(anchor='w',pady=(0,1));ttk.Label(f,text=t,font=C['F_BODY'],wraplength=520,justify='left').pack(anchor='w',pady=(0,11))
        P('Likely dies in all','How many dies the mint probably used, including ones you have not found. It is worked out from the number of coins and dies in the study (Esty 2011). The range is where the true number falls about 95 times in 100, if the coins were a random sample. Coins from auctions and collections are not, so read it as rough.')
        P('Coverage','The share of all the coins struck that came from dies you have already found. The closer to 100%, the fewer dies are missing.')
        P('Dies by number of coins','The bars: how many dies are known from one coin, from two, and so on. Many dies with one coin mean that many dies are probably still unseen, or broke early.')
        for side in ('obverse','reverse'):
            if s[side+'_warnings']:P(f'Take care: {side}',('; '.join(s[side+'_warnings'])+'.').capitalize())
        fo,fr=s['obverse_freq'],s['reverse_freq'];P('For a publication',f"Dies known from 1 / 2 / 3 / 4 / 5 or more coins: obverse {' / '.join(map(str,fo))}, reverse {' / '.join(map(str,fr))}. All the numbers are written under the diagram when you save it.")
        ttk.Button(f,text='Close',command=w.destroy).pack(anchor='e');w.bind('<Escape>',lambda e:w.destroy())

    # ---------------------------------------------------------- saving
    def save(self):
        v=self.view.get();r=self.r;k=self.options[self.chain.current()] if self.chains else 'all'
        if not self.chains or (v=='Network' and not self.sc) or (v!='Network' and not self.pl):return
        part='' if k=='all' else ' single pairs' if k=='pairs' else f' chain {self.big.index(k)+1}'
        kinds={'Network':[('Picture (PNG)','.png'),('Drawing that stays sharp at any size (SVG)','.svg')],'Diagonal':[('Picture (PNG)','.png'),('Drawing that stays sharp at any size (SVG)','.svg'),('Spreadsheet (CSV)','.csv')],
               'Diagram':[('To print, cut into lines (PDF)','.pdf'),('One long drawing (SVG)','.svg')]}[v];ext=kinds[0][1]
        path=filedialog.asksaveasfilename(parent=self.app.root,initialdir=str(self.app.out),initialfile=f"{r['name']} die link {v.lower()}{part}{ext}",defaultextension=ext,filetypes=kinds)
        if path:self.write(path)
    def write(self,path):
        v=self.view.get();r=self.r;k=self.options[self.chain.current()];ext=Path(str(path)).suffix.lower()
        if v!='Network':
            obs=None if k=='all' else self.obs();shared=self.which.get()=='shared';title=r['name']+('' if k=='all' else ', single pairs' if k=='pairs' else f', chain {self.big.index(k)+1}')
            try:
                if ext=='.csv':linkchart.table(r,path,obs,shared)
                elif v=='Diagonal':(linkchart.grid_svg if ext=='.svg' else linkchart.grid_png)(r,path,title,obs,shared)
                elif ext=='.svg':linkchart.svg(r,path,title,obs,shared)
                else:printrows.save(r,path,title,obs,shared)
            except OSError as e:return self.app.status.set(f'Could not save it: {e}')
            self.foot.set('Saved: '+Path(path).name);return self.app.status.set('Saved '+str(path))
        sc=dict(self.sc,pos=dict(self.sc['pos']));photos=self.look.get()=='Photos';have={v:f[1] for v,f in self.faces.items()};ex=self.ex
        def work():
            if photos:
                for v in sc['pos']:
                    for i in ([] if v in have else ex.get(v,[])[:4]):
                        try:have[v]=network.face(*study.crop(r,i,'obv' if v[0]=='o' else 'rev'));break
                        except Exception:pass
            (network.svg if str(path).lower().endswith('.svg') else network.png)(network.tight(sc),path,r['name'],have if photos else None);return path
        def done(out):
            if isinstance(out,Exception):self.app.status.set('Could not save the picture: '+str(out));return
            self.foot.set('Saved: '+Path(out).name);self.app.status.set('Saved '+str(out))
        self.foot.set('Saving…');self.app.busy('Saving the picture',work,done)

class Finder:
    """'Find a die': type a die number (43, Ob 43, r43) or a coin, choose from the list."""
    HINT='Find a die or coin'
    def __init__(self,view,parent):
        self.v=view;C=view.C;self.list=None;self.found=[]
        self.parent=parent;self.box=tk.Frame(parent,bg=C['BG'],highlightthickness=1,highlightbackground='#c9c9cf',highlightcolor=C['ACCENT'])
        self.text=tk.StringVar();e=self.entry=tk.Entry(self.box,textvariable=self.text,width=16,bd=0,highlightthickness=0,relief='flat',bg=C['BG'],fg=C['TEXT'],insertbackground=C['TEXT'],font=C['F_BODY']);e.pack(fill='x',padx=8,pady=6)
        self.ph=tk.Label(self.box,text=self.HINT,bg=C['BG'],fg='#8e8e93',font=C['F_BODY'],cursor='xterm');self.ph.place(x=8,rely=.5,anchor='w');self.ph.bind('<Button-1>',lambda x:e.focus_set())
        self.text.trace_add('write',lambda *a:self.fill())
        for k in ('<Return>','<KP_Enter>','<Tab>'):e.bind(k,lambda x:self.choose())
        e.bind('<Down>',lambda x:self.move(1));e.bind('<Up>',lambda x:self.move(-1));e.bind('<Escape>',lambda x:(self.text.set(''),self.close(),view.cv.focus_set()))
        e.bind('<FocusOut>',lambda x:view.win.after(180,self.lost));e.bind('<FocusIn>',lambda x:e.select_range(0,'end'))
    def matches(self,q):
        """[(text, die or pair)], the die with exactly this number first."""
        q=q.strip().lower();v=self.v;side=None;num=q
        for k,w in (('o',(naming.NAMES['obv'].strip().lower(),'obverse','obv','ob','o')),('r',(naming.NAMES['rev'].strip().lower(),'reverse','rev','re','r'))):
            for x in w:
                if side is None and q.startswith(x) and (q[len(x):].strip(' .')[:1].isdigit()):side=k;num=q[len(x):].strip(' .')
        out=[]
        if num and num[0].isdigit():
            for x,name in v.names.items():
                n=v.nums[x]
                if (side in (None,x[0])) and n.startswith(num):out.append(((n!=num,len(n),n,x[0]),f"{name}  ·  {v.count.get(x,0)} coin{'s' if v.count.get(x,0)!=1 else ''}",x))
        out=[(t,x) for _,t,x in sorted(out)][:30]
        if len(q)>1 and side is None:
            for i in v.app.coin_matches(q)[:30]:
                d=v.r['coins'][i].get('die',{});x=tuple(f'{k}{int(d[s])}' for k,s in (('o','obv'),('r','rev')) if s in d);x=tuple(y for y in x if y in v.names)
                if x:out.append((v.r['coins'][i]['id']+'  ·  '+' + '.join(v.names[y] for y in x),x if len(x)==2 and x[1] in v.partners.get(x[0],{}) else x[0]))
        return out
    def fill(self):
        q=self.text.get()
        if q:self.ph.place_forget()
        else:self.ph.place(x=8,rely=.5,anchor='w')
        if not q.strip() or getattr(self,'quiet',False):return self.close()
        self.found=self.matches(q);C=self.v.C
        if self.list is None:
            l=self.list=tk.Listbox(self.parent,font=C['F_BODY'],activestyle='none',selectbackground=C['ACCENT'],selectforeground='white',highlightthickness=1,highlightbackground='#c9c9cf',relief='flat',exportselection=False,takefocus=0)
            l.place(in_=self.box,relx=0,rely=1,relwidth=1,y=3);l.lift();l.bind('<ButtonRelease-1>',lambda e:self.choose())
        l=self.list;l.delete(0,'end')
        for t,_ in self.found:l.insert('end','  '+t)
        if self.found:l.selection_set(0)
        else:l.insert('end','  No die or coin with that number')
        l.configure(height=min(10,max(1,len(self.found))))
    def move(self,n):
        if self.list and self.found:k=min(len(self.found)-1,max(0,(self.list.curselection() or (0,))[0]+n));self.list.selection_clear(0,'end');self.list.selection_set(k);self.list.see(k)
        return 'break'
    def close(self):
        if self.list:self.list.destroy();self.list=None
    def lost(self):
        try:
            if self.list and self.v.app.root.focus_get() not in (self.entry,self.list):self.close()
        except (tk.TclError,KeyError):pass
    def choose(self):
        k=self.list.curselection() if self.list else ()
        if not (k and self.found):return 'break'
        x=self.found[k[0]][1];self.quiet=True;self.text.set(' + '.join(self.v.names[y] for y in x) if isinstance(x,tuple) else self.v.names[x]);self.quiet=False;self.close();self.v.cv.focus_set();self.v.go(x);return 'break'
