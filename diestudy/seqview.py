"""'Sequence' view: the obverse dies of one die-link chain as a column of photos in their most likely order, and beside them
the reverse dies they share, joined by lines."""
import tkinter as tk
from tkinter import ttk,font as tkfont
from collections import defaultdict
from . import sequence,review,direction,study,match,features,widgets,faces,linkchart,network,stages
from .bigview import wheel
from .widgets import BigButton,Link
import cv2
import numpy as np
from PIL import Image,ImageTk

OB,RV=92,68             # size of the photos
STEP,RSTEP=112,78       # from one photo to the next below it
TOP=12
OK_,BAD,SAME='#2e9e4f','#d9362b','#8e8e93'

class SequenceView:
    def __init__(self,app,parent,sidebar,C):
        self.app=app;self.C=C;self.chain=0;self.sel=None;self.drag=None;self.order=[];self.W=0;self.job=None;self.nodes={};self.chains=[]
        self.faces=faces.Faces(app,self.arrived,size=200)
        f=self.frame=ttk.Frame(parent,padding=(18,12,14,0))
        top=ttk.Frame(f);top.pack(fill='x')
        self.title=tk.StringVar();ttk.Label(top,textvariable=self.title,style='Die.TLabel').pack(side='left')
        Link(top,'How to read this',self.help,C['ACCENT'],C['F_SMALL'],C['BG']).pack(side='right')
        self.sub=tk.StringVar();ttk.Label(f,textvariable=self.sub,style='Muted.TLabel').pack(anchor='w',pady=(2,10))
        self.info=tk.StringVar();ttk.Label(f,textvariable=self.info,style='Muted.TLabel',wraplength=900,justify='left').pack(side='bottom',anchor='w',pady=(2,8))
        self.key=tk.Canvas(f,height=22,bg=C['BG'],highlightthickness=0);self.key.pack(side='bottom',fill='x',pady=(6,0))
        self.head=tk.Canvas(f,height=22,bg=C['BG'],highlightthickness=0);self.head.pack(fill='x')          # the names of the two columns stay in view
        cf=ttk.Frame(f);cf.pack(fill='both',expand=True)
        cv=self.cv=tk.Canvas(cf,bg=C['BG'],highlightthickness=0,yscrollincrement=1);vs=ttk.Scrollbar(cf,command=cv.yview)
        cv.configure(yscrollcommand=lambda *x:(vs.set(*x),self.later()));vs.pack(side='right',fill='y');cv.pack(side='left',fill='both',expand=True)
        wheel(cv,lambda px:cv.yview_scroll(int(round(px)),'units'))
        cv.bind('<ButtonPress-1>',self.pressed);cv.bind('<B1-Motion>',self.dragging);cv.bind('<ButtonRelease-1>',self.drop);cv.bind('<Double-Button-1>',self.double);cv.bind('<Configure>',self.resized)
        cv.bind('<Motion>',lambda e:cv.configure(cursor=widgets.HAND if self.at(e) else ''))
        # sidebar part
        sp=self.side=tk.Frame(sidebar,bg=C['SIDE'])
        tk.Label(sp,text='CHAINS',bg=C['SIDE'],fg=C['MUTED'],font=C['F_HEAD']).pack(anchor='w',pady=(0,4))
        self.list=ttk.Treeview(sp,show='tree',height=10,selectmode='browse',style='Side.Treeview');self.list.pack(fill='x')
        self.list.bind('<<TreeviewSelect>>',self.pick_chain)
        self.facts=tk.Frame(sp,bg=C['SIDE']);self.facts.pack(fill='x',pady=(16,0))
        self.acts=tk.Frame(sp,bg=C['SIDE']);self.acts.pack(fill='x',pady=(14,0))

    def fact(self,head,text,warn=False):
        C=self.C;tk.Label(self.facts,text=head,bg=C['SIDE'],fg=C['MUTED'],font=C['F_SECTION']).pack(anchor='w',pady=(0,1))
        tk.Label(self.facts,text=text,bg=C['SIDE'],fg='#b25e00' if warn else C['TEXT'],font=C['F_SMALL'],justify='left',anchor='w',wraplength=250).pack(anchor='w',pady=(0,10))
    def act(self,text,fn):
        C=self.C;Link(self.acts,text,fn,C['ACCENT'],C['F_SMALL'],C['SIDE']).pack(anchor='w',pady=(0,6))
    def help(self):
        """What the picture means, for someone who opens it for the first time."""
        C=self.C;w=tk.Toplevel(self.app.root);w.title('How to read the sequence');w.configure(bg=C['BG']);w.transient(self.app.root);f=ttk.Frame(w,padding=22);f.pack()
        def P(h,t):ttk.Label(f,text=h,font=(C['F_BODY'][0],C['F_BODY'][1],'bold')).pack(anchor='w',pady=(0,1));ttk.Label(f,text=t,font=C['F_BODY'],wraplength=520,justify='left').pack(anchor='w',pady=(0,11))
        P('What it shows','Left: the obverse dies of one chain, from top to bottom in the order they were probably used. Right: the reverse dies that two or more of them share. A line means that the two dies were found together on a coin; a thicker line means more coins.')
        P('Why this order','Two obverse dies that share a reverse die were in use at about the same time, so they belong near each other.')
        P('Click a die','Its lines turn green, with the number of coins on each. A double-click opens the die on the Dies page.')
        P('Between the obverse dies','A solid mark: the shared reverses fix that these two are neighbours. A dotted one: another order would fit just as well.')
        P('Which end is earlier?','The links cannot tell. Click “Which end is earlier?” and compare a shared reverse die on both sides: it looks fresher on the coins struck first. Green arrows on the left are answers that agree with the order shown, red ones disagree, grey ones mean the same wear.')
        P('Your own order','Drag an obverse die up or down. It gets a ✓ and stays where you put it.')
        ttk.Button(f,text='Close',command=w.destroy).pack(anchor='e');w.bind('<Escape>',lambda e:w.destroy())

    @property
    def r(self):return self.app.result
    def name(self,side,l):return review.die_name(self.r,side,l)
    def full(self,l):
        f=sequence.folder_name(self.r,'obv',l);return f or self.name('obv',l)
    def show(self):
        self.p=sequence.links(self.r);self.chains=sequence.chains(self.p);self.ex=network.examples(self.r)
        self.list.delete(*self.list.get_children())
        multi=[c for c in self.chains if len(c[0])>1]
        for k,(o,rv) in enumerate(self.chains):
            if len(o)<2:continue
            ts=sorted({(sequence.folder_name(self.r,'obv',x) or '').split('-Ob')[0] for x in o}-{''})
            self.list.insert('','end',iid=str(k),text=f"{' / '.join(ts) or f'Chain {k+1}'}  ·  {len(o)} obv, {len(rv)} rev")
        single=len(self.chains)-len(multi)
        if single:self.list.insert('','end',iid='single',text=f'{single} not linked')
        self.list.configure(height=min(10,max(1,len(self.list.get_children()))))
        if not multi:
            self.title.set('Sequence');self.sub.set('No two obverse dies share a reverse die yet, so there is no order to show.');self.info.set('');self.order=[];self.nodes={}
            for c in (self.cv,self.key,self.head):c.delete('all')
            for x in (*self.facts.winfo_children(),*self.acts.winfo_children()):x.destroy()
            return
        if str(self.chain) not in self.list.get_children():self.chain=int(self.list.get_children()[0]);self.sel=None
        self.list.selection_set(str(self.chain));self.draw()
    def show_types(self):self.side_panel()
    def pick_chain(self,e=None):
        s=self.list.selection()
        if s and s[0]=='single':
            one=[c[0][0] for c in self.chains if len(c[0])==1]
            self.info.set('These share no reverse die with another obverse die, so the links say nothing about their order: '+', '.join(self.full(x) for x in one)+'.');return
        if s and int(s[0])!=self.chain:self.chain=int(s[0]);self.sel=None;self.draw();self.cv.yview_moveto(0)
    # ---------------------------------------------------------- the picture
    def plan(self):
        """Everything about this chain that does not change with the window or with a click."""
        obs,revs=self.chains[self.chain];self.links={k:v for k,v in self.p.items() if k[0] in set(obs)}
        self.order=sequence.ordered_chain(self.r,obs,self.links);self.pos={o:i for i,o in enumerate(self.order)};self.by_r=defaultdict(list)
        for (o,rv) in self.links:self.by_r[rv].append(o)
        self.shared=[rv for rv,x in self.by_r.items() if len(x)>1];n=len(self.order)
        self.step=max(STEP,RSTEP*len(self.shared)/n)          # so that the two columns are about equally long
        ex=sequence.exact_orders(obs,self.p);self.fixed=sequence.certainty(ex[0]) if ex else set();self.fit=(len(ex[0]),ex[1]) if ex else None
        self.placed=sequence.placed(self.r);self.nb=sequence.breaks(self.order,self.links);self.mine=any(o in self.placed for o in self.order)
        self.yo={o:TOP+OB/2+6+i*self.step for i,o in enumerate(self.order)}
        want=sorted((sum(self.yo[o]*self.links[o,rv] for o in self.by_r[rv])/sum(self.links[o,rv] for o in self.by_r[rv]),rv) for rv in self.shared)
        ys=linkchart.settle([w for w,_ in want],RSTEP);up=max(0,TOP+RV/2+6-min(ys,default=1e9));self.yr={rv:y+up for (_,rv),y in zip(want,ys)}
        self.coins={**{('o',o):sum(v for (x,_),v in self.links.items() if x==o) for o in self.order},**{('r',rv):sum(v for (_,x),v in self.links.items() if x==rv) for rv in self.shared}}
        self.answers=[];lanes=[]
        for x in sorted((x for x in direction.answers(self.r) if x['rev'] in self.yr and x['a'] in self.pos and x['b'] in self.pos and (x.get('same') or x['first'] is not None)),key=lambda x:min(self.pos[x['a']],self.pos[x['b']])):
            a=x['a'] if x.get('same') else x['first'];b=x['b'] if a==x['a'] else x['a'];lo,hi=sorted((self.pos[a],self.pos[b]))
            k=next((k for k,e in enumerate(lanes) if e<=lo),None)
            if k is None:k=len(lanes);lanes.append(0)
            lanes[k]=hi;self.answers.append((a,b,k%6,SAME if x.get('same') else OK_ if self.pos[a]<self.pos[b] else BAD,bool(x.get('same'))))
        self.lanes=min(6,len(lanes))
    def draw(self):
        if not self.chains:return
        self.plan();self.title.set(f'Sequence of chain {self.chain+1}');self.paint();self.draw_key();self.side_panel();self.describe()
    def paint(self):
        """Draw the chain as wide as the window. A click only repaints, nothing is worked out again."""
        C=self.C;cv=self.cv;cv.delete('all');self.W=W=cv.winfo_width()
        if W<100 or not self.order:return
        m=tkfont.Font(font=C['F_HEAD']).measure;small=tkfont.Font(font=C['F_SMALL']).measure
        lw=min(230,max([m(self.full(o)) for o in self.order]+[small('+ 99 own reverses')])+14);rn={rv:sequence.folder_name(self.r,'rev',rv) or self.name('rev',rv) for rv in self.shared}
        rw=min(200,max([m(t) for t in rn.values()]+[small('99 coins')])+18);x0=16+self.lanes*11+(8 if self.lanes else 0)
        xo=x0+lw+OB/2;xr=max(xo+OB/2+RV/2+120,min(W-10-rw-RV/2,xo+900));self.xo,self.xr=xo,xr;self.nodes={};s=self.sel
        hot=lambda o,rv:s==('o',o) or s==('r',rv);near={rv for o,rv in self.links if s==('o',o)}|{o for o,rv in self.links if s==('r',rv)} if s else set()
        for (o,rv),v in sorted(self.links.items(),key=lambda x:hot(*x[0])):
            if rv not in self.yr:continue
            a,b=self.yo[o],self.yr[rv];p,q=xo+OB/2+4,xr-RV/2-4;c=(p+q)/2;h=hot(o,rv)
            cv.create_line(p,a,c,a,c,b,q,b,smooth='raw',splinesteps=24,fill='#1d6f52' if h else '#c3cbc7',width=min(6,(1.2 if h else .7)+v*.6))
        for (o,rv),v in self.links.items():
            if rv in self.yr and hot(o,rv):x,y=(xo+xr)/2+6,(self.yo[o]+self.yr[rv])/2;z=10 if v<10 else 13;cv.create_oval(x-z,y-10,x+z,y+10,fill='white',outline='#1d6f52',width=1.5);cv.create_text(x,y,text=str(v),font=C['F_TILE'],fill=C['TEXT'])
        for a,b in zip(self.order,self.order[1:]):           # neighbours: solid = fixed by the links, dotted = could change
            sure=frozenset((a,b)) in self.fixed;cv.create_line(xo,self.yo[a]+OB/2+3,xo,self.yo[b]-OB/2-3,fill='#8e8e93' if sure else '#b4b4ba',width=2,dash=() if sure else (2,3))
        for a,b,k,col,same in self.answers:
            x=16+k*11;cv.create_line(x,self.yo[a],x,self.yo[b],arrow='both' if same else 'last',fill=col,width=2)
        plural=lambda n,t:f'{n} {t}{"s" if n!=1 else ""}'
        def node(v,x,y,d,name,lines,anchor):
            self.nodes[v]=(x,y,d);cv.create_oval(x-d/2+3,y-d/2+3,x+d/2-3,y+d/2-3,fill='#f0f0f3',outline='',tags=(f'blank{v[0]}{v[1]}',));cv.create_image(x,y,tags=(f'im{v[0]}{v[1]}',))
            if s==v:cv.create_oval(x-d/2-4,y-d/2-4,x+d/2+4,y+d/2+4,outline='#1d6f52',width=3)
            tx=x-d/2-14 if anchor=='e' else x+d/2+14;ty=y-8*len(lines);cv.create_text(tx,ty,text=name,anchor=anchor,font=C['F_HEAD'],fill=C['TEXT'])
            for t in lines:ty+=16;cv.create_text(tx,ty,text=t,anchor=anchor,font=C['F_SMALL'],fill=C['MUTED'])
        for o in self.order:
            own=sum(1 for rv,x in self.by_r.items() if o in x and rv not in self.yr);full=self.full(o);n=stages.stage_of(self.r,o);k=len(set(n.values()))
            node(('o',o),xo,self.yo[o],OB,full,([self.name('obv',o)] if full!=self.name('obv',o) else [])+[plural(self.coins['o',o],'coin')+(f'  ·  {k} stages' if k>1 else '')]+([f'+ {plural(own,"own reverse")}'] if own else []),'e')
            if o in self.placed:x,y=xo+OB/2-8,self.yo[o]-OB/2+8;cv.create_oval(x-9,y-9,x+9,y+9,fill=C['ACCENT'],outline='white');cv.create_text(x,y,text='✓',fill='white',font=C['F_TILE2'])
        for rv in self.shared:node(('r',rv),xr,self.yr[rv],RV,rn[rv],[plural(self.coins['r',rv],'coin')],'w')
        H=max([self.yo[o]+OB/2 for o in self.order]+[y+RV/2 for y in self.yr.values()])+16;cv.configure(scrollregion=(0,0,W,max(H,cv.winfo_height())))
        self.head.delete('all');self.head.create_text(xo+OB/2,11,text='OBVERSE DIES'+(', EARLIEST FIRST' if len(set(self.votes(self.chains[self.chain][0])))>1 else ''),anchor='e',font=C['F_SECTION'],fill=C['MUTED']);self.head.create_text(xr-RV/2,11,text='REVERSE DIES THEY SHARE',anchor='w',font=C['F_SECTION'],fill=C['MUTED'])
        self.pictures()
    def coin(self,v):return self.faces.key(self.r,'obv' if v[0]=='o' else 'rev',self.ex[f'{v[0]}{v[1]}'][0])
    def pictures(self):
        """Put in the photos that are in view (and a little beyond); those not read yet are asked for."""
        if not self.nodes or not self.cv.winfo_ismapped():return
        a=self.cv.canvasy(0);h=self.cv.winfo_height();need=[]
        for v,(x,y,d) in self.nodes.items():
            if not a-h*.5<y<a+h*1.5:continue
            im=self.faces.get(self.coin(v),d,self.C['BG'])
            if im:self.cv.itemconfigure(f'im{v[0]}{v[1]}',image=im);self.cv.itemconfigure(f'blank{v[0]}{v[1]}',state='hidden')
            elif self.coin(v) not in self.faces.have:need.append((abs(y-a-h/2),self.coin(v)))
        self.faces.want(self.r,[k for _,k in sorted(need,key=lambda x:x[0])])
    def arrived(self,keys):self.later()
    def later(self):
        if self.job is None:self.job=self.cv.after(30,self.now)
    def now(self):
        self.job=None
        if self.r is not None and self.nodes:self.pictures()
    def resized(self,e):
        if self.order and e.width!=self.W and self.r is not None and all(o in self.r['sides']['obv']['labels'] for o in self.order):self.paint()
        else:self.later()
    def draw_key(self):
        """One line of small samples instead of a paragraph."""
        C=self.C;c=self.key;c.delete('all');x=2;font=C['F_SMALL'];m=tkfont.Font(font=font).measure
        def item(draw,w,t):
            nonlocal x
            draw(x);c.create_text(x+w+6,11,text=t,anchor='w',font=font,fill=C['MUTED']);x+=w+6+m(t)+22
        item(lambda x:c.create_line(x+4,2,x+4,20,fill='#8e8e93',width=2),8,'neighbours for certain')
        item(lambda x:c.create_line(x+4,2,x+4,20,fill='#a8a8ad',width=2,dash=(2,3)),8,'could be another order')
        if self.mine:item(lambda x:(c.create_oval(x,3,x+16,19,fill=C['ACCENT'],outline=''),c.create_text(x+8,11,text='✓',fill='white',font=C['F_TILE2'])),16,'placed by you')
        fw,bw=self.votes(self.chains[self.chain][0])
        if fw:item(lambda x:c.create_line(x+4,2,x+4,20,fill=OK_,width=2,arrow='last'),8,'your answer agrees')
        if bw:item(lambda x:c.create_line(x+4,2,x+4,20,fill=BAD,width=2,arrow='last'),8,'disagrees')
    def side_panel(self):
        """The facts about this chain in three short answers, then only the actions that can do something now."""
        for x in (*self.facts.winfo_children(),*self.acts.winfo_children()):x.destroy()
        if not self.order:return
        obs,revs=self.chains[self.chain];fw,bw=self.votes(obs);n=len(self.order);k=len(self.shared)
        self.sub.set(f'{n} obverse and {len(revs)} reverse dies. {k} reverse die{"s are" if k!=1 else " is"} shared, which gives the order.')
        if self.fit is None:t='Too many dies to try every order. This is the best one found.'
        elif self.fit[0]==1:t='Fixed by the links.' if self.nb<=self.fit[1] else 'The links favour one order; yours is different.'
        else:t=f'{self.fit[0]} orders fit equally well.'+(' Yours fits a little less well.' if self.nb>self.fit[1] else '')
        self.fact('IS THE ORDER CERTAIN?',t)
        if fw+bw==0:self.fact('WHICH END IS EARLIER?','Not known yet.')
        elif fw==bw:self.fact('WHICH END IS EARLIER?',f'Your answers are split, {fw} against {bw}.',True)
        else:self.fact('WHICH END IS EARLIER?',f'The top{"" if fw>bw else ", but most answers disagree"}. {max(fw,bw)} of your {fw+bw} answers agree.',bw>fw)
        L=direction.type_summary(self.r)
        if L:self.fact('TYPES','\n'.join(x[:1].upper()+x[1:] for x in L))
        self.act('Which end is earlier?…',lambda:DirectionWindow(self))
        if bw:self.act(f'Look again at the {bw} red answer{"s" if bw!=1 else ""}…',lambda:DirectionWindow(self,only_red=True))
        if direction.type_items(self.r):self.act('Which type came first?…',lambda:TypeWindow(self))
        self.act('Turn the chain around',self.flip)
        if self.mine:self.act('Clear my placements',self.clear)
    def votes(self,obs):
        pos={o:i for i,o in enumerate(self.order)};fw=bw=0
        for x in direction.answers(self.r):
            if x['first'] is None or x['a'] not in pos or x['b'] not in pos:continue
            other=x['b'] if x['first']==x['a'] else x['a'];fw+=pos[x['first']]<pos[other];bw+=pos[x['first']]>pos[other]
        return fw,bw
    def describe(self):
        if self.sel is None:self.info.set('Click a die to see its links. Drag an obverse die up or down to move it.');return
        k,l=self.sel
        if k=='r':
            x=sorted(self.by_r[l],key=self.pos.get);self.info.set(f"{self.name('rev',l)}: used with {', '.join(self.name('obv',o) for o in x)}. Double-click to open it on the Dies page.");return
        rs=[rv for (o,rv) in self.links if o==l];others=sorted({o for rv in rs for o in self.by_r[rv]}-{l},key=self.pos.get);i=self.pos[l];nb=[self.order[j] for j in (i-1,i+1) if 0<=j<len(self.order)]
        self.info.set(f"{self.name('obv',l)}: used with {len(rs)} reverse die{'s' if len(rs)!=1 else ''}"+
                      (f", shared with {', '.join(self.name('obv',x) for x in others[:6])}"+(f' and {len(others)-6} more' if len(others)>6 else '') if others else ', none shared')+
                      f".  Now {'between' if len(nb)>1 else 'next to'} {' and '.join(self.name('obv',x) for x in nb)}.")
    # ---------------------------------------------------------- mouse
    def at(self,e):
        x,y=self.cv.canvasx(e.x),self.cv.canvasy(e.y);return next((v for v,(a,b,d) in self.nodes.items() if (x-a)**2+(y-b)**2<=(d/2+3)**2),None)
    def pressed(self,e):
        v=self.at(e);self.drag=(v,self.cv.canvasy(e.y),False) if v and v[0]=='o' else None
        if v!=self.sel:self.sel=v;self.paint();self.describe()
    def double(self,e):
        v=self.at(e);self.drag=None
        if v:self.app.open_die('obv' if v[0]=='o' else 'rev',v[1])
    def dragging(self,e):
        if not self.drag:return
        v,y0,on=self.drag;h=self.cv.winfo_height()
        if e.y<24 or e.y>h-24:self.cv.yview_scroll(-14 if e.y<24 else 14,'units')          # go on beyond what is in view
        y=self.cv.canvasy(e.y)
        if on or abs(y-y0)>8:
            self.drag=(v,y0,True);cv=self.cv;cv.delete('ghost');z=OB/2;im=self.faces.get(self.coin(v),OB,self.C['BG'])
            t=TOP+6+(self.slot(y)[1])*self.step-(self.step-OB)/2;cv.create_line(self.xo-z-60,t,self.xo+z+30,t,fill=self.C['ACCENT'],width=3,tags=('ghost',))          # where it would go
            if im:cv.create_image(self.xo+34,y,image=im,tags=('ghost',))
            cv.create_oval(self.xo+34-z,y-z,self.xo+34+z,y+z,outline=self.C['ACCENT'],width=2,tags=('ghost',))
    def slot(self,y):
        """(place among the other dies, line it is dropped on) for a die let go at height y."""
        i=self.pos[self.drag[0][1]];line=max(0,min(len(self.order),int(round((y-TOP-6)/self.step))));return line-(line>i),line
    def drop(self,e):
        d=self.drag
        if not d or not d[2]:self.drag=None;self.cv.delete('ghost');return
        o=d[0][1];j=self.slot(self.cv.canvasy(e.y))[0];self.drag=None;self.cv.delete('ghost');rest=[v for v in self.order if v!=o]
        if j==self.pos[o]:return
        after=rest[j-1] if j>0 else None;before=rest[j] if j<len(rest) else None
        sequence.place(self.r,o,before=before,after=after);self.app.save();self.draw()
        self.app.status.set(f"Saved. {self.name('obv',o)} placed"+(f" after {self.name('obv',after)}" if after is not None else '')+(' and' if after is not None and before is not None else '')+(f" before {self.name('obv',before)}" if before is not None else '')+'.')
    def flip(self):
        obs=self.chains[self.chain][0];sequence.flip(self.r,obs);self.app.save();self.draw()
    def clear(self):
        sequence.clear(self.r,self.chains[self.chain][0]);self.app.save();self.draw()


def _tk(img,box):
    h,w=img.shape[:2];k=min(box/w,box/h)
    im=cv2.resize(img,(max(1,int(w*k)),max(1,int(h*k))),interpolation=cv2.INTER_AREA)
    return ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(im,cv2.COLOR_BGR2RGB)))

class DirectionWindow:
    """One shared reverse die at a time, shown on the coins of each of its two obverse dies:
    the reviewer says on which side it looks fresher (struck first)."""
    TH=70
    def __init__(self,view,only_red=False):
        self.v=view;self.r=view.r;self.C=C=view.C;self.items=direction.items(self.r)
        if only_red:self.items=[x for x in self.items if self.against(x)]
        if not self.items:view.app.status.set('No answers go against the order.' if only_red else 'No reverse die is shared between obverse dies.');return
        todo=[k for k,x in enumerate(self.items) if not direction.given(self.r,x['rev'],x['a'],x['b'])]
        self.k=todo[0] if todo else 0
        self.build('One reverse die, used with two obverse dies. On which side does the reverse look fresher (sharper, fewer cracks)? Those coins were struck first.')
    def build(self,text):
        C=self.C;view=self.v
        w=self.w=tk.Toplevel(view.app.root);w.title('Which came first?');w.configure(bg=C['BG']);H=min(880,w.winfo_screenheight()-120);self.BIG=int(max(240,min(450,H-350)));w.geometry(f'960x{H}');w.transient(view.app.root)
        f=ttk.Frame(w,padding=(24,18,24,18));f.pack(fill='both',expand=True)
        self.title=tk.StringVar();ttk.Label(f,textvariable=self.title,style='Die.TLabel').pack(anchor='w')
        ttk.Label(f,text=text,style='Muted.TLabel',wraplength=900,justify='left').pack(anchor='w',pady=(4,10))
        row=ttk.Frame(f);row.pack(fill='x')
        self.side=[]
        for n in range(2):
            col=ttk.Frame(row);col.pack(side='left',expand=True,fill='both',padx=6)
            cap=tk.StringVar();ttk.Label(col,textvariable=cap,style='Section.TLabel').pack(anchor='w')
            big=tk.Label(col,bg=C['BG']);big.pack(pady=(4,6))
            strip=tk.Frame(col,bg=C['BG']);strip.pack()
            self.side.append(dict(cap=cap,big=big,strip=strip,imgs=[],pick=0))
        nav=ttk.Frame(f);nav.pack(side='bottom',fill='x',pady=(10,0))
        ttk.Button(nav,text='‹ Previous',command=lambda:self.go(-1)).pack(side='left');ttk.Button(nav,text='Next ›',command=lambda:self.go(1)).pack(side='right')
        self.note=tk.StringVar();ttk.Label(nav,textvariable=self.note,style='Muted.TLabel').pack()
        ln=ttk.Frame(f);ln.pack(side='bottom',pady=(8,0));self.same_=Link(ln,'Same wear, used at the same time',lambda:self.say('same'),C['ACCENT'],C['F_SMALL'],C['BG']);self.same_.pack(side='left',padx=(0,28));self.cant=Link(ln,'Can’t tell',lambda:self.say(None),C['ACCENT'],C['F_SMALL'],C['BG']);self.cant.pack(side='left')
        bb=ttk.Frame(f);bb.pack(side='bottom',fill='x',pady=(10,0));bb.grid_columnconfigure((0,1),weight=1,uniform='b')
        self.answers_=[BigButton(bb,t_,lambda k=k:self.say(k),C['ACCENT'],C['F_HEAD'],C['BG'],width=300) for k,t_ in enumerate(('← This side is fresher, so earlier','This side is fresher, so earlier →'))]
        for k,b_ in enumerate(self.answers_):b_.grid(row=0,column=k)
        w.bind('<Left>',lambda e:self.say(0));w.bind('<Right>',lambda e:self.say(1));w.bind('<Down>',lambda e:self.say(None));w.bind('<Up>',lambda e:self.say('same'))
        self.show()
    def show(self):
        x=self.items[self.k];r=self.r;v=self.v;done=sum(1 for y in self.items if direction.given(r,y['rev'],y['a'],y['b']))
        rn=sequence.folder_name(r,'rev',x['rev']) or v.name('rev',x['rev'])
        self.title.set(f"{rn}   ·   {self.k+1} of {len(self.items)}   ({done} answered)")
        g=direction.given(r,x['rev'],x['a'],x['b'])
        self.mark(g,None if not g or g['first'] is None else (x['a'],x['b']).index(g['first']))
        self.coins=[direction.coins_with(r,x['a'],x['rev']),direction.coins_with(r,x['b'],x['rev'])]
        for n,(o,cs) in enumerate(zip((x['a'],x['b']),self.coins)):
            sd=self.side[n];sd['pick']=0;sd['cap'].set(f"WITH {v.full(o).upper()}   ·   {len(cs)} coin{'s' if len(cs)!=1 else ''}")
            for wdg in sd['strip'].winfo_children():wdg.destroy()
            sd['imgs']=[]
            for j,i in enumerate(cs[:6]):
                try:im=_tk(study.crop(r,i,'rev')[0],self.TH)
                except Exception:continue
                sd['imgs'].append(im);lb=tk.Label(sd['strip'],image=im,bg=self.C['BG'],cursor=widgets.HAND);lb.grid(row=j//6,column=j%6,padx=2,pady=2)
                lb.bind('<Button-1>',lambda e,n=n,j=j:self.pick(n,j))
        self.draw_big()
    def mark(self,g,side):
        """The answer given before is marked on its button."""
        for k,b in enumerate(self.answers_):b.configure(default='active' if side==k else 'normal')
        self.same_.configure(default='active' if g and g.get('same') else 'normal');self.cant.configure(default='active' if g and side is None and not g.get('same') else 'normal')
        self.note.set('Keys: ← → , ↑ same wear, ↓ can’t tell. Click a small photo to see it large.')
    def against(self,x):
        g=direction.given(self.r,x['rev'],x['a'],x['b'])
        if not g or g['first'] is None:return False
        p=sequence.links(self.r)
        for obs,revs in sequence.chains(p):
            if x['a'] in obs:
                sub={k:v for k,v in p.items() if k[0] in set(obs)};o=sequence.ordered_chain(self.r,obs,sub)
                other=x['b'] if g['first']==x['a'] else x['a'];return o.index(g['first'])>o.index(other)
        return False
    def pick(self,n,j):self.side[n]['pick']=j;self.draw_big()
    def draw_big(self):
        r=self.r;ia=self.coins[0][self.side[0]['pick']];ib=self.coins[1][self.side[1]['pick']]
        A=study.crop(r,ia,'rev')[0];B=study.crop(r,ib,'rev')[0]
        # turn the right coin to match the left one (rotation only, never cropped); skipped while a job holds the GPU
        if features.GPU.acquire(blocking=False):
            try:
                M,n=match.alignment(study.feats(r,ia,'rev'),study.feats(r,ib,'rev'))
                if M is not None:
                    ang=np.degrees(np.arctan2(M[1,0],M[0,0]));h,w=B.shape[:2]
                    R=cv2.getRotationMatrix2D((w/2,h/2),-ang,1.0);B=cv2.warpAffine(B,R,(w,h),flags=cv2.INTER_CUBIC,borderValue=(255,255,255))
            except Exception:pass
            finally:features.GPU.release()
        for n,(img,i) in enumerate(((A,ia),(B,ib))):
            sd=self.side[n];sd['bigimg']=_tk(img,self.BIG);sd['big'].configure(image=sd['bigimg'],text=self.r['coins'][i]['id'],compound='top',fg=self.C['MUTED'])
    def say(self,side):
        x=self.items[self.k];first=None if side in (None,'same') else (x['a'],x['b'])[side]
        direction.answer(self.r,x['rev'],x['a'],x['b'],first,same=side=='same');self.v.app.save()
        if self.v.order:self.v.draw()
        self.go(1)
    def go(self,step):
        k=self.k+step
        if 0<=k<len(self.items):self.k=k;self.show()
        else:self.note.set('That was the last one. The chains in the Sequence view are turned to match your answers.')


class TypeWindow(DirectionWindow):
    """An obverse die struck for two types: the die looks fresher on the coins of the type struck first."""
    SIDE='obv'
    def __init__(self,view):
        self.v=view;self.r=view.r;self.C=view.C;self.items=direction.type_items(self.r)
        if not self.items:view.app.status.set('No obverse die was used for more than one type.');return
        todo=[k for k,x in enumerate(self.items) if not direction.type_given(self.r,x['obv'],x['a'],x['b'])]
        self.k=todo[0] if todo else 0
        self.build('One obverse die, used for two types. On which side does the obverse look fresher (sharper, fewer cracks)? That type was struck first.')
    def show(self):
        x=self.items[self.k];r=self.r;done=sum(1 for y in self.items if direction.type_given(r,y['obv'],y['a'],y['b']))
        self.title.set(f"{self.v.full(x['obv'])}   ·   type {x['a']} or {x['b']}?   ·   {self.k+1} of {len(self.items)}   ({done} answered)")
        g=direction.type_given(r,x['obv'],x['a'],x['b'])
        self.mark(g,None if not g or not g['first'] else (x['a'],x['b']).index(g['first']))
        self.coins=[direction.clearest(r,'obv',x['coins_a']),direction.clearest(r,'obv',x['coins_b'])]
        for n,(t,cs) in enumerate(zip((x['a'],x['b']),self.coins)):
            sd=self.side[n];sd['pick']=0;sd['cap'].set(f"TYPE {t}   ·   {len(cs)} coin{'s' if len(cs)!=1 else ''}"+('   ·   the 6 clearest shown' if len(cs)>6 else ''))
            for wdg in sd['strip'].winfo_children():wdg.destroy()
            sd['imgs']=[]
            for j,i in enumerate(cs[:6]):
                try:im=_tk(study.crop(r,i,'obv')[0],self.TH)
                except Exception:continue
                sd['imgs'].append(im);lb=tk.Label(sd['strip'],image=im,bg=self.C['BG'],cursor=widgets.HAND);lb.grid(row=j//6,column=j%6,padx=2,pady=2)
                lb.bind('<Button-1>',lambda e,n=n,j=j:self.pick(n,j))
        self.draw_big()
    def draw_big(self):
        r=self.r;ia=self.coins[0][self.side[0]['pick']];ib=self.coins[1][self.side[1]['pick']]
        for n,i in enumerate((ia,ib)):
            sd=self.side[n];sd['bigimg']=_tk(study.crop(r,i,'obv')[0],self.BIG);sd['big'].configure(image=sd['bigimg'],text=r['coins'][i]['id'],compound='top',fg=self.C['MUTED'])
    def say(self,side):
        x=self.items[self.k];first=None if side in (None,'same') else (x['a'],x['b'])[side]
        direction.type_answer(self.r,x['obv'],x['a'],x['b'],first,same=side=='same');self.v.app.save()
        self.v.show_types();self.go(1)
    def go(self,step):
        k=self.k+step
        if 0<=k<len(self.items):self.k=k;self.show()
        else:self.note.set('That was the last one. The Sequence sidebar lists what your answers say about the order of the types.')
