"""Buttons in the style of the rest of the window: a coloured button for the main answers, and a blue text link for the rest.
Both take configure(text=, state=, default=) and cget() like a ttk button. default='active' marks the answer given before."""
import sys
import tkinter as tk
from tkinter import font as tkfont
from PIL import Image,ImageDraw,ImageTk

# Tk's own 'hand2' is a 1980s black-and-white bitmap; on a Mac use the system's pointing hand
HAND='pointinghand' if sys.platform=='darwin' else 'hand2'
SPLIT='resizeleftright' if sys.platform=='darwin' else 'sb_h_double_arrow'
GRAB='openhand' if sys.platform=='darwin' else 'fleur'
GREEN,RED,ORANGE,GREY='#1e7e34','#b3261e','#b34700','#6e6e73'
def rgb(w,c):return tuple(v//257 for v in w.winfo_rgb(c))
def mix(a,b,t):return tuple(int(x+(y-x)*t) for x,y in zip(a,b))

class BigButton(tk.Canvas):
    def __init__(self,parent,text,command,color=GREY,font=None,bg='white',height=36,width=140):
        super().__init__(parent,height=height,width=width,bg=bg,highlightthickness=0,bd=0,cursor=HAND)
        self.o=dict(text=text,state='normal',default='normal');self.command=command;self.color=color;self.font=font;self.down=False
        self.bind('<Configure>',lambda e:self.draw());self.bind('<ButtonPress-1>',lambda e:self.push(True))
        self.bind('<ButtonRelease-1>',self.up)
    def configure(self,cnf=None,**k):
        mine={x:k.pop(x) for x in list(k) if x in ('text','state','default')} if k else {}
        if k or cnf or not mine:return super().configure(cnf,**k)
        if any(self.o[x]!=v for x,v in mine.items()):self.o.update(mine);super().configure(cursor=HAND if self.o['state']=='normal' else '');self.draw()
    config=configure
    def cget(self,k):return self.o[k] if k in ('text','state','default') else super().cget(k)
    def push(self,on):
        if self.o['state']=='normal':self.down=on;self.draw()
    def up(self,e):
        was=self.down;self.push(False)
        if was and 0<=e.x<=self.winfo_width() and 0<=e.y<=self.winfo_height():self.command()
    def invoke(self):
        if self.o['state']=='normal':self.command()
    def draw(self):
        W,H=self.winfo_width(),self.winfo_height()
        if W<10:return
        S=3;bg=rgb(self,self['bg']);c=rgb(self,self.color);off=self.o['state']!='normal';given=self.o['default']=='active'
        fill=mix(bg,(120,120,128),.16) if off else mix(c,(0,0,0),.22) if self.down else c
        im=Image.new('RGB',(W*S,H*S),bg);d=ImageDraw.Draw(im)
        if given and not off:       # the answer given before: a ring around the button
            d.rounded_rectangle((0,0,W*S-1,H*S-1),radius=10*S,fill=c);d.rounded_rectangle((2*S,2*S,(W-2)*S-1,(H-2)*S-1),radius=8*S,fill=bg)
        q=4 if given and not off else 0;d.rounded_rectangle((q*S,q*S,(W-q)*S-1,(H-q)*S-1),radius=(8-q/2)*S,fill=fill)
        self.img=ImageTk.PhotoImage(im.resize((W,H),Image.LANCZOS),master=self);self.delete('all');self.create_image(0,0,image=self.img,anchor='nw')
        self.create_text(W/2,H/2,text=self.o['text'],fill='#9a9aa0' if off else 'white',font=self.font)

class RoundCard(tk.Canvas):
    """A panel with rounded corners and a thin line around it. Put things in .inner; it grows with them (or has a fixed height)."""
    def __init__(self,parent,width,line,fill='white',bg='white',radius=12,height=None):
        super().__init__(parent,width=width,height=height or 40,bg=bg,highlightthickness=0,bd=0);self.o=(line,fill,radius);self.w=width;self.fixed=height
        self.inner=tk.Frame(self,bg=fill);self.item=self.create_window(radius/2,radius/2,window=self.inner,anchor='nw',width=width-radius,**(dict(height=height-radius) if height else {}))
        self.inner.bind('<Configure>',lambda e:self.fit(height or e.height+radius));self.fit(height or 40)
    def fit(self,h):
        if getattr(self,'h',None)==h:return
        self.h=h;super().configure(height=h);line,fill,r=self.o;a,b,c,d=1,1,self.w-2,h-2;self.delete('edge')
        p=(a+r,b,a+r,b,c-r,b,c-r,b,c,b,c,b+r,c,b+r,c,d-r,c,d-r,c,d,c-r,d,c-r,d,a+r,d,a+r,d,a,d,a,d-r,a,d-r,a,b+r,a,b+r,a,b)
        self.tag_lower(self.create_polygon(p,smooth=True,fill=fill,outline=line,tags='edge'))

class Link(tk.Label):
    def __init__(self,parent,text,command,color='#0a5bd3',font=None,bg='white'):
        super().__init__(parent,text=text,bg=bg,fg=color,font=font,cursor=HAND);self.color=color;self.command=command;self.o=dict(state='normal',default='normal');self.f=font
        self.bind('<Button-1>',lambda e:self.invoke())
    def configure(self,cnf=None,**k):
        mine={x:k.pop(x) for x in list(k) if x in ('state','default')} if k else {}
        if mine:
            self.o.update(mine);on=self.o['state']=='normal'
            k.update(fg=self.color if on else '#b4b4ba',cursor=HAND if on else '')
            if self.f:k['font']=tuple(self.f[:2])+(('bold',) if self.o['default']=='active' else ())
        return super().configure(cnf,**k)
    config=configure
    def cget(self,k):return self.o[k] if k in ('state','default') else super().cget(k)
    def invoke(self):
        if self.o['state']=='normal':self.command()
