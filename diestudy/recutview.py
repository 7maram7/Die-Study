"""'Same die, re-engraved…': the coins of two dies averaged into one picture each, and one question: which came first?
Also opened for a pair that has the note already, to swap the two or to take the note back."""
import threading,traceback
import tkinter as tk
from tkinter import ttk
import cv2
from PIL import Image,ImageDraw,ImageTk
from . import features,review,stages,study
from .widgets import BigButton,Link,GREY

def coins_text(ids,first):
    n=len(ids)-1;return first+(f' and {n} more coin{"s" if n!=1 else ""}' if n else '')

class RecutWindow:
    def __init__(self,app,side,a,b,Segmented,note=None):
        """a, b: positions of the two coins on this side. note: the note they have already."""
        self.app=app;self.side=side;self.note=note;self.r=r=app.result;C=self.C=app.colors();d=r['sides'][side];L=d['labels'];cid=lambda k:r['coins'][d['coins'][k]]['id']
        self.labels=list(L);self.pics=None;self.on=0;self.job=None;self.keep=[]
        if note:
            put=note['put'];first='B' if note.get('swap') else 'A';g=[[k for k,l in enumerate(L) if l==L[a] and put.get(cid(k))==x] for x in (first,'AB'[first=='A'])]
            if put.get(cid(a))!=first:a,b=b,a
            self.names=['Before','After']
        else:
            if review.number_key(r,side,L[a])>review.number_key(r,side,L[b]):a,b=b,a             # the lower number left; the joined die keeps it
            g=[[k for k,l in enumerate(L) if l==L[x]] for x in (a,b)];self.names=[review.die_name(r,side,L[x]) for x in (a,b)]
        self.pair=(a,b);self.groups=g;self.caps=[coins_text([cid(k) for k in x],cid(q)) for x,q in zip(g,(a,b))]
        top=app.front();w=self.win=tk.Toplevel(top);w.title('Same die, re-engraved');w.configure(bg=C['BG']);w.transient(top);W,H=880,min(720,w.winfo_screenheight()-130)
        w.geometry(f'{W}x{H}+{max(10,top.winfo_rootx()+(top.winfo_width()-W)//2)}+{max(30,top.winfo_rooty()+20)}');w.minsize(700,480)
        f=ttk.Frame(w,padding=(24,18,24,18));f.pack(fill='both',expand=True)
        head=ttk.Frame(f);head.pack(fill='x');ttk.Label(head,text='This die was re-engraved' if note else 'Which came first?',style='Die.TLabel').pack(side='left')
        self.mode=tk.StringVar(value='Side by side');s=self.seg=Segmented(head,[(x,x) for x in ('Side by side','Blink')],self.mode,self.draw,bg=C['BG']);s.configure(width=200);s.pack(side='right')
        ttk.Label(f,text='Each picture is an average of up to 12 coins: wear and scratches fade, so what was cut again stands out. Blink shows it best.',style='Muted.TLabel',wraplength=W-60,justify='left').pack(anchor='w',pady=(4,8))
        n=[len(x) for x in g];foot=ttk.Frame(f);foot.pack(side='bottom',fill='x',pady=(12,0))
        if note:
            Link(foot,'Remove this note',self.remove,C['ACCENT'],C['F_SMALL'],C['BG']).pack(side='left');Link(foot,'⇄ Swap: the right one came first',self.swap,C['ACCENT'],C['F_SMALL'],C['BG']).pack(side='left',padx=(22,0))
            ttk.Button(foot,text='Close',command=self.close).pack(side='right');self.buttons=[]
        else:
            Link(foot,'I don’t know yet',self.unsure,C['ACCENT'],C['F_SMALL'],C['BG']).pack(side='right')
            ttk.Label(foot,text=f'They become one die, {self.names[0]}, with {sum(n)} coins: {n[0]} of {self.names[0]} and {n[1]} of {self.names[1]}, kept apart as before and after. ⌘Z undoes it.',style='Muted.TLabel',wraplength=W-210,justify='left').pack(side='left')
            bb=ttk.Frame(f);bb.pack(side='bottom',fill='x',pady=(10,0));bb.grid_columnconfigure((0,1),weight=1,uniform='b')
            self.buttons=[BigButton(bb,f'{x} came first',lambda k=k:self.answer(k),C['ACCENT'],C['F_HEAD'],C['BG'],width=230) for k,x in enumerate(self.names)]
            for k,b_ in enumerate(self.buttons):b_.grid(row=0,column=k)
            ttk.Label(f,text='The older state is usually more worn. The re-cut lines are fresh and sharp, and often bigger or deeper.',style='Muted.TLabel').pack(side='bottom',pady=(8,0))
        cv=self.cv=tk.Canvas(f,bg=C['BG'],highlightthickness=0);cv.pack(fill='both',expand=True);cv.bind('<Configure>',lambda e:self.draw())
        w.bind('<Escape>',lambda e:self.close());w.bind('<space>',lambda e:(self.mode.set('Blink' if self.mode.get()!='Blink' else 'Side by side'),self.seg.draw(),self.draw()));w.protocol('WM_DELETE_WINDOW',self.close)
        self.text='Averaging the coins of the two dies…';self.load();w.lift();w.focus_force();w.grab_set()
    def load(self):
        say=self.app.q.put;gone=lambda:self.win is None
        def step(i,n):
            if not gone():say(('call',lambda:self.progress(f'Averaging the coins of the two dies…  {i} of {n}')))
        def work():
            try:
                with features.GPU:out=None if gone() else stages.two(self.r,self.side,*self.groups,progress=step,cancel=gone)
            except study.Cancelled:return
            except Exception:traceback.print_exc();out=None
            say(('call',lambda:self.loaded(out)))
        threading.Thread(target=work,daemon=True).start()
    def progress(self,t):
        if self.win and not self.pics:self.text=t;self.draw()
    def loaded(self,out):
        if not self.win:return
        if not out or any(p is None for p,_ in out):self.text='The coins of these two dies could not be lined up, so there is no picture. You can still answer.'
        else:self.pics=out
        self.draw()
    def picture(self,g,size):
        im=Image.fromarray(cv2.resize(g,(size,size),interpolation=cv2.INTER_AREA if g.shape[0]>size else cv2.INTER_CUBIC));m=Image.new('L',(size*3,size*3),0);ImageDraw.Draw(m).rounded_rectangle((0,0,size*3-1,size*3-1),radius=36,fill=255)
        out=Image.new('RGB',(size,size),'white');out.paste(im.convert('RGB'),(0,0),m.resize((size,size),Image.LANCZOS));return ImageTk.PhotoImage(out,master=self.cv)
    def draw(self):
        cv=self.cv;C=self.C
        if self.job:cv.after_cancel(self.job);self.job=None
        cv.delete('all');W,H=cv.winfo_width(),cv.winfo_height()
        if W<50:return
        blink=self.mode.get()=='Blink' and self.pics;s=max(120,min(H-44,W-20 if blink else (W-28)//2));y=max(0,(H-44-s)//2)
        if not self.pics:cv.create_text(W/2,H/2,text=self.text,font=C['F_BODY'],fill=C['MUTED'],width=W-80,justify='center');return
        self.keep=[self.picture(p,s) for p,_ in self.pics]
        def cap(k,x):
            t=cv.create_text(x,y+s+8,text=self.names[k],anchor='n',font=C['F_HEAD'],fill=C['TEXT']);u=cv.create_text(x,y+s+26,text=self.caps[k]+('' if self.pics[k][1] else '  ·  could not be lined up'),anchor='n',font=C['F_SMALL'],fill=C['MUTED']);return t,u
        if not blink:
            for k in (0,1):x=W/2+(-1,1)[k]*(s/2+14);cv.create_image(x,y,image=self.keep[k],anchor='n');cap(k,x)
            return
        self.item=cv.create_image(W/2,y,image=self.keep[self.on],anchor='n');self.capt=[cap(k,W/2) for k in (0,1)];self.blink(False)
    def blink(self,turn=True):
        try:
            if turn:self.on=1-self.on
            self.cv.itemconfigure(self.item,image=self.keep[self.on])
            for k in (0,1):
                for i in self.capt[k]:self.cv.itemconfigure(i,state='normal' if k==self.on else 'hidden')
            self.job=self.cv.after(700,self.blink)
        except tk.TclError:self.job=None
    def same(self):
        """False when the dies are not those this window was opened for any more (coins came or went): then nothing is done."""
        if self.app.result is self.r and self.r['sides'][self.side]['labels']==self.labels:return True
        self.close();self.app.status.set('The dies changed while that window was open, so nothing was done. Open it again.');return False
    def answer(self,k):
        if self.same() and self.app.idle():
            a,b=self.pair;self.win.grab_release()
            if self.app.join_recut(self.side,a,b,(a,b)[k]):self.close()
            elif self.win:self.win.grab_set()
    def unsure(self):
        if self.same() and self.app.idle():a,b=self.pair;self.close();self.app.recut_later(self.side,a,b)
    def swap(self):
        if self.same() and self.app.idle():
            self.app.change_recut(self.side,self.labels[self.pair[0]],self.note,'swap');self.pair=self.pair[::-1];self.groups.reverse();self.caps.reverse()
            if self.pics:self.pics.reverse()
            self.draw()
    def remove(self):
        if self.same() and self.app.idle():self.app.change_recut(self.side,self.labels[self.pair[0]],self.note,'remove');self.close()
    def close(self):
        w=self.win
        if w is None:return
        self.win=None
        if self.job:
            try:self.cv.after_cancel(self.job)
            except tk.TclError:pass
            self.job=None
        try:w.destroy()
        except tk.TclError:pass
