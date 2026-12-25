"""Coin pictures for lists and charts, cut out of the photos by a background thread, those in view first.
Tk pictures are only made and freed in the main thread; the thread hands over plain pictures through the window's queue."""
import threading
from PIL import Image,ImageTk
from . import network,study

class Faces:
    def __init__(self,app,ready,size=200):
        """ready(keys): called in the window's thread when pictures have come in. size: how large they are kept."""
        self.app=app;self.ready=ready;self.size=size;self.have={};self.tk={};self.todo=[];self.lock=threading.Lock();self.on=False;self.alive=True
    def key(self,result,side,i):
        c=result['coins'][i];return side,c['id'],bool(c.get('swapped')),str(c.get('source',{}).get(side)),i
    def get(self,key,px,bg):
        """The Tk picture, px wide, or None while it is not read yet (or cannot be read)."""
        f=self.have.get(key)
        if f is None:return None
        if (key,px,bg) not in self.tk:
            if len(self.tk)>900:self.tk.clear()
            im=Image.new('RGBA',(px,px),bg);im.alpha_composite(f.resize((px,px),Image.LANCZOS));self.tk[key,px,bg]=ImageTk.PhotoImage(im.convert('RGB'),master=self.app.root)
        return self.tk[key,px,bg]
    def want(self,result,keys):
        """The pictures needed now, the most urgent first; what was asked for before is dropped."""
        with self.lock:
            self.todo=[(result,k) for k in dict.fromkeys(keys) if k not in self.have]
            if self.todo and not self.on and self.alive:self.on=True;threading.Thread(target=self.read,daemon=True).start()
    def read(self):
        while True:
            with self.lock:
                if not self.todo or not self.alive:self.on=False;return
                r,k=self.todo.pop(0)
            try:f=network.face(*study.crop(r,k[4],k[0]),self.size)
            except Exception:f=False                   # moved in Finder, or damaged: its place stays empty
            self.app.q.put(('call',lambda k=k,f=f:self.put(k,f)))
    def put(self,k,f):
        if not self.alive:return
        if len(self.have)>700:                          # about 100 MB: start again with what is in view
            self.have.clear();self.tk.clear()
        self.have[k]=f or None
        if f:self.ready([k])
    def close(self):self.alive=False;self.todo=[];self.have={};self.tk={}
