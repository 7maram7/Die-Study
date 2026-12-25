"""The recent-studies list of the start window, drawn as cards: coin pictures, name, folder, size and when last opened."""
from pathlib import Path
import hashlib,json,time,datetime
import tkinter as tk
import cv2,numpy as np
from PIL import Image,ImageTk,ImageOps,ImageFilter
from .bigview import wheel

def _file(state,path):return Path(state)/'Cards'/hashlib.sha256(str(path).encode()).hexdigest()[:16]

def make_card(state,path,result,crop):
    """Keep a small picture (obverse and reverse of one good coin) and the size of a study for the start window.
    crop(coin index, side) gives the picture of one side. Reads the study only."""
    f=_file(state,path);f.parent.mkdir(parents=True,exist_ok=True);coins=result['coins'];sides=result['sides']
    n=sum(1 for c in coins if c.get('source') and not c.get('removed') and not c.get('same_coin_as'))
    f.with_suffix('.json').write_text(json.dumps(dict(coins=n,obv=len(set(sides.get('obv',{}).get('labels',[]))),rev=len(set(sides.get('rev',{}).get('labels',[]))))))
    if not any(d['coins'] for d in sides.values()):return
    first=sides.get('obv') or next(iter(sides.values()));S=np.asarray(first['scores']);best=set(first.get('best',[]))
    # the ★ coins first, then the coins that match others most (sharp, well-preserved photos)
    order=sorted(range(len(first['coins'])),key=lambda k:(coins[first['coins'][k]]['id'] not in best,-float(np.sort(S[k])[-5:].sum())))
    for k in order[:8]:
        i=first['coins'][k];ims=[]
        try:ims=[cv2.resize(crop(i,s),(96,96),interpolation=cv2.INTER_AREA) for s in ('obv','rev') if s in coins[i].get('source',{})]
        except Exception:continue
        if len(ims)==len(sides):cv2.imwrite(str(f.with_suffix('.png')),np.hstack(ims));return

def card(state,path):
    f=_file(state,path)
    try:info=json.loads(f.with_suffix('.json').read_text())
    except (OSError,ValueError):info={}
    p=f.with_suffix('.png');return info,(p if p.exists() else None)

def when(t):
    """'2026-12-21 18:10' -> 'Yesterday, 6:10 PM'"""
    try:d=datetime.datetime.strptime(t,'%Y-%m-%d %H:%M')
    except (TypeError,ValueError):return ''
    n=(datetime.date.today()-d.date()).days;h=d.strftime('%I:%M %p').lstrip('0')
    return f'Today, {h}' if n==0 else f'Yesterday, {h}' if n==1 else d.strftime('%A') if 1<n<7 else d.strftime('%b ')+str(d.day)+('' if d.year==datetime.date.today().year else f', {d.year}')

class Cards(tk.Canvas):
    H=68
    def __init__(self,parent,items,state,C,open_,width=640,rows=7):
        super().__init__(parent,width=width,height=self.H*min(rows,len(items)),bg=C['BG'],highlightthickness=0,yscrollincrement=1,takefocus=1)
        self.items=items;self.C=C;self.w=width;self.sel=0;self.imgs=[];self.open=open_;self.data=[card(state,x['path']) for x in items]
        for i,(_,p) in enumerate(self.data):
            try:
                im=Image.open(p).convert('RGB');white=ImageOps.invert(im.convert('L')).point(lambda v:min(255,v*12)).filter(ImageFilter.MaxFilter(5))
                im.putalpha(white);k=46/im.height;self.imgs.append(ImageTk.PhotoImage(im.resize((int(im.width*k),46),Image.LANCZOS)))      # white around the coins see-through
            except Exception:self.imgs.append(None)
        self.configure(scrollregion=(0,0,width,self.H*len(items)));self.draw()
        self.bind('<Button-1>',lambda e:self.pick(self.at(e)));self.bind('<Double-Button-1>',lambda e:self.open())
        self.bind('<Up>',lambda e:self.pick(self.sel-1));self.bind('<Down>',lambda e:self.pick(self.sel+1));self.bind('<Return>',lambda e:self.open())
        if len(items)>rows:wheel(self,lambda px:self.yview_scroll(int(round(px)),'units'))
    def at(self,e):return int(self.canvasy(e.y)//self.H)
    def pick(self,i):
        self.focus_set();self.sel=max(0,min(len(self.items)-1,i));self.draw();h=self.H*len(self.items);v=self.winfo_height()
        top=self.canvasy(0)
        if self.sel*self.H<top:self.yview_moveto(self.sel*self.H/h)
        elif (self.sel+1)*self.H>top+v:self.yview_moveto(((self.sel+1)*self.H-v)/h)
    def draw(self):
        C=self.C;self.delete('all')
        for i,x in enumerate(self.items):
            y=i*self.H;on=i==self.sel;P=Path(x['path']);info,_=self.data[i]
            if on:self.create_rectangle(0,y,self.w,y+self.H-1,fill=C['SEL'],outline='')
            if self.imgs[i]:self.create_image(12+50,y+self.H/2,image=self.imgs[i])
            # the folder of the photos, without its number: "Mint 1  ›  Drachms"
            own=P.parent if P.name=='Die Study' else P;num=lambda s:s.split('. ',1)[1] if s.split('. ',1)[0].isdigit() and '. ' in s else s
            name=x['name'] if x['name'] not in ('Die Study','') else num(own.name)
            t=self.create_text(126,y+13,anchor='nw',text=name,font=C['F_HEAD'],fill=C['TEXT'])
            self.create_text(126,self.bbox(t)[3]+3,anchor='nw',text=f'{num(own.parent.name)}  ›  {num(own.name)}',font=C['F_SMALL'],fill=C['MUTED'])
            self.create_text(self.w-14,y+15,anchor='ne',text=when(x.get('opened')),font=C['F_SMALL'],fill=C['MUTED'])
            if info:self.create_text(self.w-14,self.bbox(t)[3]+3,anchor='ne',text=f"{info['coins']:,} coins  ·  {info['obv']} obv  ·  {info['rev']} rev dies",font=C['F_SMALL'],fill=C['MUTED'])
            if i:self.create_line(126,y,self.w,y,fill=C['LINE'])
