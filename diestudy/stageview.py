"""'Stages' view: did an obverse die change while it was in use? Look (flip through its coins, click the place that changes),
Sort (each coin next to an example of group A and of group B), Check (each stage blended into one clean picture).
The user decides everything; the app lines the coins up and does the counting."""
import copy,threading,traceback
import tkinter as tk
from tkinter import ttk,font as tkfont
import numpy as np,cv2
from PIL import Image,ImageTk,ImageDraw
from . import stages,states,review,features,study
from .bigview import wheel
from .widgets import BigButton,Link,GREEN,ORANGE,GREY

COL={'A':GREEN,'B':ORANGE,'?':'#a5a5ab'};STAGE=[GREEN,ORANGE,'#0a5bd3','#8944ab','#8a6d00','#00757d','#6e6e73']
TH=48         # small pictures in the strip

def short(t,measure,room):
    """A long name with its middle left out, so that the number at the end stays readable."""
    if measure(t)<=room:return t
    n=len(t)
    while n>8 and measure(t[:n*3//5]+'…'+t[-(n-n*3//5):])>room:n-=1
    return t[:n*3//5].rstrip()+'…'+t[-(n-n*3//5):].lstrip()

class StageView:
    def __init__(self,app,parent,C,Segmented):
        self.app=app;self.C=C;self.label=None;self.fr=None;self.step=tk.StringVar(value='Look');self.cur=0;self.place=None;self.whole=False;self.adding=False
        self.cache={};self.ph={};self.keep=[];self.undos=[];self.job=0;self.zoom=1.;self.mid=[.5,.5];self.press_=None;self.shown=False
        BG,LINE=C['BG'],C['LINE'];f=self.frame=ttk.Frame(parent)
        head=ttk.Frame(f,padding=(20,12,20,4));head.pack(fill='x')
        for c in (0,2):head.grid_columnconfigure(c,weight=1,uniform='h')
        t=ttk.Frame(head);t.grid(row=0,column=0,sticky='w');self.title=tk.StringVar();self.sub=tk.StringVar()
        ttk.Label(t,textvariable=self.title,style='Die.TLabel').pack(anchor='w');ttk.Label(t,textvariable=self.sub,style='Muted.TLabel').pack(anchor='w')
        self.seg=Segmented(head,[('1  Look','Look'),('2  Sort','Sort'),('3  Check','Check')],self.step,self.stepped,bg=BG);self.seg.configure(width=330);self.seg.grid(row=0,column=1)
        r=ttk.Frame(head);r.grid(row=0,column=2,sticky='e')
        self.none=Link(r,'No change on this die',self.no_change,C['ACCENT'],C['F_BODY'],BG);self.none.pack(anchor='e')
        self.older=Link(r,'',self.show_older,C['ACCENT'],C['F_SMALL'],BG)
        self.chips=ttk.Frame(f,padding=(20,2,20,0));self.chips.pack(fill='x')
        self.strip=tk.Canvas(f,height=TH+22,bg=BG,highlightthickness=0,xscrollincrement=1);self.strip.pack(side='bottom',fill='x',padx=16)
        self.line=tk.Frame(f,height=1,bg=LINE);self.line.pack(side='bottom',fill='x')
        self.side=tk.Canvas(f,width=300,bg=BG,highlightthickness=0,yscrollincrement=1);self.sideline=tk.Frame(f,width=1,bg=LINE)
        self.cv=tk.Canvas(f,bg=BG,highlightthickness=0,takefocus=1);self.cv.pack(side='left',fill='both',expand=True)
        cv=self.cv;cv.bind('<Configure>',lambda e:self.later());cv.bind('<ButtonPress-1>',self.pressed);cv.bind('<B1-Motion>',self.moved);cv.bind('<ButtonRelease-1>',self.released)
        for k in ('Left','Right','Down','space','Up'):
            for w in (cv,self.strip,self.side):w.bind(f'<{k}>',lambda e,k=k:self.key(k))
        wheel(cv,self.wheeled);wheel(self.strip,lambda px:self.strip.xview_scroll(int(round(px)),'units'));wheel(self.side,lambda px:self.side.yview_scroll(int(round(px)),'units'))
        self.strip.bind('<Shift-MouseWheel>',lambda e:self.strip.xview_scroll(-int(e.delta),'units'))

    # ------------------------------------------------------------ data
    @property
    def r(self):return self.app.result
    @property
    def e(self):return stages.entry(self.r,self.label)
    def P(self):return stages.places(self.e)
    def p(self):P=self.P();return P[self.place] if self.place is not None and self.place<len(P) else None
    def name(self,l=None):return review.die_name(self.r,'obv',self.label if l is None else l)
    def full(self,c):
        i=self.fr['coins'][self.fr['pos'][c]] if c in self.fr['pos'] else None
        return self.app.file_title(i,'obv') if i is not None else c
    def show(self,label):
        if self.fr is not None and self.fr['label']==label and self.label==label and self.current():self.ready(self.fr,same=True);return
        self.leave();self.label=label;self.fr=None;self.step.set('Look');self.cur=0;self.place=None;self.whole=False;self.adding=False;self.zoom=1.;self.mid=[.5,.5];self.ph={};self.keep=[]
        n=len(states.members(self.r,label));self.title.set(self.name());self.sub.set(f'{n} coin{"s" if n!=1 else ""}')
        if n<2:self.message('This die has one coin, so there is nothing to compare.');return
        old=self.cache.get(label)
        if old is not None and self.current(old):
            stages.find_places(self.r,label,old);return self.ready(old)
        self.message('Lining up the coins of this die…');self.job+=1;job=self.job;r=self.r;say=self.app.q.put
        def work():
            stop=lambda:job!=self.job
            try:
                with features.GPU:out=None if stop() else stages.load(r,label,progress=lambda w,i,n:None if stop() else say(('call',lambda:job==self.job and self.message(f'Lining up the coins of this die…  {i} of {n}'))),cancel=stop)
            except study.Cancelled:return
            except Exception as x:out=x;traceback.print_exc()
            if not stop():say(('call',lambda:job==self.job and self.loaded(out)))
        threading.Thread(target=work,daemon=True).start()
    def current(self,fr=None):
        fr=fr or self.fr;return fr is not None and fr.get('study') is self.r and fr['all']==sorted(stages.ids_of(self.r,fr['label']))
    def loaded(self,out):
        if out is None:return
        if isinstance(out,Exception):self.message('The coins of this die could not be lined up: '+str(out));return
        out['study']=self.r;self.cache.pop(self.label,None);self.cache[self.label]=out
        while sum(len(x['ids']) for x in self.cache.values())>220 and len(self.cache)>1:self.cache.pop(next(iter(self.cache)))
        self.ready(out)
    def ready(self,fr,same=False):
        """Go on where the user stopped: nothing yet -> Look; some coins left -> Sort; all sorted -> Check."""
        self.fr=fr
        if not same:
            P=self.P();self.place=0 if P else None
            if P:
                k=next((k for k,p in enumerate(P) if self.left(p)),None)
                if k is None and stages.sorted_places(self.e):self.step.set('Check')
                elif k is not None:self.place=k;self.step.set('Sort');self.cur=self.left(P[k])[0]
        self.seg.draw();self.draw();self.focus()
    def focus(self):
        if self.shown:self.app.root.after_idle(lambda:self.shown and self.cv.winfo_exists() and self.cv.focus_set())
    def left(self,p):return [k for k,c in enumerate(self.fr['ids']) if c not in p['put']]
    def enter(self):self.shown=True
    def leave(self):
        """Another die or another page: a place clicked by mistake (nothing sorted there) is dropped again."""
        self.job+=1
        if self.label is not None and self.r is not None and self.prune():self.app.save()
    def reset(self):self.leave();self.cache={};self.fr=None;self.label=None;self.undos=[];self.ph={};self.cv.delete('all')
    def prune(self):
        e=self.e;P=stages.places(e);keep=[p for p in P if len(p['put'])>1 or p.get('ex',{}).get('B')]
        if len(keep)==len(P):return False
        d=self.r['stages']
        if keep:e['places']=keep
        else:
            e.pop('places',None)
            if not e:d.pop(str(self.label),None)
        self.place=0 if keep else None;return True

    # ------------------------------------------------------------ changes and undo
    def change(self,what):
        if not self.app.idle():return None
        self.undos.append((self.r,self.label,copy.deepcopy(self.r.get('stages',{}).get(str(self.label))),what,self.step.get(),self.cur,self.place));del self.undos[:-300]
        return stages.entry(self.r,self.label,make=True)
    def saved(self):
        self.app.save();self.app.stage_text(self.label);self.app.undo_label()
    def undo(self):
        if not self.app.idle():return
        if not self.undos:self.app.status.set('Nothing to undo in Stages.');return
        r,l,old,what,step,cur,place=self.undos.pop()
        if r is not self.r:self.undos=[];return
        d=r.setdefault('stages',{});d.pop(str(l),None)
        if old is not None:d[str(l)]=old
        self.app.save();self.app.stage_text(l);self.app.undo_label();self.app.status.set(f'Undone: {what}.')
        if l!=self.label:
            if l in {int(x) for x in self.r['sides']['obv']['labels']}:self.app.show_die(l)
            return
        if self.fr is None:return
        self.step.set(step);self.cur=min(cur,len(self.fr['ids'])-1);self.place=place;self.seg.draw();self.draw()
    def no_change(self):
        if self.fr is None:return
        e=self.e
        if 'none' in e and not stages.places(e):
            e=self.change('“no change”')
            if e is None:return
            e.pop('none',None);self.r['stages'].pop(str(self.label),None);self.saved();self.draw();return
        if stages.sorted_places(e) and not self.app.ask(f'Mark {self.name()} as a die without changes?','The coins you sorted on this die are then forgotten. Undo brings them back.',[('No change',True)]):return
        e=self.change('“no change”')
        if e is None:return
        e.clear();e['none']=list(self.fr['ids']+self.fr['loose']);self.place=None;self.adding=False;self.step.set('Look');self.seg.draw();self.saved();self.draw();self.app.status.set(f'Saved. {self.name()}: no change.')
    def next_die(self):
        """The next die in the list that has not been looked at."""
        L=[int(x[4:]) for x in self.app.tree.get_children() if x.startswith('die:')];k=L.index(self.label) if self.label in L else -1
        for l in L[k+1:]+L[:max(k,0)]:
            if not stages.status(self.r,l):self.app.show_die(l);return
        self.app.status.set('You have looked at every die in the list.')
    def new_place(self,x,y):
        if len(self.P())>=stages.MAX_PLACES:self.app.status.set(f'{stages.MAX_PLACES} places on one die is the most the app can put in order.');return
        self.prune();e=self.change('the new place')
        if e is None:return
        # a “no change” said before stays until a second coin is sorted: the click may be a mistake
        first=self.fr['ids'][0];ref=self.r['coins'][self.fr['ref']]['id']
        p=dict(x=round(float(x),1),y=round(float(y),1),r=stages.R0,ref=ref,put={first:'A'},ex={'A':first});e.setdefault('places',[]).append(p);self.fr['xy'][stages.key(p)]=(p['x'],p['y'])
        self.place=len(e['places'])-1;self.adding=False;self.cur=min(1,len(self.fr['ids'])-1);self.whole=False;self.step.set('Sort');self.seg.draw();self.app.undo_label();self.draw();self.focus()
    def move_place(self,x,y):
        """The place could not be found again in these pictures: the user showed where it is."""
        p=self.p();e=self.change('the place')
        if e is None:return
        p=self.p();p.update(x=round(float(x),1),y=round(float(y),1),ref=self.r['coins'][self.fr['ref']]['id']);self.fr['xy'][stages.key(p)]=(p['x'],p['y']);self.saved();self.step.set('Sort');self.seg.draw();self.draw()
    def put(self,v):
        p=self.p()
        if p is None or self.fr is None or self.step.get()!='Sort':return
        c=self.fr['ids'][self.cur];fresh=c not in p['put']
        if self.change(f'the answer for {c}') is None:return
        p=self.p();p['put'][c]=v;self.e.pop('none',None)
        for g in 'AB':      # an example that was moved away: the first coin still in that group takes its place
            if p['put'].get(p['ex'].get(g))!=g:
                x=next((x for x in self.fr['ids'] if p['put'].get(x)==g),None)
                if x:p['ex'][g]=x
                else:p['ex'].pop(g,None)
        self.saved();L=self.left(p)
        if L:self.cur=next((k for k in L if k>self.cur),L[0]) if fresh else L[0];self.whole=False
        elif fresh:
            if stages.sorted_places(self.e):self.step.set('Check');self.seg.draw()
            else:self.app.status.set('Every coin looks the same at this place, or cannot be judged there. Try another place, or click “No change on this die”.')
        self.draw()
    def example(self):
        p=self.p();c=self.fr['ids'][self.cur];g=p['put'].get(c)
        if g not in ('A','B') or self.change('the example') is None:return
        self.p()['ex'][g]=c;self.saved();self.draw()
    def swap(self,k):
        if self.change('the order of the stages') is None:return
        p=self.P()[k];p['swap']=not p.get('swap');self.saved();self.draw()
    def drop_place(self,k):
        n=len(self.P()[k]['put']);all_=self.P()[k].get('whole')
        if not self.app.ask('Remove the note “re-engraved”?' if all_ else f'Remove place {k+1}?','The coins stay one die, but no longer in a before and an after. Undo brings it back.' if all_ else f'Your sorting of {n} coins at this place is removed with it. Undo brings it back.',[('Remove',True)]):return
        e=self.change('removing the note “re-engraved”' if all_ else f'removing place {k+1}')
        if e is None:return
        e['places'].pop(k)
        if not e['places']:
            e.pop('places')
            if not e:self.r['stages'].pop(str(self.label),None)
        self.place=0 if self.P() else None
        if self.place is None:self.step.set('Look');self.seg.draw()
        self.saved();self.draw()

    # ------------------------------------------------------------ keys and mouse
    def key(self,k):
        if self.fr is None:return 'break'
        s=self.step.get()
        if s=='Sort' and self.p() is not None:
            if k=='space':self.whole=not self.whole;self.draw()
            elif k!='Up':self.put({'Left':'A','Right':'B','Down':'?'}[k])
        elif s=='Look' and k in ('Left','Right'):self.flip(1 if k=='Right' else -1)
        return 'break'
    def flip(self,n):self.cur=(self.cur+n)%len(self.fr['ids']);self.draw()
    def stepped(self):
        if self.fr is None:self.step.set('Look');self.seg.draw();return
        self.adding=False
        if self.step.get()=='Sort' and self.p() is not None:L=self.left(self.p());self.cur=L[0] if L else self.cur
        self.draw();self.focus()
    def jump(self,k,step=None):
        self.cur=k;self.whole=False
        if step:self.step.set(step);self.seg.draw()
        self.draw();self.focus()
    def big(self):
        """Look: left edge, top edge and size of the big coin on the canvas."""
        W,H=self.cv.winfo_width(),self.cv.winfo_height();s=max(200,min(H-54,W-390,900));return max(56,(W-s-300)//2),8,s
    def view(self):
        """Look: the part of the 800 px picture shown (left, top, size)."""
        N=self.fr['grey'].shape[1];w=N/self.zoom;m=w/2;self.mid=[min(N-m,max(m,v*N))/N for v in self.mid];return self.mid[0]*N-m,self.mid[1]*N-m,w
    def wheeled(self,px):
        if self.fr is None:return
        s=self.step.get()
        if s=='Look':
            x0,y0,S=self.big();ex,ey=self.cv.winfo_pointerx()-self.cv.winfo_rootx()-x0,self.cv.winfo_pointery()-self.cv.winfo_rooty()-y0;N=self.fr['grey'].shape[1]
            if not (0<=ex<=S and 0<=ey<=S):return
            vx,vy,w=self.view();ax,ay=vx+ex/S*w,vy+ey/S*w;self.zoom=min(6.,max(1.,self.zoom*1.004**(-px)));w=N/self.zoom;self.mid=[(ax-ex/S*w+w/2)/N,(ay-ey/S*w+w/2)/N];self.later()
        elif s=='Sort' and self.p() is not None and not self.whole and not self.p().get('whole'):
            p=self.p();r=min(stages.RMAX,max(stages.RMIN,p.get('r',stages.R0)*1.004**px))
            if r!=p.get('r'):p['r']=r;self.dirty=True;self.later()
        elif s=='Check':
            a=self.cv.bbox('all')
            if a and a[3]>self.cv.winfo_height():self.cv.yview_scroll(int(round(px)),'units')
    def pressed(self,e):
        self.cv.focus_set();self.press_=None
        if self.fr is None or self.step.get()!='Look':return
        x0,y0,S=self.big()
        if x0<=e.x<=x0+S and y0<=e.y<=y0+S:self.view();self.press_=dict(x=e.x,y=e.y,mid=list(self.mid),far=False)
    def moved(self,e):
        d=self.press_
        if not d or self.fr is None:return
        if abs(e.x-d['x'])+abs(e.y-d['y'])>6:d['far']=True
        if d['far'] and self.zoom>1:S=self.big()[2];self.mid=[d['mid'][0]-(e.x-d['x'])/S/self.zoom,d['mid'][1]-(e.y-d['y'])/S/self.zoom];self.later()
    def released(self,e):
        d=self.press_;self.press_=None
        if not d or d['far'] or self.fr is None:return
        x0,y0,S=self.big();vx,vy,w=self.view();x,y=vx+(e.x-x0)/S*w,vy+(e.y-y0)/S*w
        lost=self.p() is not None and stages.key(self.p()) not in self.fr['xy']
        if lost:return self.move_place(x,y)
        for k,p in enumerate(self.P()):          # a place that is there already: go on with it
            q=self.fr['xy'].get(stages.key(p))
            if q and not p.get('whole') and np.hypot(q[0]-x,q[1]-y)<max(22,p.get('r',60)*.6):self.go_place(k);return
        self.new_place(x,y)
    def go_place(self,k,step='Sort'):
        self.place=k;p=self.P()[k];L=self.left(p);self.cur=L[0] if L else self.cur;self.whole=False;self.adding=False;self.step.set(step);self.seg.draw();self.draw();self.focus()

    # ------------------------------------------------------------ pictures
    def img(self,g,size,r=10,ring=None):
        """Grey picture as a rounded Tk image."""
        g=cv2.resize(g,(size,size),interpolation=cv2.INTER_AREA if g.shape[0]>size else cv2.INTER_CUBIC);S=3 if size<500 else 2
        m=Image.new('L',(size*S,size*S),0);ImageDraw.Draw(m).rounded_rectangle((0,0,size*S-1,size*S-1),radius=r*S,fill=255)
        out=Image.new('RGB',(size,size),tuple(v//257 for v in self.cv.winfo_rgb(self.C['BG'])));out.paste(Image.fromarray(g).convert('RGB'),(0,0),m.resize((size,size),Image.LANCZOS))
        return ImageTk.PhotoImage(out,master=self.cv)
    def pic(self,c,p,size,r=10):
        """Coin c at place p (None: the whole coin), kept for the next time."""
        k=(c,stages.key(p)+(round(p.get('r',60)),) if p else None,size,r)
        if k not in self.ph:
            if len(self.ph)>900:self.ph.clear()
            g=self.fr['grey'][self.fr['pos'][c]]
            self.ph[k]=self.img(stages.close_up(g,self.fr['xy'][stages.key(p)],p.get('r',60)) if p else g,size,r)
        return self.ph[k]
    def later(self):
        if not getattr(self,'_soon',None):self._soon=self.cv.after(15,self.soon)
    def soon(self):
        self._soon=None
        if self.shown:self.draw()
        if getattr(self,'dirty',False):
            self.dirty=False
            if getattr(self,'_save',None):self.cv.after_cancel(self._save)
            self._save=self.cv.after(700,self.app.save)
    def text(self,x,y,t,font='F_BODY',fill='TEXT',anchor='nw',tags=(),**k):
        return self.cv.create_text(x,y,text=t,font=self.C[font],fill=self.C.get(fill,fill),anchor=anchor,tags=tags,**k)
    def link(self,x,y,t,fn,anchor='nw',font='F_SMALL'):
        return self.cv.create_window(x,y,window=Link(self.cv,t,fn,self.C['ACCENT'],self.C[font],self.C['BG']),anchor=anchor)
    def clean(self):
        for w in self.cv.winfo_children():w.destroy()
        self.cv.delete('all');self.keep=[]
    def message(self,t):
        self.clean();self.strip.delete('all');self.side.pack_forget();self.sideline.pack_forget();self.none.configure(state='disabled',text='No change on this die');self.show_link()
        for w in self.chips.winfo_children():w.destroy()
        self.text(24,40,t,width=max(300,self.cv.winfo_width()-60),fill='MUTED')

    # ------------------------------------------------------------ drawing
    def show_link(self):
        """Dies that were put in order in an earlier version keep that order; it is one click away."""
        a=states.state(self.r,self.label) if self.r and self.label is not None else None;s=self.r.get('small_states',{}).get(str(self.label)) if self.r else None
        n=len(a.get('constraints',[])) if a else 0;t=f'Your timeline of this die ({n} placement{"s" if n!=1 else ""})' if n else 'Your earlier order of this die' if s else 'The timeline of this die' if a else ''
        self.older.configure(text=t)
        if t:self.older.pack(anchor='e')
        else:self.older.pack_forget()
    def show_older(self):self.app.old_order(True)
    def draw(self):
        if self.fr is None or not self.shown or self.r is None or self.label not in self.r['sides']['obv']['labels']:return
        e=self.e;s=self.step.get();P=self.P();none='none' in e and not P
        if self.place is not None and self.place>=len(P):self.place=0 if P else None
        n=len(self.fr['all']);self.title.set(self.name());self.sub.set(f'{n} coins')
        self.none.configure(state='normal',text='✓ No change  ·  take it back' if none else 'No change on this die');self.show_link();self.clean()
        for w in self.chips.winfo_children():w.destroy()
        if P and s!='Look':self.draw_chips(P,s)
        if s=='Check':self.side.pack(side='right',fill='y',before=self.cv);self.sideline.pack(side='right',fill='y',before=self.cv);self.strip.pack_forget();self.line.pack_forget()
        else:
            self.side.pack_forget();self.sideline.pack_forget()
            if not self.strip.winfo_manager():self.strip.pack(side='bottom',fill='x',padx=16,before=self.cv);self.line.pack(side='bottom',fill='x',before=self.cv)
        if not getattr(self,'_in',False):
            self._in=True
            try:self.cv.update_idletasks()
            finally:self._in=False
        self.cv.configure(scrollregion=(0,0,1,1));self.cv.yview_moveto(0)
        {'Look':self.draw_look,'Sort':self.draw_sort,'Check':self.draw_check}[s]()
        if s!='Check':self.draw_strip()
    def draw_chips(self,P,s):
        C=self.C
        if s=='Sort' and len(P)>1:
            for k,p in enumerate(P):
                on=k==self.place;l=Link(self.chips,'Re-engraved' if p.get('whole') else f'Place {k+1}',lambda k=k:self.go_place(k),C['TEXT'] if on else C['ACCENT'],(C['F_SMALL'][0],C['F_SMALL'][1],'bold') if on else C['F_SMALL'],C['BG']);l.pack(side='left',padx=(0,14))
        if s=='Check' or not self.left(P[self.place]):Link(self.chips,'+ Another place that changes',self.another,C['ACCENT'],C['F_SMALL'],C['BG']).pack(side='left')
    def another(self):self.adding=True;self.step.set('Look');self.seg.draw();self.draw();self.focus()
    def draw_look(self):
        cv=self.cv;W,H=cv.winfo_width(),cv.winfo_height();x0,y0,S=self.big();c=self.fr['ids'][self.cur];g=self.fr['grey'][self.cur];vx,vy,w=self.view();N=g.shape[1]
        M=np.float64([[S/w,0,-vx*S/w],[0,S/w,-vy*S/w]]);im=cv2.warpAffine(g,M,(S,S),flags=cv2.INTER_AREA if S<w else cv2.INTER_CUBIC,borderValue=255) if self.zoom>1 else cv2.resize(g,(S,S),interpolation=cv2.INTER_AREA if S<N else cv2.INTER_CUBIC)
        self.keep=[ImageTk.PhotoImage(Image.fromarray(im),master=cv)];cv.create_image(x0,y0,image=self.keep[0],anchor='nw',tags=('coin',));cv.tag_bind('coin','<Enter>',lambda e:cv.configure(cursor='crosshair'));cv.tag_bind('coin','<Leave>',lambda e:cv.configure(cursor=''))
        for k,p in enumerate(self.P()):
            q=self.fr['xy'].get(stages.key(p))
            if not q or p.get('whole'):continue
            x,y,r=x0+(q[0]-vx)/w*S,y0+(q[1]-vy)/w*S,p.get('r',60)/w*S*.6
            if x0<x<x0+S and y0<y<y0+S:cv.create_oval(x-r,y-r,x+r,y+r,outline=self.C['ACCENT'],width=2);len(self.P())>1 and cv.create_text(x+r+4,y,text=str(k+1),anchor='w',fill=self.C['ACCENT'],font=self.C['F_HEAD'])
        for t,x,n in (('‹',x0-30,-1),('›',x0+S+30,1)):
            i=cv.create_text(x,y0+S/2,text=t,fill=self.C['ACCENT'],font=(self.C['F_DIE'][0],self.C['F_DIE'][1]+12),tags=(f'nav{n}',));cv.tag_bind(f'nav{n}','<Button-1>',lambda e,n=n:self.flip(n))
        self.text(x0+S/2,y0+S+10,self.full(c),'F_HEAD',anchor='n');self.text(x0+S/2,y0+S+28,f'{self.cur+1} of {len(self.fr["ids"])}','F_SMALL','MUTED',anchor='n')
        x=x0+S+70;w_=max(150,min(270,W-x-14));e=self.e;none='none' in e and not self.P();lost=self.p() is not None and stages.key(self.p()) not in self.fr['xy']
        if lost:h,t='Where was the place?',['The photos changed, so the app cannot tell where your place is now. Your sorting is kept.','Click the place on the coin.']
        elif none:h,t='No change on this die',['You marked that every coin shows the die in the same state.']+([f'{self.new()} coin{"s" if self.new()!=1 else ""} came in since then.'] if self.new() else [])
        elif self.P() and all(p.get('whole') for p in self.P()):h,t='Does anything else change?',['You noted that this die was re-engraved. If it also changed at another time, click that place and you get one more stage.']
        elif self.adding or self.P():h,t='Does another place change?',['Click it, and you get one more stage. The circles are the places you have already.']
        else:h,t='Does anything change?',['Flip through the coins with ← and →. The design stays still, so a change stands out.','Click the place that changes.','If nothing changes, click “No change on this die”, top right.']
        i=self.text(x,y0+S*.3,h,'F_HEAD',width=w_);y=cv.bbox(i)[3]+8
        for v in t+['Scroll to zoom in.']:i=self.text(x,y,v,'F_BODY','MUTED' if v.startswith('Scroll') else 'TEXT',width=w_);y=cv.bbox(i)[3]+9
        if none:self.link(x,y+4,'Next die ›',self.next_die,font='F_BODY')
        elif self.fr['loose']:self.text(x,y+10,'Left out, could not be lined up: '+', '.join(self.fr['loose'])+'. Check that '+('it is' if len(self.fr['loose'])==1 else 'they are')+' really this die.','F_SMALL','MUTED',width=w_)
    def new(self):k=set(self.e.get('none',[]));return sum(c not in k for c in self.fr['all'])
    def draw_sort(self):
        cv=self.cv;W,H=cv.winfo_width(),cv.winfo_height();p=self.p()
        if p is None or stages.key(p) not in self.fr['xy']:
            self.text(W/2,H*.4,'First show where the die changes: go to 1 Look and click the place.' if p is None else 'The photos changed, so your place has to be shown again. Your sorting is kept.',anchor='center',width=W-80)
            self.cv.create_window(W/2,H*.4+44,window=BigButton(cv,'Go to Look',lambda:(self.step.set('Look'),self.seg.draw(),self.draw(),self.focus()),self.C['ACCENT'],self.C['F_HEAD'],self.C['BG']));return
        c=self.fr['ids'][self.cur];ex=p['ex'];two='B' in ex;mine=p['put'].get(c);n={g:sum(p['put'].get(x)==g for x in self.fr['ids']) for g in 'AB?'}
        m=int(max(180,min(H-190,(W-90)*.42,560)));s=int(m*.68);gap=min(28,max(10,(W-m-2*s)//4));cx=W//2;y0=max(40,(H-m-130)//2);ys=y0+m-s
        self.text(cx,y0-30,('Which one does it look like?' if two else 'Is it the same as A, or different?'),'F_HEAD',anchor='n')
        P_=None if self.whole or p.get('whole') else p;cv.create_image(cx,y0,image=self.pic(c,P_,m,12),anchor='n')
        for g,x in (('A',cx-m//2-gap-s),('B',cx+m//2+gap)):
            y=y0+(m-s)//2;cv.create_oval(x,y-20,x+11,y-9,fill=COL[g],outline='');self.text(x+18,y-15,f'Group {g}','F_HEAD',anchor='w');self.text(x+s,y-15,f'{n[g]} coin{"s" if n[g]!=1 else ""}','F_SMALL','MUTED',anchor='e')
            if g in ex and ex[g] in self.fr['pos']:
                cv.create_image(x,y,image=self.pic(ex[g],P_,s),anchor='nw');i=self.text(x,y+s+7,self.full(ex[g]),'F_SMALL',width=s);self.text(x,cv.bbox(i)[3]+2,'Coins you said look like this one','F_SMALL','MUTED',width=s)
            else:
                cv.create_rectangle(x,y,x+s,y+s,outline='#c9c9cf',dash=(5,4));self.text(x+s/2,y+s/2,'The first coin that looks different will be shown here','F_SMALL','MUTED',anchor='center',width=s-40,justify='center')
        # room for the longest name of this die, so the buttons stay where they are from coin to coin
        fh=tkfont.Font(font=self.C['F_HEAD']);rows=max(1,max(-(-fh.measure(self.full(x))*108//(100*m)) for x in self.fr['ids']))
        self.text(cx,y0+m+8,self.full(c),'F_HEAD',anchor='n',width=m,justify='center');y=y0+m+16+rows*fh.metrics('linespace')
        F=self.C['F_HEAD'];bw=(m-12)//3
        for k,(g,t,col) in enumerate((('A','← Like A' if two else '← Same as A',GREEN),('?','↓ Can’t tell',GREY),('B','Like B →' if two else 'Different →',ORANGE))):
            b=BigButton(cv,t,lambda g=g:self.put(g),col,F,self.C['BG'],width=bw);b.configure(default='active' if mine==g else 'normal');cv.create_window(cx-m//2+k*(bw+6),y,window=b,anchor='nw')
        y+=44;all_=p.get('whole');all_ or self.link(cx-m//2,y,'Show the place (space)' if self.whole else 'Show the whole coin (space)',lambda:(setattr(self,'whole',not self.whole),self.draw(),self.focus()))
        if m<380:y+=20;cx=cx-m                              # no room beside the link: on the next line, left
        an='nw' if m<380 else 'ne'
        if mine in ('A','B') and ex.get(mine)!=c:self.link(cx+m//2,y,f'Use as the example of group {mine}',self.example,anchor=an)
        elif not self.whole and not all_:self.text(cx+m//2,y+2,'Scroll to see more around it','F_SMALL','MUTED',anchor=an)
    def draw_strip(self):
        st=self.strip;st.delete('all');p=self.p() if self.step.get()=='Sort' else None
        if p is not None and stages.key(p) not in self.fr['xy']:p=None
        w=TH+9
        for k,c in enumerate(self.fr['ids']):
            x=8+k*w;t=f's{k}'
            st.create_image(x,9,image=self.pic(c,p,TH,6),anchor='nw',tags=(t,));v=p['put'].get(c) if p else None
            if v:st.create_rectangle(x+4,9+TH+3,x+TH-4,9+TH+7,fill=COL[v],outline='',tags=(t,))
            if k==self.cur:st.create_rectangle(x-3,6,x+TH+3,9+TH+(10 if p else 3),outline=self.C['ACCENT'],width=2)
            st.tag_bind(t,'<Button-1>',lambda e,k=k:self.jump(k))
        tot=16+len(self.fr['ids'])*w;W=max(1,st.winfo_width());st.configure(scrollregion=(0,0,max(tot,W),TH+20));st.xview_moveto(max(0,min(1,(8+self.cur*w+TH/2-W/2)/max(tot,W))))
    def draw_check(self):
        cv=self.cv;W,H=cv.winfo_width(),cv.winfo_height();S=self.sm=stages.summary(self.e,self.fr['ids']);P=self.P();x0=24;self.draw_side(S)
        if not S['stages']:
            self.text(W/2,H*.4,'Nothing to check yet. Sort the coins of this die into two groups first.',anchor='center',width=W-80);return
        n=len(S['stages']);size=int(max(150,min((W-2*x0-(n-1)*22)/n,H*.55,620)))
        self.text(x0,8,'Each stage of the die, all its coins blended into one picture','F_HEAD');self.text(x0,28,'Wear and scratches of single coins fade away. What is left is the die.','F_SMALL','MUTED')
        for k,ids in enumerate(S['stages']):
            x=x0+k*(size+22);g=self.blended(ids);im=self.img(g,size,12);self.keep.append(im)
            cv.create_oval(x,56,x+11,67,fill=STAGE[k%7],outline='');i=self.text(x+18,61,f'Stage {k+1}','F_HEAD',anchor='w');self.text(cv.bbox(i)[2]+10,61,f'{len(ids)} coin{"s" if len(ids)!=1 else ""}','F_SMALL','MUTED',anchor='w');cv.create_image(x,78,image=im,anchor='nw')
        y=78+size+14
        if S['order']:
            for j,p in enumerate(S['order']):
                k=P.index(p);b='AB' if not p.get('swap') else 'BA';all_=p.get('whole');self.text(x0,y+6,(f'Change {j+1}  ·  ' if len(P)>1 else '')+'Re-engraved' if all_ else f'Change {j+1}  (place {k+1})' if len(P)>1 else 'What changed','F_HEAD')
                if stages.key(p) in self.fr['xy']:
                    for m,g in enumerate(b):
                        ids=[c for c in self.fr['ids'] if p['put'].get(c)==g];im=self.img(stages.close_up(self.blended(ids),self.fr['xy'][stages.key(p)],p.get('r',60)),120);self.keep.append(im);cv.create_image(x0+m*150,y+28,image=im,anchor='nw')
                    self.text(x0+135,y+88,'›','F_DIE','MUTED',anchor='center')
                self.link(x0+290,y+50,'⇄ Swap: the right one came first',lambda k=k:self.swap(k),font='F_BODY');self.link(x0+290,y+76,'Look through the coins again' if all_ else 'Go back to this place',lambda k=k:self.go_place(k));self.link(x0+290,y+98,'Remove this note' if all_ else 'Remove this place',lambda k=k:self.drop_place(k));y+=164
        i=self.text(x0,y,'A recut or broken detail usually gets bigger, so the bigger one is usually later.','F_SMALL','MUTED',width=W-2*x0);y=cv.bbox(i)[3]+10
        if n>1:
            rv=stages.reverse_dies(self.r,S['stage']);both=sorted((l for l,v in rv.items() if len(v)>1),key=lambda l:review.die_name(self.r,'rev',l))
            if both:i=self.text(x0,y,'Reverse dies used in more than one stage: '+', '.join(review.die_name(self.r,'rev',l) for l in both)+'. They were in use when the die changed.','F_SMALL','TEXT',width=W-2*x0);y=cv.bbox(i)[3]+10
        cv.configure(scrollregion=(0,0,W,max(H,y+10)),yscrollincrement=1)
    def blended(self,ids):
        k=('blend',tuple(ids),id(self.fr))
        if k not in self.ph:self.ph[k]=stages.blend(self.fr,ids)
        g=self.ph[k];return g if g is not None else np.full(self.fr['grey'].shape[1:],255,np.uint8)
    def draw_side(self,S):
        """The coins of each stage, and those without one."""
        sd=self.side;sd.delete('all');C=self.C;y=[12];P=self.P();p=self.p();p=p if p is not None and stages.key(p) in self.fr['xy'] else None
        def head(t,note=None,col=None):
            if col:sd.create_oval(16,y[0]+3,26,y[0]+13,fill=col,outline='')
            i=sd.create_text(32 if col else 16,y[0],anchor='nw',text=t,font=C['F_HEAD'],fill=C['TEXT']);y[0]=sd.bbox(i)[3]+4
            if note:i=sd.create_text(16,y[0],anchor='nw',text=note,font=C['F_SMALL'],fill=C['MUTED'],width=266);y[0]=sd.bbox(i)[3]+6
        def rows(ids):
            m=tkfont.Font(font=C['F_SMALL']).measure
            for c in ids:
                t='c'+str(self.fr['pos'][c]);sd.create_image(16,y[0],image=self.pic(c,p,36,5),anchor='nw',tags=(t,));n=self.full(c).replace('\n',' ');sd.create_text(62,y[0]+18,anchor='w',text=short(n,m,222),font=C['F_SMALL'],fill=C['TEXT'],tags=(t,))
                sd.tag_bind(t,'<Button-1>',lambda e,k=self.fr['pos'][c]:self.jump(k,'Sort'));y[0]+=42
            y[0]+=12
        if S['conflict']:head(f"Do not fit one order  ·  {len(S['conflict'])}",'With this order these coins would show a later change before an earlier one. One of them is sorted wrongly, or one of the changes went the other way: try Swap.');rows(S['conflict'])
        if S['loose'] and S['stages']:head(f"Not placed  ·  {len(S['loose'])}",'They stay out of the stages. Click one to look at it again.');rows(S['loose'])
        for k,ids in enumerate(S['stages']):head(f'Stage {k+1}  ·  {len(ids)}',col=STAGE[k%7]);rows(ids)
        if self.fr['loose']:head('Could not be lined up',', '.join(self.fr['loose']))
        sd.configure(scrollregion=(0,0,300,max(y[0],sd.winfo_height())));sd.yview_moveto(0)
