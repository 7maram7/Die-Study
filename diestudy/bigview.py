"""Larger comparison window: the two coins side by side, overlaid or blinking, as big as the window, with zoom.
Both coins always show the same spot. Scroll or pinch-scroll to zoom, drag to move, double-click for the whole coin."""
import tkinter as tk
from tkinter import ttk
import cv2,numpy as np
from . import widgets
from .widgets import BigButton,Link,GREEN,RED
from PIL import Image,ImageTk

def wheel(widget,fn):
    """fn(pixels) for mouse wheels and trackpads alike (Tk 9 sends trackpad scrolling as its own event). Down is positive."""
    def mouse(e):fn(-e.delta*3 if abs(e.delta)<40 else -e.delta/120*40)
    def pad(e):d=int(e.delta)&0xffff;fn(-(d-0x10000 if d&0x8000 else d))
    widget.bind('<MouseWheel>',mouse)
    try:widget.bind('<TouchpadScroll>',pad)
    except tk.TclError:pass

class BigView:
    MODES=('Side by side','Overlay','Blink')
    def __init__(self,app,C,Segmented):
        self.app=app;self.C=C;w=self.win=tk.Toplevel(app.root);w.title('Compare');w.configure(bg=C['BG'])
        W,H=min(1500,w.winfo_screenwidth()-60),min(980,w.winfo_screenheight()-110);w.geometry(f'{W}x{H}+30+40');w.minsize(1120,540)
        self.zoom=1.;self.c=[.5,.5];self.on=False;self.job=None;self.drag=None;self.img=None
        head=ttk.Frame(w,padding=(18,12,18,6));head.pack(fill='x')
        self.t1=tk.StringVar();self.t2=tk.StringVar()
        ttk.Label(head,textvariable=self.t1,style='Die.TLabel').pack(side='left')
        ttk.Label(head,textvariable=self.t2,style='Die.TLabel').pack(side='right')
        # packed before the picture, so a small window never hides the buttons. Left: how the two are shown; middle: the answer; right: which coin
        foot=ttk.Frame(w,padding=(18,8,18,16));foot.pack(side='bottom',fill='x');foot.grid_columnconfigure((0,2),weight=1,uniform='f')
        L=ttk.Frame(foot);L.grid(row=0,column=0,sticky='w');M=ttk.Frame(foot);M.grid(row=0,column=1);R=ttk.Frame(foot);R.grid(row=0,column=2,sticky='e')
        self.seg=Segmented(L,[(x,x) for x in self.MODES],app.mode,app.render,bg=C['BG']);self.seg.configure(width=250);self.seg.pack(anchor='w')
        sl=self.slider=ttk.Frame(L);sl.pack(anchor='w',pady=(8,0));ttk.Label(sl,text='First',style='Muted.TLabel').pack(side='left',padx=(0,6))
        ttk.Scale(sl,from_=0,to=100,variable=app.alpha,length=150,command=lambda v:app.render()).pack(side='left');ttk.Label(sl,text='Second',style='Muted.TLabel').pack(side='left',padx=(6,0))
        dec=ttk.Frame(M);dec.pack()
        self.same=BigButton(dec,'✓ Same die',lambda:app.decide(True),GREEN,C['F_HEAD'],C['BG'],width=150);self.same.pack(side='left',padx=(0,8))
        self.diff=BigButton(dec,'✗ Different dies',lambda:app.decide(False),RED,C['F_HEAD'],C['BG'],width=150);self.diff.pack(side='left')
        ln=ttk.Frame(M);ln.pack(fill='x',pady=(8,0))
        self.recut=Link(ln,'Same die, re-engraved…',app.recut,C['ACCENT'],C['F_SMALL'],C['BG']);self.recut.pack(side='left');self.ask=Link(ln,'Not sure, ask later',app.not_sure,C['ACCENT'],C['F_SMALL'],C['BG']);self.ask.pack(side='right')
        st=ttk.Frame(R);st.pack(anchor='e')
        self.prev=ttk.Button(st,text='‹',width=2,command=lambda:app.step(-1));self.prev.pack(side='left');self.next=ttk.Button(st,text='›',width=2,command=lambda:app.step(1));self.next.pack(side='left',padx=(2,14))
        ttk.Button(st,text='−',width=2,command=lambda:self.scale(1/1.4)).pack(side='left');ttk.Button(st,text='+',width=2,command=lambda:self.scale(1.4)).pack(side='left',padx=2);ttk.Button(st,text='Whole coin',command=self.whole).pack(side='left')
        self.where=tk.StringVar();ttk.Label(R,textvariable=self.where,style='Muted.TLabel').pack(anchor='e',pady=(10,0))
        info=ttk.Frame(w,padding=(18,4,18,0));info.pack(side='bottom',fill='x')
        ttk.Label(info,textvariable=app.pair_info,style='Muted.TLabel',wraplength=W-60,justify='center').pack()
        self.cv=tk.Canvas(w,bg=C['BG'],highlightthickness=0,cursor=widgets.GRAB);self.cv.pack(fill='both',expand=True,padx=18)
        self.cv.bind('<Configure>',lambda e:self.draw());self.cv.bind('<ButtonPress-1>',self.press);self.cv.bind('<B1-Motion>',self.move)
        self.cv.bind('<ButtonRelease-1>',lambda e:setattr(self,'drag',None));self.cv.bind('<Double-Button-1>',lambda e:self.whole())
        wheel(self.cv,self.wheeled);w.bind('<Escape>',lambda e:self.close());w.protocol('WM_DELETE_WINDOW',self.close)
    def close(self):
        if self.job:self.win.after_cancel(self.job);self.job=None
        self.app.big=None;self.win.destroy()
    # ---- where we look
    def panes(self):
        W,H=max(50,self.cv.winfo_width()),max(50,self.cv.winfo_height())
        return ([(0,0,(W-16)//2,H),((W-16)//2+16,0,(W-16)//2,H)] if self.split() else [(0,0,W,H)])
    def split(self):return self.app.view_pair is not None and self.app.view_pair[1] is not None and (self.app.mode.get()=='Side by side' or not self.app.view_pair[2])
    def k(self):
        """Screen pixels per picture pixel."""
        x=self.panes()[0];h,w=self.app.view_pair[0].shape[:2];return self.zoom*min(x[2]/w,x[3]/h)
    def scale(self,f,at=None):
        if self.app.view_pair is None:return
        z=min(12.,max(1.,self.zoom*f));h,w=self.app.view_pair[0].shape[:2]
        if at:
            # the spot under the mouse stays under the mouse
            p=next((p for p in self.panes() if p[0]<=at[0]<=p[0]+p[2]),self.panes()[0]);dx,dy=at[0]-p[0]-p[2]/2,at[1]-p[1]-p[3]/2
            k0=self.k();k1=k0*z/self.zoom;self.c[0]+=dx*(1/k0-1/k1)/w;self.c[1]+=dy*(1/k0-1/k1)/h
        self.zoom=z;self.clamp();self.draw()
    def wheeled(self,px):
        e=self.cv;self.scale(1.0025**(-px),(e.winfo_pointerx()-e.winfo_rootx(),e.winfo_pointery()-e.winfo_rooty()))
    def whole(self):self.zoom=1.;self.c=[.5,.5];self.draw()
    def clamp(self):
        m=.5/self.zoom;self.c=[min(1-m,max(m,v)) for v in self.c]
    def press(self,e):self.drag=(e.x,e.y,*self.c)
    def move(self,e):
        if not self.drag or self.app.view_pair is None:return
        k=self.k();h,w=self.app.view_pair[0].shape[:2];x,y,cx,cy=self.drag
        self.c=[cx-(e.x-x)/k/w,cy-(e.y-y)/k/h];self.clamp();self.draw()
    # ---- drawing
    def part(self,im,w,h):
        """The visible part of a picture, w x h screen pixels."""
        k=self.k();H,W=im.shape[:2];M=np.float64([[k,0,w/2-self.c[0]*W*k],[0,k,h/2-self.c[1]*H*k]])
        if k<1:im=cv2.resize(im,None,fx=k,fy=k,interpolation=cv2.INTER_AREA);M=np.float64([[1,0,M[0,2]],[0,1,M[1,2]]])
        return cv2.warpAffine(im,M,(w,h),flags=cv2.INTER_CUBIC,borderValue=(255,255,255))
    def draw(self):
        if self.job:self.win.after_cancel(self.job);self.job=None
        a=self.app;v=a.view_pair;self.cv.delete('all')
        for b,o in ((self.same,a.same_btn),(self.diff,a.diff_btn),(self.recut,a.recut_btn),(self.ask,a.ask_btn)):b.configure(text=o.cget('text'),state=o.cget('state') if v and v[1] is not None else 'disabled',default=o.cget('default'))
        self.seg.draw();on=v is not None and v[1] is not None and not self.split() and a.mode.get()=='Overlay'
        for x in self.slider.winfo_children():
            if isinstance(x,ttk.Scale):x.state(['!disabled' if on else 'disabled'])
        self.where.set(a.step_text.get());self.t1.set(a.pair_title.get());self.t2.set(a.pair_title2.get())
        for b in (self.next,self.prev):b.configure(state='normal' if a.step_list() else 'disabled')
        if v is None:return
        A,B,_=v;p=self.panes();out=[]
        if B is None:out=[self.part(A,p[0][2],p[0][3])]
        elif self.split():out=[self.part(A,p[0][2],p[0][3]),self.part(B,p[1][2],p[1][3])]
        elif a.mode.get()=='Overlay':t=a.alpha.get()/100;out=[cv2.addWeighted(self.part(A,p[0][2],p[0][3]),1-t,self.part(B,p[0][2],p[0][3]),t,0)]
        else:
            self.pair=[self.tk(self.part(x,p[0][2],p[0][3])) for x in (A,B)]
            self.item=self.cv.create_image(0,0,image=self.pair[self.on],anchor='nw');self.job=self.win.after(600,self.blink);return
        self.img=[self.tk(x) for x in out]
        for (x,y,_,_),im in zip(p,self.img):self.cv.create_image(x,y,image=im,anchor='nw')
    def tk(self,im):return ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(im,cv2.COLOR_BGR2RGB)),master=self.win)
    def blink(self):
        self.on=not self.on
        try:self.cv.itemconfigure(self.item,image=self.pair[self.on]);self.job=self.win.after(600,self.blink)
        except tk.TclError:self.job=None
