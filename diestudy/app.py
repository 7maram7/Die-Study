"""Die Study — run an automatic die study on a folder of coin photos, review it, export folders."""
from pathlib import Path
import copy,json,os,re,queue,threading,time,subprocess,traceback,math
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
import numpy as np,cv2
from PIL import Image,ImageTk,ImageDraw,ImageFilter
from . import study,review,export,match,align,features,linkchart,states,orderview,seqview,bigview,startview,linksview,stageview,stages,widgets,newview,naming,recutview,faces,anchors,credits
from .widgets import BigButton,Link,GREEN,RED
from .bigview import wheel
from .images import read as images_read

APP='Die Study'
STATE=Path(os.environ.get('DIESTUDY_STATE',Path.home()/'Library/Application Support'/APP))   # tests use their own
STATE.mkdir(parents=True,exist_ok=True)
LAYOUTS=[('Automatic','Auto'),('Both sides in one photo: obverse left, reverse right','Pairs'),('Obverse photos only','Obverse only'),('Reverse photos only','Reverse only')]
SIDE_NAME={'obv':'Obverse','rev':'Reverse'}
BG='#ffffff';MUTED='#6b7580';TEXT='#1f2a36';ACCENT='#0a84ff';WARN='#b25e00'
UI='Helvetica Neue'          # replaced by the macOS system font (SF) once Tk is running, see system_fonts()
SIDE='#f5f5f7';LINE='#e5e5ea';SEL='#dce8fb'
F_TITLE=(UI,20,'bold');F_DIE=(UI,17,'bold');F_SECTION=(UI,11,'bold');F_HEAD=(UI,13,'bold');F_BODY=(UI,13);F_SMALL=(UI,11);F_TILE=(UI,11);F_TILE2=(UI,10)
def system_fonts():
    """Use the Mac's own interface font (San Francisco), as Apple's apps do."""
    global UI,F_TITLE,F_DIE,F_SECTION,F_HEAD,F_BODY,F_SMALL,F_TILE,F_TILE2
    from tkinter import font as tkfont
    try:f=tkfont.nametofont('TkDefaultFont').actual();UI=f['family'];base=f['size']
    except Exception:return
    # Tk's default size is what the Mac uses for 13-point interface text; scale everything from it
    k=lambda pt:max(7,round(base*pt/13))
    F_TITLE=(UI,k(20),'bold');F_DIE=(UI,k(17),'bold');F_SECTION=(UI,k(11),'bold');F_HEAD=(UI,k(13),'bold');F_BODY=(UI,k(13));F_SMALL=(UI,k(11));F_TILE=(UI,k(11));F_TILE2=(UI,k(10))

def settings():
    try:return json.loads((STATE/'settings.json').read_text())
    except (OSError,ValueError):return {}
def save_settings(**kw):
    s=settings();s.update(kw);(STATE/'settings.json').write_text(json.dumps(s,indent=1))
def recent_studies():
    """Saved studies opened lately, newest first (only those still on disk)."""
    s=settings();rec=list(s.get('recent',[]))
    if s.get('last_study') and not any(x['path']==s['last_study'] for x in rec):rec.append(dict(path=s['last_study'],name=Path(s['last_study']).name,opened=''))
    return [x for x in rec if (Path(x['path'])/'study.json').exists()]
def log_error():
    with (STATE/'errors.log').open('a') as f:f.write(time.strftime('%Y-%m-%d %H:%M:%S ')+traceback.format_exc()+'\n')

def photo(img,size):
    """BGR numpy -> Tk image fitted in size x size (or a (width, height) box)."""
    bw,bh=size if isinstance(size,tuple) else (size,size)
    h,w=img.shape[:2];k=min(bw/w,bh/h)
    im=cv2.resize(img,(max(1,int(w*k)),max(1,int(h*k))),interpolation=cv2.INTER_AREA)
    return ImageTk.PhotoImage(Image.fromarray(cv2.cvtColor(im,cv2.COLOR_BGR2RGB)))

TIPS={
 'Study':'Open or start a study, add coins, same specimens, export.',
 'Undo':'Take back the last step (⌘Z). Press again for the step before it.',
 'Actions':'What to do with the coin you clicked (or all the coins you ⌘-clicked), and with the whole die. A right-click on a coin opens the same menu.',
 'Larger view':'Show the two coins in a big window, with zoom.',
 'Side by side':'Show the two coins next to each other.','Overlay':'Lay one coin over the other; use the slider to fade between them.',
 'Blink':'Switch between the two coins, so differences jump out.',
 '✓ Same die':'These two coins were struck by the same die. If they are in different dies, the dies are joined.',
 '✗ Different dies':'These two coins come from different dies. Their die is split in two.',
 'Same specimen':'These are photos of one coin (e.g. sold twice). It is counted once. ⌘-click three or more photos to mark them all together.',
 'Same die, re-engraved…':'One die that was cut again while it was in use: letters or lines lie on each other exactly, but part of the design is new. You say which of the two came first. The dies are joined, and the coins stay apart as before and after.',
 'Not sure, ask later':'Puts this pair in To Review under Asked to check, so you can decide another day. Nothing else changes.',
 'Pause':'Pause the running study. Its progress is kept on this Mac, also when you quit Die Study: press Continue later.',
 'Choose…':'Choose a folder.','Refresh':'Redraw with the latest changes.',
 'Show in study':'Go to this pair in the main window.','Not the same specimen':'Undo: treat these as two separate coins again.',
}

class Tooltip:
    """A small note that appears when the mouse rests on a control."""
    def __init__(self,widget,text):
        self.w=widget;self.text=text;self.job=None;self.tip=None
        widget.bind('<Enter>',self.enter,add='+');widget.bind('<Leave>',self.leave,add='+');widget.bind('<ButtonPress>',self.leave,add='+')
    def enter(self,e=None):self.job=self.w.after(600,self.show)
    def leave(self,e=None):
        if self.job:self.w.after_cancel(self.job);self.job=None
        if self.tip:self.tip.destroy();self.tip=None
    def show(self):
        self.job=None
        if self.tip or not self.w.winfo_viewable():return
        x,y=getattr(self,'at',None) or (self.w.winfo_rootx()+10,self.w.winfo_rooty()+self.w.winfo_height()+6)
        self.tip=t=tk.Toplevel(self.w)
        try:t.tk.call('::tk::unsupported::MacWindowStyle','style',t._w,'help','noActivates')   # native macOS tag: rounded, soft shadow
        except tk.TclError:t.wm_overrideredirect(True)
        t.wm_geometry(f'+{x}+{y}')
        try:text=TIPS.get(str(self.w.cget('text')),self.text)
        except tk.TclError:text=self.text
        t.configure(bg='#fbfbfd')
        tk.Label(t,text=text,bg='#fbfbfd',fg=TEXT,font=F_SMALL,wraplength=260,justify='left',bd=0,highlightthickness=0,padx=9,pady=6).pack()

def add_tips(widget):
    """Attach a tooltip to every button, menu button and choice whose label is in TIPS."""
    for w in widget.winfo_children():
        try:
            if isinstance(w,(ttk.Button,ttk.Menubutton,ttk.Radiobutton)) and not getattr(w,'_tip',None):
                t=TIPS.get(str(w.cget('text')))
                if t:w._tip=Tooltip(w,t)
        except tk.TclError:pass
        add_tips(w)

def rounded(c,x0,y0,x1,y1,r,**kw):
    """Rounded rectangle on a Tk canvas (smoothed polygon)."""
    pts=[x0+r,y0,x1-r,y0,x1,y0,x1,y0+r,x1,y1-r,x1,y1,x1-r,y1,x0+r,y1,x0,y1,x0,y1-r,x0,y0+r,x0,y0]
    return c.create_polygon(pts,smooth=True,**kw)

class Segmented(tk.Canvas):
    """macOS-style segmented control: rounded grey track, the chosen option on a white raised pill."""
    def __init__(self,parent,options,variable,command,bg,height=30):
        super().__init__(parent,height=height,bg=bg,highlightthickness=0,bd=0)
        self.options=options;self.var=variable;self.command=command;self.h=height
        self.bind('<Configure>',lambda e:self.draw());self.bind('<Button-1>',self.click)
    def click(self,e):
        X=self.edges(max(10,self.winfo_width()));k=max(0,sum(e.x>=x for x in X[1:-1]))
        value=self.options[k][1]
        if value!=self.var.get():self.var.set(value);self.draw();self.command()
    def edges(self,w,pad=2):
        """Where the parts begin and end: equal, or as wide as their names when a name would touch the edge."""
        from tkinter import font as tkfont
        m=tkfont.Font(font=(F_BODY[0],F_BODY[1],'bold')).measure;n=len(self.options);need=[m(t) for t,_ in self.options];seg=(w-2*pad)/n
        W=[seg]*n if max(need)+16<=seg else [x+max(0,w-2*pad-sum(need))/n for x in need]
        return [pad+sum(W[:k]) for k in range(n+1)]
    def draw(self):
        """Shapes drawn smooth with PIL (4x supersampled, like Apple's anti-aliased controls), text by Tk."""
        from PIL import ImageDraw,ImageFilter
        self.delete('all');w=max(10,self.winfo_width());h=self.h;n=len(self.options)
        S=4;pad=2;R=8                                            # HIG: 8 pt outer radius, 2 pt inset
        im=Image.new('RGBA',(w*S,h*S),(0,0,0,0));d=ImageDraw.Draw(im)
        d.rounded_rectangle((0,0,w*S-1,h*S-1),radius=R*S,fill=(228,228,233,255))
        X=self.edges(w,pad)
        k=[v for _,v in self.options].index(self.var.get()) if self.var.get() in [v for _,v in self.options] else 0
        x0,x1=X[k],X[k+1];y0,y1=pad,h-pad
        sh=Image.new('RGBA',im.size,(0,0,0,0));ImageDraw.Draw(sh).rounded_rectangle((x0*S,(y0+1)*S,x1*S,(y1+1)*S),radius=(R-pad)*S,fill=(0,0,0,40))
        im=Image.alpha_composite(im,sh.filter(ImageFilter.GaussianBlur(1.5*S)))     # shadow 0 1px 3px rgba(0,0,0,.1)
        ImageDraw.Draw(im).rounded_rectangle((x0*S,y0*S,x1*S,y1*S),radius=(R-pad)*S,fill=(255,255,255,255))
        bg=Image.new('RGBA',im.size,self.winfo_rgb(self['bg']) and tuple(v//257 for v in self.winfo_rgb(self['bg']))+(255,))
        im=Image.alpha_composite(bg,im).resize((w,h),Image.LANCZOS)
        self.img=ImageTk.PhotoImage(im);self.create_image(0,0,image=self.img,anchor='nw')
        from tkinter import font as tkfont
        for j,(label,value) in enumerate(self.options):
            on=j==k;f=(F_BODY[0],F_BODY[1],'bold' if on else 'normal')
            m=tkfont.Font(font=f);asc,desc=m.metrics('ascent'),m.metrics('descent')
            base=h/2+0.36*asc          # centre the letters (cap height), not the text box
            self.create_text((X[j]+X[j+1])/2,base+desc,text=label,anchor='s',fill=TEXT if on else '#6e6e73',font=f)

class SearchBar(tk.Frame):
    """Search field in the style of the segmented controls: grey rounded track (8 pt radius), magnifier,
    borderless text; when several coins fit, '2 of 3' and ‹ › as white raised pills that darken while pressed."""
    H=30
    def __init__(self,app,parent,var,bg):
        super().__init__(parent,bg=bg,height=self.H);self.app=app;self.var=var;self.bgc=bg;self.count=None;self.down=None
        self.c=tk.Canvas(self,height=self.H,bg=bg,highlightthickness=0,bd=0);self.c.place(x=0,y=0,relwidth=1,relheight=1)
        self.entry=tk.Entry(self,textvariable=var,bd=0,highlightthickness=0,relief='flat',bg='#e4e4e9',fg=TEXT,insertbackground=TEXT,font=F_BODY)
        self.ph=tk.Label(self,text='Find a coin',bg='#e4e4e9',fg='#8e8e93',font=F_BODY);self.ph.bind('<Button-1>',lambda e:self.entry.focus_set())
        var.trace_add('write',lambda *a:self.placeholder())
        self.entry.bind('<Return>',lambda e:self.go());self.entry.bind('<KP_Enter>',lambda e:self.go())
        self.entry.bind('<Escape>',lambda e:(var.set(''),self.set_count(None)))
        self.c.bind('<ButtonPress-1>',self.press);self.c.bind('<ButtonRelease-1>',self.release)
        self.bind('<Configure>',lambda e:self.draw())
    def placeholder(self):
        if self.var.get():self.ph.place_forget()
        else:self.ph.place(x=30,y=self.H/2,anchor='w')
    def go(self):
        a=self.app
        if a.find_var.get().strip() and getattr(a,'find_hits',None) and getattr(a,'find_q',None)==a.find_var.get():a.find_step(1)
        else:a.find_q=a.find_var.get();a.find_coin()
        return 'break'
    def set_count(self,c):self.count=c;self.draw()
    def buttons(self,w):
        """(name, x0, x1) of the pills on the right."""
        out=[];x=w
        if self.count:out.append(('next',x-26,x));x-=28;out.append(('prev',x-26,x));x-=30
        self.text_right=x;return out
    def draw(self):
        c=self.c;c.delete('all');w=max(60,self.winfo_width());h=self.H;S=4
        bs=self.buttons(w);fx=self.text_right+(0 if self.count else 6)
        im=Image.new('RGBA',(w*S,h*S),(0,0,0,0));d=ImageDraw.Draw(im)
        d.rounded_rectangle((0,0,(fx-6)*S-1,h*S-1),radius=8*S,fill=(228,228,233,255))
        # magnifier
        cx,cy,r=15,h/2-1,5;d.ellipse(((cx-r)*S,(cy-r)*S,(cx+r)*S,(cy+r)*S),outline=(110,110,115,255),width=int(1.6*S))
        d.line(((cx+r*.7)*S,(cy+r*.7)*S,(cx+r*1.6)*S,(cy+r*1.6)*S),fill=(110,110,115,255),width=int(1.8*S))
        for name,x0,x1 in bs:
            on=self.down==name
            d.rounded_rectangle((x0*S,0,x1*S-1,h*S-1),radius=8*S,fill=(228,228,233,255))
            sh=Image.new('RGBA',im.size,(0,0,0,0));ImageDraw.Draw(sh).rounded_rectangle(((x0+2)*S,3*S,(x1-2)*S,(h-1)*S),radius=6*S,fill=(0,0,0,40))
            im=Image.alpha_composite(im,sh.filter(ImageFilter.GaussianBlur(1.5*S)));d=ImageDraw.Draw(im)
            d.rounded_rectangle(((x0+2)*S,2*S,(x1-2)*S,(h-2)*S),radius=6*S,fill=(210,210,216,255) if on else (255,255,255,255))
        bgc=tuple(v//257 for v in self.winfo_rgb(self.bgc))+(255,)
        im=Image.alpha_composite(Image.new('RGBA',im.size,bgc),im).resize((w,h),Image.LANCZOS)
        self.img=ImageTk.PhotoImage(im);c.create_image(0,0,image=self.img,anchor='nw')
        for name,x0,x1 in bs:
            t={'next':'›','prev':'‹'}[name]
            c.create_text((x0+x1)/2,h/2,text=t,fill=TEXT,font=(F_BODY[0],F_BODY[1]+3))
        if self.count:c.create_text(fx-12,h/2,text=f'{self.count[0]} of {self.count[1]}',anchor='e',fill='#6e6e73',font=F_SMALL)
        right=fx-(62 if self.count else 10)
        self.entry.place(x=28,y=h/2,anchor='w',width=max(30,right-28),height=h-10);self.placeholder()
    def hit(self,x):
        for name,x0,x1 in self.buttons(max(60,self.winfo_width())):
            if x0<=x<=x1:return name
    def press(self,e):
        n=self.hit(e.x)
        if n:self.down=n;self.draw()
        else:self.entry.focus_set()
    def release(self,e):
        n=self.down;self.down=None;self.draw()
        if n and self.hit(e.x)==n:
            self.app.find_step(1 if n=='next' else -1)

class CoinBox:
    """One of the two coins being compared: shows its name; click it to type a number or part of a file name instead."""
    def __init__(self,app,parent,n,var):
        self.app=app;self.n=n;self.var=var;self.ids=[]
        f=self.f=tk.Frame(parent,bg=BG,highlightthickness=1,highlightbackground='#c9c9cf',highlightcolor=ACCENT)
        self.cap=tk.Label(f,text=('First','Second')[n],bg=BG,fg=MUTED,font=F_SMALL,width=7,anchor='w');self.cap.pack(side='left',padx=(8,0),pady=6)
        self.lab=tk.Label(f,bg=BG,fg=TEXT,font=F_HEAD,anchor='w',justify='left',wraplength=310,cursor='xterm');self.lab.pack(side='left',fill='x',expand=True,pady=6)
        self.text=tk.StringVar();self.entry=tk.Entry(f,textvariable=self.text,bd=0,highlightthickness=0,relief='flat',bg=BG,fg=TEXT,insertbackground=TEXT,font=F_BODY)
        self.list=None;self.show()
        for w in (f,self.cap,self.lab):w.bind('<Button-1>',lambda e:self.edit())
        self.text.trace_add('write',lambda *a:self.fill());e=self.entry
        for k in ('<Return>','<KP_Enter>'):e.bind(k,lambda e:self.choose())
        e.bind('<Escape>',lambda e:self.close());e.bind('<Down>',lambda e:self.move(1));e.bind('<Up>',lambda e:self.move(-1));e.bind('<Tab>',lambda e:self.choose())
        e.bind('<FocusOut>',lambda e:app.root.after(180,self.lost))
        Tooltip(self.lab,'Click to type a coin number, or part of a file name.')
    def show(self):
        t=self.var.get();self.lab.configure(text=t or 'Click a coin, or type its number here',font=F_HEAD if t else F_BODY,fg=TEXT if t else '#8e8e93')
    def edit(self):
        if not self.app.result:return
        for b in self.app.boxes:
            if b is not self:b.close()
        self.lab.pack_forget();self.entry.pack(side='left',fill='x',expand=True,pady=6,padx=(0,8));self.f.configure(highlightbackground=ACCENT);self.text.set('');self.entry.focus_set()
    def close(self):
        if self.list:self.list.destroy();self.list=None
        self.ids=[]
        if self.entry.winfo_manager():self.entry.pack_forget();self.lab.pack(side='left',fill='x',expand=True,pady=6);self.f.configure(highlightbackground='#c9c9cf');self.app.root.focus_set()
        return 'break'
    def lost(self):
        try:
            if self.entry.winfo_manager() and self.app.root.focus_get() not in (self.entry,self.list):self.close()
        except (tk.TclError,KeyError):pass
    def fill(self):
        """The coins that fit what is typed, in a list under the box."""
        q=self.text.get().strip();coins=self.app.result['coins'] if self.app.result else [];self.ids=self.app.coin_matches(q)[:200]
        if not q or not self.entry.winfo_manager():
            if self.list:self.list.destroy();self.list=None
            return
        if self.list is None:
            l=self.list=tk.Listbox(self.app.right,font=F_BODY,activestyle='none',selectbackground=ACCENT,selectforeground='white',highlightthickness=1,highlightbackground=ACCENT,relief='flat',exportselection=False,takefocus=0)
            l.place(in_=self.f,relx=0,rely=1,relwidth=1,y=2);l.lift();l.bind('<ButtonRelease-1>',lambda e:self.choose())
        l=self.list;l.delete(0,'end')
        for i in self.ids:
            c=coins[i];l.insert('end','  '+c['id']+''.join(f'  ·  {naming.tag(a,c[b])}' for a,b in (('obv','obverse'),('rev','reverse')) if c.get(b)))
        if self.ids:l.selection_set(0)
        else:l.insert('end','  No coin with that number or name')
        l.configure(height=min(8,max(1,len(self.ids))))
    def move(self,n):
        if self.list and self.ids:k=min(len(self.ids)-1,max(0,(self.list.curselection() or (0,))[0]+n));self.list.selection_clear(0,'end');self.list.selection_set(k);self.list.see(k)
        return 'break'
    def choose(self):
        k=self.list.curselection() if self.list else ();i=self.ids[k[0]] if self.ids and k else None
        if i is None:
            if not self.text.get().strip():self.close()
            return 'break'
        self.close();self.app.set_coin(self.n,i)
        o=self.app.boxes[1-self.n]
        if not o.var.get():o.edit()
        return 'break'

def no_photo():
    """Shown in the place of a coin whose photo cannot be read just now."""
    from PIL import Image,ImageDraw
    from . import network
    im=Image.new('RGB',(800,800),'white');d=ImageDraw.Draw(im);d.ellipse((40,40,760,760),outline=(205,212,216),width=4);d.text((400,400),'Photo not found',font=network._font(44),fill=(130,140,146),anchor='mm');return np.array(im)

class App:
    def __init__(self,root):
        self.root=root;self.q=queue.Queue();self.thumb_cv=threading.Condition();self.thumb_jobs=[];self.tile_y={}
        self.pair_jobs=queue.Queue();threading.Thread(target=self.pair_loop,daemon=True).start()
        for _ in range(3):threading.Thread(target=self.thumb_loop,daemon=True).start()
        self.cancel=threading.Event();self.result=None;self.out=None
        self.side=tk.StringVar(value='rev');self.mode=tk.StringVar(value='Overlay');self.alpha=tk.DoubleVar(value=50)
        self.crops={};self.thumbs={};self.fits={};self.selected=[];self.pin=None;self.multi=False;self.auto_first=True;self.undos=[];self.redos=[];self.view_pair=None;self.big=None;self.seen=None;self.current=None;self.blink=None;self.pair=None;self.align_id=0
        root.title(APP);root.geometry('1440x880');root.minsize(1200,720);root.configure(bg=BG)
        system_fonts()
        style=ttk.Style();style.configure('.',background=BG,font=F_BODY);
        # Buttons keep macOS's own button font and size, so text sits properly inside the native button shape
        for w in ('TButton','TMenubutton','TRadiobutton','TCheckbutton','TCombobox','TEntry'):style.configure(w,font='TkDefaultFont')
        style.configure('Side.TFrame',background=SIDE);style.configure('Side.TLabel',background=SIDE,foreground=MUTED,font=F_SECTION)
        style.configure('Side.TRadiobutton',background=SIDE,font=F_BODY);style.configure('Side.TButton',background=SIDE)
        style.configure('Side.Treeview',background=SIDE,fieldbackground=SIDE,borderwidth=0,rowheight=26,font=F_BODY)
        style.map('Side.Treeview',background=[('selected',SEL)],foreground=[('selected',TEXT)])
        style.configure('Caps.TLabel',font=F_SECTION,foreground=MUTED);style.configure('Treeview',rowheight=26,font=F_BODY)
        style.configure('TLabel',background=BG,foreground=TEXT)
        style.configure('Title.TLabel',font=F_TITLE,foreground=TEXT);style.configure('Sub.TLabel',font=F_SMALL,foreground=MUTED)
        style.configure('Section.TLabel',font=F_SECTION,foreground=MUTED);style.configure('Die.TLabel',font=F_DIE,foreground=TEXT)
        style.configure('Muted.TLabel',font=F_SMALL,foreground=MUTED);style.configure('Card.TLabelframe',background=BG)
        style.configure('Card.TLabelframe.Label',font=F_SECTION,foreground=TEXT,background=BG)
        top=ttk.Frame(root);top.pack(fill='x',padx=20,pady=(10,10))
        tt=ttk.Frame(top);tt.pack(side='left')
        self.name_title=tk.StringVar(value=APP);ttk.Label(tt,textvariable=self.name_title,style='Title.TLabel').pack(anchor='w')
        self.subtitle=tk.StringVar(value='');ttk.Label(tt,textvariable=self.subtitle,style='Sub.TLabel').pack(anchor='w')
        bar=ttk.Frame(top);bar.pack(side='right',anchor='n',pady=(4,0))
        # one step back | everything about the study as a whole, in one menu
        self.undo_btn=ttk.Button(bar,text='Undo',command=self.undo_last,state='disabled');self.undo_btn.pack(side='left')
        ttk.Frame(bar,width=6).pack(side='left')
        mb=ttk.Menubutton(bar,text='Study');m=self.study_menu=tk.Menu(mb,tearoff=0);mb['menu']=m;mb.pack(side='left')
        m.add_command(label='New study',command=self.show_setup);m.add_command(label='Open…',command=self.open_study);m.add_separator()
        self.study_items=[('Add coins…',self.add_coins_dialog),('Same specimens',self.show_same),('Export folders…',self.export)]
        for x in self.study_items:
            if x:m.add_command(label=x[0],command=x[1],state='disabled')
            else:m.add_separator()
        m.add_separator();m.add_cascade(label='Die names',menu=self.names_menu(m))
        m.add_separator();m.add_command(label='Instructions',command=lambda:credits.instructions(self));m.add_command(label='Credits',command=lambda:credits.show(self,self.colors()))
        tk.Frame(root,height=1,bg=LINE).pack(fill='x')
        self.body=ttk.Frame(root);self.body.pack(fill='both',expand=True)
        tk.Frame(root,height=1,bg=LINE).pack(fill='x')
        foot=ttk.Frame(root);foot.pack(fill='x',padx=20,pady=(6,10))
        self.status=tk.StringVar(value='')
        ttk.Label(foot,textvariable=self.status,style='Muted.TLabel').pack(side='left')
        self.bar=ttk.Progressbar(foot,length=200,mode='determinate')          # shown only while something runs (show_bar)
        self.clock=tk.StringVar(value='');ttk.Label(foot,textvariable=self.clock,style='Muted.TLabel').pack(side='left',expand=True)
        self.build_setup();self.build_review();self.show_setup();add_tips(root)
        root.after(100,self.poll);root.after(4000,self.watch_photos);root.report_callback_exception=lambda *a:(log_error(),self.status.set('Something went wrong; details are in errors.log.'))
        root.after(300,self.start_window)          # ask: new study or one of the recent ones (never opens one by itself)

    def names_menu(self,m):
        """Study menu > Die names: the letters in front of the die numbers, for every study, chart and export."""
        n=settings().get('die_names');naming.use(*(n if isinstance(n,list) and len(n)==2 else naming.CHOICES[0]))
        x=self.name_sub=tk.Menu(m,tearoff=0);self.name_kind=tk.StringVar();self.name_items()
        return x
    def name_items(self):
        x=self.name_sub;x.delete(0,'end');now=(naming.NAMES['obv'],naming.NAMES['rev']);self.name_kind.set('|'.join(now));own=[] if now in naming.CHOICES else [now]
        for o,r in naming.CHOICES+own:x.add_radiobutton(label=f'{o}12 / {r}5'+('   (anvil, punch)' if (o,r)==('A','P') else ''),variable=self.name_kind,value=f'{o}|{r}',command=lambda o=o,r=r:self.set_names(o,r))
        x.add_separator();x.add_command(label='Your own…',command=self.own_names)
    def set_names(self,o,r):
        if not naming.use(o,r):return False
        save_settings(die_names=[naming.NAMES['obv'],naming.NAMES['rev']]);self.name_items()
        if self.result:
            if self.links:self.links.close();self.links=None
            if not self.on_setup():self.switch_view()
            if self.view.get()=='dies' and self.current is not None and not self.on_setup():self.show_die(self.current)
        self.status.set(f"Dies are now named {naming.tag('obv',12)} and {naming.tag('rev',5)}, in every study and export.");return True
    def own_names(self):
        w=self.own_win=tk.Toplevel(self.root);w.title('Die names');w.configure(bg=BG);w.transient(self.root);w.resizable(False,False);f=ttk.Frame(w,padding=22);f.pack()
        ttk.Label(f,text='What to write before the die number',font=F_HEAD).grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,12));v={}
        for k,(s,t) in enumerate((('obv','Obverse dies'),('rev','Reverse dies')),1):
            v[s]=tk.StringVar(value=naming.NAMES[s].strip());ttk.Label(f,text=t).grid(row=k,column=0,sticky='w',pady=4);e=ttk.Entry(f,textvariable=v[s],width=10);e.grid(row=k,column=1,padx=12)
            l=ttk.Label(f,foreground=MUTED,width=16);l.grid(row=k,column=2,sticky='w')
            def show(*a,s=s,l=l,n=(12,5)[k-1]):c=naming.clean(v[s].get());l.configure(text=f'{c}{n}' if c else '')
            v[s].trace_add('write',show);show()
            if k==1:e.focus_set();e.select_range(0,'end')
        no=ttk.Label(f,text='',foreground=WARN);no.grid(row=3,column=0,columnspan=3,sticky='w')
        def ok(e=None):
            if self.set_names(v['obv'].get(),v['rev'].get()):w.destroy()
            else:no.configure(text='Write something for both, and not the same (Latin letters).')
        b=ttk.Frame(f);b.grid(row=4,column=0,columnspan=3,sticky='e',pady=(12,0));ttk.Button(b,text='Cancel',command=w.destroy).pack(side='left',padx=6);ttk.Button(b,text='Use these',command=ok,default='active').pack(side='left')
        w.bind('<Return>',ok);w.bind('<Escape>',lambda e:w.destroy());w.update_idletasks();w.geometry(f'+{self.root.winfo_rootx()+(self.root.winfo_width()-w.winfo_width())//2}+{self.root.winfo_rooty()+140}')

    def pick_study(self):
        """'Open a study…' on the New study page: the list of recent studies, or a folder when there are none yet."""
        if not self.idle():return
        if recent_studies():self.start_window(True)
        else:self.open_study()
    def start_window(self,asked=False):
        """On opening: choose a recent study, a new study, or another saved study. asked: called from the New study page."""
        if self.result and not asked:return
        w=getattr(self,'start_win',None)
        if w is not None and w.winfo_exists():w.lift();return
        rec=recent_studies();w=tk.Toplevel(self.root);w.title(APP);w.configure(bg=BG);w.transient(self.root);w.resizable(False,False);self.start_win=w
        f=ttk.Frame(w,padding=22);f.pack(fill='both',expand=True)
        ttk.Label(f,text='Open a die study',style='Title.TLabel').pack(anchor='w',pady=(0,12))
        lb=None
        def go(fn):w.destroy();self.root.after(50,fn)
        def open_sel(e=None):
            if lb:p=rec[lb.sel]['path'];go(lambda:self.load_study(p))
        if rec:
            box=tk.Frame(f,bg=LINE,padx=1,pady=1);box.pack(fill='x')
            lb=startview.Cards(box,rec,STATE,dict(BG=BG,SEL=SEL,TEXT=TEXT,MUTED=MUTED,LINE=LINE,F_HEAD=F_HEAD,F_SMALL=F_SMALL),open_sel);lb.pack(side='left')
            if len(rec)>7:sb=ttk.Scrollbar(box,command=lb.yview);lb.configure(yscrollcommand=sb.set);sb.pack(side='right',fill='y')
            lb.focus_set()
        else:ttk.Label(f,text='No recent studies yet.',style='Muted.TLabel').pack(anchor='w')
        b=ttk.Frame(f);b.pack(fill='x',pady=(16,0))
        if rec:ttk.Button(b,text='Open',command=open_sel,default='active').pack(side='right')
        ttk.Button(b,text='Cancel' if asked else 'New study',command=w.destroy if asked else lambda:go(self.show_setup)).pack(side='right',padx=6)
        ttk.Button(b,text='Open another study…',command=lambda:go(self.open_study)).pack(side='left')
        w.bind('<Escape>',lambda e:w.destroy())
        w.update_idletasks();x=self.root.winfo_rootx()+(self.root.winfo_width()-w.winfo_width())//2;y=self.root.winfo_rooty()+120
        w.geometry(f'+{max(x,0)}+{max(y,0)}');w.lift();w.grab_set()

    # ---------------------------------------------------------------- setup
    def build_setup(self):
        self.new=newview.NewStudy(self,self.body,self.colors(),LAYOUTS,settings,save_settings);self.setup=self.new.f
    def default_dest(self):
        """The study is saved in a 'Die Study' folder inside the photo folder, unless another place is chosen."""
        if not getattr(self,'dest_chosen',False):
            f=self.folder.get()
            self.dest.set(str(Path(f)/'Die Study') if f else '')
    def pick_folder(self):
        last=self.folder.get() or settings().get('folder','')
        p=filedialog.askdirectory(title='Folder of coin photos',initialdir=str(Path(last).parent) if last and Path(last).parent.is_dir() else str(Path.home()))
        if p:self.dest_chosen=False;self.folder.set(p);self.name.set(newview.plain(Path(p).name));self.default_dest();self.new.look()
    def pick_dest(self):
        p=filedialog.askdirectory(title='Where to save the study',initialdir=str(Path(self.dest.get()).parent) if self.dest.get() else str(Path.home()))
        if p:self.dest_chosen=True;self.dest.set(str(Path(p)/((self.name.get().strip() or 'Die study')+' die study')))
    def show_setup(self):
        if not self.idle():return
        self.close_windows();self.review.pack_forget();self.bar.pack_forget();self.clock.set('');self.status.set('');self.setup.pack(fill='both',expand=True)
        self.new.show('run' if self.new.run else 'check' if self.folder.get() else 'choose')
        self.undo_label();self.study_menu_state()
    def setup_title(self):
        if hasattr(self,'new') and self.on_setup():self.name_title.set(self.new.run['name'] if self.new.run and self.new.page=='run' else 'New study');self.subtitle.set('')
    def leave_setup(self):
        self.setup.pack_forget();self.review.pack(fill='both',expand=True)
    def show_bar(self):
        if not self.bar.winfo_manager() and not self.on_setup():self.bar.pack(side='right')
    def hide_bar(self):
        if not getattr(self,'updating',False) and not getattr(self,'running',False):self.bar.pack_forget()
    def back_to_study(self):
        """From the New study page back to the study that was open (a new study that is running goes on)."""
        self.leave_setup();self.update_counts();self.undo_label();self.study_menu_state()
        if not getattr(self,'running',False):self.status.set('')
    def study_menu_state(self):
        for x in self.study_items:self.study_menu.entryconfigure(x[0],state='normal' if self.result and not self.on_setup() else 'disabled')
    def start(self):
        if getattr(self,'running',False):return
        folder=self.folder.get()
        if not folder or not Path(folder).is_dir():self.status.set('Choose the folder of coin photos first.');return
        name=self.name.get().strip() or Path(folder).name;dest=self.dest.get()
        layout=dict(LAYOUTS)[self.layout.get()]
        if not dest:self.status.set('Choose where to save the study first.');return
        old=Path(dest)/'study.json'
        if old.exists():
            # a study is already saved there, with every decision made in it: never replace it without asking
            if not messagebox.askyesno(APP,f'A die study is already saved in\n{dest}\n\nStarting again compares all the photos from the beginning and REPLACES that study, with every decision you made in it.\n\nTo continue the study you have, choose No and use Open…\n\nReplace it?',default='no',icon='warning'):return
            keep=STATE/'Backups';keep.mkdir(parents=True,exist_ok=True)
            import shutil
            try:
                stamp=time.strftime('%Y-%m-%d %H.%M');shutil.copy2(old,keep/f'{Path(dest).parent.name} {stamp} replaced study.json')
                sf=json.loads(old.read_text()).get('scores_file')
                if sf and (Path(dest)/sf).exists():shutil.copy2(Path(dest)/sf,keep/f'{Path(dest).parent.name} {stamp} replaced {sf}')
            except Exception:
                log_error();self.status.set('Could not keep a copy of the existing study, so nothing was started.');return
        save_settings(folder=folder)
        self.cancel=threading.Event();cancel=self.cancel
        self.start_btn.configure(state='disabled');self.stop_btn.configure(state='normal');self.bar.configure(value=0);self.status.set('')
        self.running=True;self.new.begin(folder,dest,name,layout);
        speed=dict(settings().get('speed',{}))      # how fast this Mac was in earlier studies: the first time estimate
        def work():
            with features.GPU:
                try:
                    r=study.run(folder,dest,name=name,layout=layout,progress=lambda w,i,n:None,cancel=cancel.is_set,
                                overall=lambda *a:self.q.put(('overall',)+a),speed=speed)
                    self.q.put(('done',dest))
                except study.Cancelled:self.q.put(('stopped',))
                except PermissionError as e:log_error();self.q.put(('error',f'Die Study is not allowed to use {e.filename or "that folder"}. If the study is saved there, choose another place under Saved in.'))
                except Exception as e:log_error();self.q.put(('error',str(e)))
                finally:self.q.put(('speed',speed))
        threading.Thread(target=work,daemon=True).start()
    def stop(self):
        self.cancel.set();self.stop_btn.configure(state='disabled');self.new.stopping()
    def show_overall(self,k,part,what,left,el):
        """A new study's progress: which of the three parts, what it is doing, one bar for the whole study,
        and the time left for everything (from the speed measured as it goes)."""
        if not getattr(self,'running',False):return
        self.bar.configure(value=100*el/max(1e-6,el+left));self.new.tick(k,part,what,left,el)
        if self.on_setup():return                      # the page itself shows it
        self.show_bar();self.status.set(f'Part {k+1} of 3 · {part}: {what}')
        def f(x):
            if x>=3600:m=int(round(x/300)*5);return f'{m//60} h {m%60:02d} min'
            return f'{max(1,int(round(x/60)))} min'
        e=int(el);el_txt=f'{e//3600} h {e%3600//60:02d} min' if e>=3600 else f'{e//60} min {e%60:02d} s'
        if k==0 and left<=0:self.clock.set(f'Elapsed {el_txt}');return          # still finding the photos: nothing to estimate yet
        self.clock.set(f'Elapsed {el_txt}   ·   '+('less than a minute left' if left<60 else f'about {f(left)} left')+(' (first estimate)' if el<20 else ''))
    def finished(self,out):
        """A new study is ready: open it, or ask first when you went on working in another one meanwhile."""
        if self.result is None or self.on_setup():self.load_study(out);return
        if getattr(self,'updating',False) or getattr(self,'asking',False):self.root.after(1500,lambda:self.finished(out));return
        name=Path(out).parent.name
        try:name=json.loads((Path(out)/'study.json').read_text()).get('name') or name
        except (OSError,ValueError):pass
        self.asking=True;yes=self.ask(f'The new study “{name}” is ready.',f"Open it now? {self.result['name']} is saved, and both are in the list of recent studies.",[('Open it now',True),('Later',False)]);self.asking=False
        if yes:self.load_study(out)
        else:
            rec=recent_studies();me=[x for x in rec if x['path']==str(self.out)];rest=[x for x in rec if x['path'] not in (str(out),str(self.out))]
            save_settings(recent=me+[dict(path=str(out),name=name,opened=time.strftime('%Y-%m-%d %H:%M'))]+rest[:8]);self.status.set(f'“{name}” is ready. It is in the list of recent studies when you open Die Study.')
    def poll(self):
        try:
            while True:
                m=self.q.get_nowait()
                if m[0]=='progress':
                    _,w,i,n=m;self.show_bar();self.bar.configure(value=100*i/max(1,n));self.status.set(f'{w}… {i:,} of {n:,}')
                elif m[0]=='overall':self.show_overall(*m[1:])
                elif m[0]=='speed':save_settings(speed=m[1])
                elif m[0]=='done':
                    self.running=False;self.hide_bar();self.clock.set('');self.new.ended('done')
                    self.start_btn.configure(state='normal');self.stop_btn.configure(state='disabled');self.bar.configure(value=100);self.root.after(0,lambda out=m[1]:self.finished(out))
                elif m[0]=='stopped':
                    self.running=False;self.hide_bar();self.clock.set('');self.new.ended('paused')
                    self.start_btn.configure(state='normal');self.stop_btn.configure(state='disabled');self.status.set('' if self.on_setup() else 'The new study is paused.')
                elif m[0]=='error':
                    self.running=False;self.hide_bar();self.clock.set('');self.new.ended('error',m[1][:1].upper()+m[1][1:])
                    self.start_btn.configure(state='normal');self.stop_btn.configure(state='disabled');self.status.set('Could not finish.' if self.on_setup() else 'Could not finish the new study: '+m[1])
                elif m[0]=='aligned':
                    if len(m)>3 and m[3]:self.fits[m[3]]=m[2][2:]
                    if m[1]==self.align_id:self.pair=m[2];self.render()
                elif m[0]=='careful':
                    if m[1]==self.align_id:self.pair=m[2];self.render()          # the first guess, while a slower method checks it
                elif m[0]=='thumb':self.thumb_ready(*m[1:])
                elif m[0]=='finish':self.finish(m[1],m[2])
                elif m[0]=='call':self.root.after(0,m[1])    # a background thread asks the window to do something (it may open a question, which must not hold up this loop)
        except queue.Empty:pass
        except Exception:log_error()
        self.root.after(80,self.poll)

    # ---------------------------------------------------------------- review
    def build_review(self):
        f=self.review=ttk.Frame(self.body)
        # left: dies, then things to check
        # sidebar in the Mac 'source list' style: light grey panel, small grey capitals for sections
        left=tk.Frame(f,width=min(560,max(290,int(settings().get('sidebar',290)))),bg=SIDE,padx=14,pady=12);left.pack(side='left',fill='y');left.pack_propagate(False)
        grip=self.grip=tk.Frame(f,width=5,bg=SIDE,cursor=widgets.SPLIT);grip.pack(side='left',fill='y');tk.Frame(grip,width=1,bg=LINE).pack(side='right',fill='y')
        grip.bind('<B1-Motion>',lambda e:left.configure(width=min(560,max(290,e.x_root-f.winfo_rootx()))))
        grip.bind('<ButtonRelease-1>',lambda e:save_settings(sidebar=left.winfo_width()))
        # segmented control, as in Apple's apps: the chosen side is a white pill on a grey track
        # what to work on (Dies / Stages / Sequence / Links); the obverse / reverse switch and the search belong to Dies only
        self.view=tk.StringVar(value='dies')
        self.viewctl=Segmented(left,[('Dies','dies'),('Stages','order'),('Sequence','seq'),('Links','links')],self.view,self.switch_view,bg=SIDE);self.viewctl.pack(fill='x',pady=(0,14))
        Tooltip(self.viewctl,'Dies: group and check the coins.  Stages: did an obverse die change while it was in use?  Sequence: in what order the dies were used.  Links: which dies were used together.')
        self.segctl=Segmented(left,[(SIDE_NAME[x],x) for x in ('obv','rev')],self.side,self.refresh,bg=SIDE);self.segctl.pack(fill='x',pady=(0,14))
        Tooltip(self.segctl,'Switch between obverse and reverse dies.')
        # quick search: a coin id or file name; Return jumps to that coin on the side shown (again: next match)
        # quick search, drawn like the segmented controls: grey rounded field with a magnifier; white pill buttons
        self.find_var=tk.StringVar();self.find_hint=False;self.find_bar=SearchBar(self,left,self.find_var,bg=SIDE);self.find_bar.pack(fill='x',pady=(0,12))
        self.find_entry=self.find_bar.entry
        self.root.bind_all('<Command-f>',lambda e:self.find_focus())
        Tooltip(self.find_bar,'Type a file name, or part of one, and press Return. ‹ › go through the matches. Esc clears. ⌘F jumps here.')
        self.dies_text=tk.StringVar(value='DIES');self.dies_head=tk.Label(left,textvariable=self.dies_text,bg=SIDE,fg=MUTED,font=F_HEAD);self.dies_head.pack(anchor='w',pady=(0,4))
        self.tree=ttk.Treeview(left,show='tree',selectmode='browse',style='Side.Treeview');self.tree.pack(fill='both',expand=True)
        self.tree.bind('<<TreeviewSelect>>',self.pick_die)
        hh=tk.Frame(left,bg=SIDE);hh.pack(fill='x',pady=(10,4))
        tk.Frame(hh,height=1,bg='#d8d8dd').pack(fill='x',pady=(0,12))          # hairline between the dies and the review list
        self.hints_title=tk.StringVar(value='TO REVIEW');tk.Label(hh,textvariable=self.hints_title,bg=SIDE,fg=MUTED,font=F_HEAD).pack(side='left')
        self.hint_badge=tk.Canvas(hh,height=18,width=10,bg=SIDE,highlightthickness=0);self.hint_badge.pack(side='left',padx=(6,0))
        self.strong_link=tk.Label(hh,text='',bg=SIDE,fg=ACCENT,font=F_SMALL,cursor=widgets.HAND);self.strong_link.pack(side='right')
        self.strong_link.bind('<Button-1>',lambda e:self.accept_strong())
        Tooltip(self.strong_link,'Joins that the match scores alone make near-certain: look through the list and accept them in one go. ⌘Z undoes it.')
        self.root.bind_all('<Command-z>',self.undo_last);self.root.bind_all('<Command-Z>',self.redo_last)
        self.hints=ttk.Treeview(left,show='tree',height=8,selectmode='browse',style='Side.Treeview');self.hints.pack(fill='x')
        self.hint_note=tk.Label(left,text='',bg=SIDE,fg=MUTED,font=F_SMALL,justify='left',anchor='w');self.hints.bind('<Configure>',lambda e:self.hint_fit())
        self.hints.bind('<<TreeviewSelect>>',self.pick_hint);self.hints.bind('<<TreeviewOpen>>',lambda e:self.hint_fold(True));self.hints.bind('<<TreeviewClose>>',lambda e:self.hint_fold(False));self.hints.bind('<ButtonRelease-1>',self.hint_click);self.hints.bind('<Motion>',self.hint_tip);self.hints.bind('<Leave>',lambda e:(getattr(self,'_htip',None) and self._htip.leave(),setattr(self,'_htip',None)));self.hints_head=hh;self.left=left
        # right: comparison of two coins and the decision about them
        right=self.right=ttk.Frame(f,width=470,padding=(16,12,18,0));right.pack(side='right',fill='y');right.pack_propagate(False)
        self.right_sep=ttk.Separator(f,orient='vertical');self.right_sep.pack(side='right',fill='y')
        ch=ttk.Frame(right);ch.pack(fill='x')
        tk.Label(ch,text='Compare two coins',bg=BG,fg=TEXT,font=F_HEAD).pack(side='left')
        self.big_link=Link(ch,'Larger view ⤢',self.open_big,ACCENT,F_SMALL,BG);self.big_link.pack(side='right')
        Tooltip(self.big_link,'Show the two coins in a big window: scroll to zoom in, drag to move. Clicking the picture does the same.')
        # the two coins, one box above the other: click a coin in the middle, or click a box and type a number
        pt=ttk.Frame(right);pt.pack(fill='x',pady=(8,0));pt.grid_columnconfigure(1,weight=1)
        self.pair_title=tk.StringVar(value='');self.pair_title2=tk.StringVar(value='')
        self.pair_arrow=ttk.Label(pt,text='↕',font=(F_DIE[0],F_DIE[1]+5),foreground=TEXT);self.pair_arrow.grid(row=0,column=0,rowspan=2,padx=(0,8))
        self.boxes=[CoinBox(self,pt,k,v) for k,v in enumerate((self.pair_title,self.pair_title2))]
        for k,b in enumerate(self.boxes):b.f.grid(row=k,column=1,sticky='we',pady=(0,5) if k==0 else 0)
        self.viewer=tk.Canvas(right,width=436,height=420,bg=BG,highlightthickness=0,cursor=widgets.HAND);self.viewer.pack(pady=(8,4));self.viewer.bind('<Button-1>',lambda e:self.open_big())
        self.pair_note=ttk.Label(right,text='Click another coin to compare it with this one.',style='Muted.TLabel')
        # everything below is there only when there are two coins to compare
        # (anchored at the bottom, with room kept for the slider and the longest note: the buttons never move)
        cm=self.cmp=ttk.Frame(right);self.step_text=tk.StringVar();self.pair_info=tk.StringVar()
        st=ttk.Frame(cm);st.pack(fill='x',pady=(0,6))
        self.prev_btn=ttk.Button(st,text='‹',width=2,command=lambda:self.step(-1));self.prev_btn.pack(side='left')
        self.next_btn=ttk.Button(st,text='›',width=2,command=lambda:self.step(1));self.next_btn.pack(side='left',padx=(2,8))
        ttk.Label(st,textvariable=self.step_text,style='Muted.TLabel').pack(side='left')
        for b_ in (self.prev_btn,self.next_btn):Tooltip(b_,'Compare the first coin with the next coin of this die, best match first.')
        self.modes=Segmented(cm,[(x,x) for x in ('Side by side','Overlay','Blink')],self.mode,self.render,bg=BG);self.modes.pack(fill='x')
        from tkinter import font as tkfont
        box=self.note_box=ttk.Frame(cm,height=46+4*tkfont.Font(font=F_SMALL).metrics('linespace'));box.pack(fill='x');box.pack_propagate(False)
        sl=self.slider=ttk.Frame(box)
        ttk.Label(sl,text='First',style='Muted.TLabel').pack(side='left')
        ttk.Scale(sl,from_=0,to=100,variable=self.alpha,command=lambda v:self.render()).pack(side='left',fill='x',expand=True,padx=8)
        ttk.Label(sl,text='Second',style='Muted.TLabel').pack(side='left')
        self.info_label=ttk.Label(box,textvariable=self.pair_info,style='Muted.TLabel',wraplength=430,justify='left');self.info_label.pack(anchor='w',pady=(6,0))
        dec=ttk.Frame(cm);dec.pack(fill='x');dec.grid_columnconfigure((0,1),weight=1,uniform='d')
        self.same_btn=BigButton(dec,'✓ Same die',lambda:self.decide(True),GREEN,F_HEAD,BG);self.same_btn.grid(row=0,column=0,sticky='we',padx=(0,4))
        self.diff_btn=BigButton(dec,'✗ Different dies',lambda:self.decide(False),RED,F_HEAD,BG);self.diff_btn.grid(row=0,column=1,sticky='we',padx=(4,0))
        ln=ttk.Frame(cm);ln.pack(fill='x',pady=(8,0));ln.grid_columnconfigure(1,weight=1)
        self.recut_btn=Link(ln,'Same die, re-engraved…',self.recut,ACCENT,F_SMALL,BG);self.recut_btn.grid(row=0,column=0,sticky='w');Tooltip(self.recut_btn,TIPS['Same die, re-engraved…'])
        self.ask_btn=Link(ln,'Not sure, ask later',self.not_sure,ACCENT,F_SMALL,BG);self.ask_btn.grid(row=0,column=2,sticky='e')
        self.dup_btn=Link(ln,'Same specimen',self.same_coin,ACCENT,F_SMALL,BG);self.dup_btn.grid(row=1,column=0,sticky='w',pady=(5,0))
        self.hand_link=Link(ln,'Line up by hand…',self.line_up_by_hand,ACCENT,F_SMALL,BG);self.hand_link.grid(row=1,column=2,sticky='e',pady=(5,0))
        Tooltip(self.same_btn,TIPS['✓ Same die']);Tooltip(self.diff_btn,TIPS['✗ Different dies']);Tooltip(self.ask_btn,TIPS['Not sure, ask later']);Tooltip(self.dup_btn,TIPS['Same specimen'])
        Tooltip(self.hand_link,'When the two coins do not lie on each other properly: click the same detail on both coins (a dot, the tip of a letter), two or three times, and they are lined up from your points. Remembered for this pair.')
        # one coin whose photo may have its sides the wrong way round: the question, with its buttons where Same die / Different dies are
        sq=self.swap_q=ttk.Frame(right)
        self.swap_ask=tk.StringVar();ttk.Label(sq,textvariable=self.swap_ask,font=F_HEAD).pack(anchor='w')
        self.swap_text=tk.StringVar();ttk.Label(sq,textvariable=self.swap_text,style='Muted.TLabel',wraplength=430,justify='left').pack(anchor='w',pady=(4,10))
        qd=ttk.Frame(sq);qd.pack(fill='x');qd.grid_columnconfigure((0,1),weight=1,uniform='d')
        self.sides_ok=BigButton(qd,'✓ Yes, obverse',self.sides_right,GREEN,F_HEAD,BG);self.sides_ok.grid(row=0,column=0,sticky='we',padx=(0,4))
        self.sides_no=BigButton(qd,'✗ No, it’s the reverse…',self.swap_selected,RED,F_HEAD,BG);self.sides_no.grid(row=0,column=1,sticky='we',padx=(4,0))
        for n_ in (8,5):tk.Label(sq,text=' ',bg=BG,font=F_SMALL).pack(pady=(n_,0))          # as high as the two rows of links under Same die
        Tooltip(self.sides_ok,'The app has the sides right. The coin leaves the To Review list and nothing else changes.')
        Tooltip(self.sides_no,'Shows the photo as it is and with its sides exchanged, and then lets you choose.')
        right.bind('<Configure>',lambda e:self.fit_viewer())
        # middle: the selected die and its coins
        mid=self.mid=ttk.Frame(f,padding=(18,12,14,0));mid.pack(side='left',fill='both',expand=True)
        head=ttk.Frame(mid);head.pack(fill='x')
        self.die_title=tk.StringVar();ttk.Label(head,textvariable=self.die_title,style='Die.TLabel').pack(side='left')
        # one menu: for the coins you clicked, and for the whole die
        self.act_btn=ttk.Menubutton(head,text='Actions');self.coin_menu=tk.Menu(self.act_btn,tearoff=0,postcommand=self.fill_coin_menu);self.act_btn['menu']=self.coin_menu;self.act_btn.pack(side='right')
        self.hint_line=tk.StringVar();hl=ttk.Label(mid,textvariable=self.hint_line,style='Muted.TLabel',justify='left');hl.pack(anchor='w',pady=(2,8));mid.bind('<Configure>',lambda e:hl.configure(wraplength=max(200,e.width-36)))
        gf=ttk.Frame(mid);gf.pack(fill='both',expand=True)
        self.gallery=tk.Canvas(gf,bg=BG,highlightthickness=0,yscrollincrement=1);sb=ttk.Scrollbar(gf,command=self.gallery.yview)
        self.gallery.configure(yscrollcommand=lambda *x:(sb.set(*x),self.thumb_order()));sb.pack(side='right',fill='y');self.gallery.pack(side='left',fill='both',expand=True)
        self.gallery.bind('<Configure>',lambda e:self.draw_gallery());wheel(self.gallery,lambda px:self.gallery.yview_scroll(int(round(px)),'units'))
        ttk.Frame(mid,height=8).pack()

        self.order=orderview.OrderView(self,f,left,self.colors());self.seq=seqview.SequenceView(self,f,left,self.colors());self.stage=stageview.StageView(self,f,self.colors(),Segmented);self.links=None;self.old_on=False
    def close_windows(self,keep=()):
        """Close the windows that belong to the coins or the study shown until now, so their buttons cannot act on others."""
        if self.big is not None:self.big.close()
        for w in self.root.winfo_children():
            if isinstance(w,tk.Toplevel) and w not in keep and not w.wm_overrideredirect():w.destroy()
        self.sides_win=None
    def on_setup(self):return bool(self.setup.winfo_manager())
    @study.whole
    def switch_view(self):
        """Dies (grouping and checking), Stages (changes of one obverse die), Sequence (order of the dies), Links (network)."""
        v=self.view.get()
        if v!='dies' and (not self.result or 'obv' not in self.result['sides'] or (v!='order' and 'rev' not in self.result['sides'])):
            self.view.set('dies');self.viewctl.draw();self.status.set('This needs obverse dies.' if v=='order' else 'This needs both obverse and reverse dies.');return
        if v!='dies' and self.big is not None:self.big.close()            # its buttons answer for the coins of the Dies page
        if self.stage.shown:self.stage.shown=False;self.stage.leave()
        for b in self.boxes:b.close()
        for w in (self.order.frame,self.order.side,self.seq.frame,self.seq.side,self.stage.frame,self.mid,self.right,self.right_sep,self.hints_head,self.hints,self.hint_note,self.dies_head,self.tree,self.segctl,self.find_bar)+((self.links.win,self.links.side) if self.links else ()):w.pack_forget()
        self.dies_text.set('OBVERSE DIES' if v=='order' else 'DIES')
        if v=='dies':self.segctl.pack(fill='x',pady=(0,14),after=self.viewctl);self.find_bar.pack(fill='x',pady=(0,12),after=self.segctl)
        self.undo_label()
        if v=='seq':
            if self.side.get()!='obv':self.side.set('obv');self.current=None;self.selected=[];self.pin=None;self.seen=None       # the reverse die shown until now has no place there
            self.seq.side.pack(fill='x');self.seq.frame.pack(side='left',fill='both',expand=True);self.paint_seg();self.seq.show();return
        if v=='links':self.paint_seg();self.open_links();return
        self.dies_head.pack(anchor='w',pady=(0,4));self.tree.pack(fill='both',expand=True)
        if v=='order':
            self.side.set('obv')
            if self.old_on:self.order.side.pack(fill='x');self.order.frame.pack(side='left',fill='both',expand=True)
            else:self.stage.frame.pack(side='left',fill='both',expand=True);self.stage.enter()
        else:
            self.right.pack(side='right',fill='y');self.right_sep.pack(side='right',fill='y');self.mid.pack(side='left',fill='both',expand=True)
            self.hints_head.pack(fill='x',pady=(14,4));self.hints.pack(fill='x')
        self.refresh(keep=self.current)
    def old_order(self,on):
        """Stages <-> the timeline or order that was made for this die in an earlier version."""
        self.old_on=on;self.view.set('order');self.switch_view()
    def has_old(self,label):return bool(states.state(self.result,label) or self.result.get('small_states',{}).get(str(label)))
    def stage_text(self,label):
        """The note behind a die in the list of the Stages page."""
        iid=f'die:{label}'
        if self.view.get()=='order' and self.tree.exists(iid):self.tree.item(iid,text=self.stage_row(label))
    def stage_row(self,label):
        n=len(states.members(self.result,label));t=stages.status(self.result,label);return f"{review.die_name(self.result,'obv',label)}  ·  {n} coins"+(f'   ·  {t}' if t else '')
    def find_focus(self):
        if self.on_setup():return
        if self.view.get()!='dies' and self.result:self.view.set('dies');self.switch_view()
        self.find_entry.focus_set();self.find_entry.select_range(0,'end')
    def fit_viewer(self):
        """The picture takes the height that is left, so the buttons below it are always visible."""
        r=self.right;w=next((w for w in (self.cmp,self.swap_q) if w.winfo_manager()),None);below=w.winfo_reqheight()+22 if w else 40
        h=max(200,min(436,r.winfo_height()-self.viewer.winfo_y()-below-4))
        if abs(h-int(self.viewer['height']))>3:self.viewer.configure(height=h);self.render()
    def paint_seg(self):
        self.segctl.draw()
        if hasattr(self,'viewctl'):self.viewctl.draw()
    def open_study(self):
        if not self.idle():return
        p=filedialog.askdirectory(title='Open a saved die study (the folder with study.json)',initialdir=self.folder.get() or settings().get('folder') or str(Path.home()))
        if p:
            if not (Path(p)/'study.json').exists():
                # the user may have picked the photo folder or a folder of studies: look one or two levels down
                found=sorted({f.parent for pat in ('*/study.json','*/*/study.json') for f in Path(p).glob(pat)})
                if len(found)==1:p=str(found[0])
                elif found:self.status.set('Several studies in that folder: '+', '.join(f.name for f in found[:6])+'. Open one of them.');return
                else:self.status.set('No die study in that folder. Choose the folder that holds study.json (for example Documents › Die Studies › the study name).');return
            self.load_study(p)
    def load_study(self,out):
        try:self.result=study.load(out)
        except Exception as e:log_error();self.status.set('Could not open the study: '+str(e));return
        if not Path(self.result['folder']).exists():
            old=self.result['folder']
            messagebox.showinfo(APP,f"The coin photos of this study are not where they were:\n{old}\n\nThis happens on another computer or after moving folders. Choose the photo folder on this computer (the folder you picked when the study was made).")
            d=filedialog.askdirectory(title='Choose the coin photo folder of this study',initialdir=str(Path(out).parent))
            if d and study.try_folder(self.result,old,[d]):pass
            elif d:messagebox.showwarning(APP,'Most of the study\'s photos are not in that folder, so it was not used. The pictures will stay empty.')
        self.close_windows();self.stage.reset();self.old_on=False
        if self.links:self.links.close();self.links=None
        self.out=out;self.crops={};self.thumbs={};self.fits={};self.undos=[];self.redos=[];self.pin=None;self.seen=None;self.finding=[];self.undo_label()
        rec=[x for x in recent_studies() if x['path']!=str(out)]
        save_settings(last_study=str(out),recent=[dict(path=str(out),name=self.result.get('name') or Path(out).name,opened=time.strftime('%Y-%m-%d %H:%M'))]+rec[:9])
        if self.side.get() not in self.result['sides']:self.side.set(next(iter(self.result['sides']),'obv'))
        self.leave_setup();self.study_menu_state();r=self.result;self.update_counts()
        self.status.set('Opened '+r['name']+'.'+(lambda k:f" {k} photo{'s' if k!=1 else ''} not included." if k else '')(len({p.get('file') or p.get('coin') for p in r.get('problems',[])}))+
                        (f" Swapped sides corrected: {', '.join(r['swapped_found'])}." if r.get('swapped_found') else ''))
        self.root.after(3000,lambda:self.make_card(r,out))
        self.current=None;self.view.set('dies');self.switch_view();self.asked_changes=set();self.asked_new=set();self.asked_names=set();self.asked_twins=set();self.root.after(500,self.check_changes);self.root.after(5000,self.check_new);self.root.after(1500,self.check_crops);self.root.after(2500,self.check_misread);self.root.after(4000,self.ask_sides);self.root.after(200,self.follow_moved)
    def make_card(self,r,out):
        """The picture and size of this study for the start window, made in the background."""
        def work():
            try:startview.make_card(STATE,out,r,lambda i,s:study.crop(r,i,s)[0])
            except Exception:log_error()
        if r is self.result:threading.Thread(target=work,daemon=True).start()
    def photos_window(self,title,text,files,yes,no='Not now',note=''):
        """A question about photos: which study, what, a list with one photo per line (under its folder), and named buttons."""
        r=self.result;w=tk.Toplevel(self.root);w.title(r['name']);w.configure(bg=BG);w.transient(self.root);w.resizable(False,False);out=[False]
        f=ttk.Frame(w,padding=22);f.pack(fill='both',expand=True)
        ttk.Label(f,text=r['name'].upper(),style='Caps.TLabel').pack(anchor='w');ttk.Label(f,text=title,style='Die.TLabel').pack(anchor='w',pady=(2,4))
        ttk.Label(f,text=text,foreground=MUTED,wraplength=440,justify='left').pack(anchor='w',pady=(0,12))
        by={}
        for name,p in files:
            try:d=str(Path(p).parent.relative_to(r['folder']))
            except ValueError:d=Path(p).parent.name
            by.setdefault('' if d=='.' else d,[]).append(name)
        natural=lambda s:[(0,int(x),'') if x.isdigit() else (1,0,x.lower()) for x in re.split(r'(\d+)',s) if x]
        box=tk.Frame(f,bg=LINE,padx=1,pady=1);box.pack(fill='x');n=sum(map(len,by.values()))+len(by)
        tx=tk.Text(box,width=50,height=min(12,n+1),font=F_BODY,bg=BG,fg=TEXT,relief='flat',highlightthickness=0,padx=12,pady=8,wrap='word',spacing1=2,cursor='arrow')
        tx.tag_configure('d',foreground=MUTED,font=F_SECTION,spacing1=6,spacing3=2);tx.tag_configure('p',lmargin1=6,lmargin2=20)
        for d in sorted(by,key=natural):
            tx.insert('end',f"{'Folder “'+d+'”' if d else 'In the photo folder itself'}  ·  {len(by[d])} photo{'s' if len(by[d])!=1 else ''}\n",'d')
            for name in sorted(by[d],key=natural):tx.insert('end',f'•  {name}\n','p')
        tx.delete('end-1c','end');tx.configure(state='disabled');tx.pack(side='left',fill='both',expand=True)
        if n>11:sb=ttk.Scrollbar(box,command=tx.yview);tx.configure(yscrollcommand=sb.set);sb.pack(side='right',fill='y')
        if note:ttk.Label(f,text=note,style='Muted.TLabel',wraplength=440,justify='left').pack(anchor='w',pady=(10,0))
        b=ttk.Frame(f);b.pack(fill='x',pady=(16,0))
        def end(v):out[0]=v;w.destroy()
        ttk.Button(b,text=yes,command=lambda:end(True),default='active').pack(side='right');ttk.Button(b,text=no,command=w.destroy).pack(side='right',padx=6)
        w.bind('<Return>',lambda e:end(True));w.bind('<Escape>',lambda e:w.destroy())
        w.update_idletasks();w.geometry(f'+{self.root.winfo_rootx()+max(0,(self.root.winfo_width()-w.winfo_width())//2)}+{self.root.winfo_rooty()+90}');w.lift();w.focus_force();w.grab_set()
        self.photos_win=dict(win=w,end=end);self.root.wait_window(w);return out[0]
    def watch_photos(self):
        """Every few seconds while Die Study is the active app, look for photos edited in Finder."""
        try:
            if self.result and self.root.focus_displayof() is not None and not getattr(self,'asking',False):
                self.check_changes()
                self.tick=getattr(self,'tick',0)+1
                if self.tick%8==0:self.check_new()                      # new photos: about every 30 s
        except Exception:log_error()
        self.root.after(4000,self.watch_photos)
    def check_new(self,files=None):
        """New photos in the photo folder: offer to add them to the study."""
        if not self.result or getattr(self,'updating',False) or getattr(self,'asking',False):return
        r=self.result
        def work():
            left=[];f={c['id']:c for c in study.collect(r['folder'],r.get('layout','Auto'),left)};have={c['id'] for c in r['coins'] if not c.get('removed')}
            return [c for i,c in f.items() if i not in have],study.renamed(r,f),study.passed_over(r,left),sum(not c.get('removed') and any(study._stat(p) is None for p in set(c.get('source',{}).values())) for c in r['coins'])
        def found(out):
            if isinstance(out,Exception) or r is not self.result or self.on_setup() or getattr(self,'updating',False) or getattr(self,'asking',False):return
            new,ren,twins,lost=out
            if ren and self.ask_renamed(ren):self.root.after(300,self.check_new);return
            if twins and not ren:self.tell_twins(twins)
            names={f['id'] for f in ren.values()};new=[c for c in new if c['id'] not in names|getattr(self,'asked_new',set())];lost-=len(ren)
            if not new:return
            self.asked_new=getattr(self,'asked_new',set())|{c['id'] for c in new}
            self.asking=True;one=len(new)==1;speed=settings().get('speed',{}).get('pair',.011)
            sec=speed*sum(len(d['coins'])+len(new) for d in self.result['sides'].values())*len(new);took='less than a minute' if sec<50 else f'about {max(1,round(sec/60))} minute{"s" if round(sec/60)>1 else ""}'
            ok=self.photos_window(f'{len(new)} new photo{"" if one else "s"} found',f'{"This photo is" if one else "These photos are"} in the photo folder, but not in the study yet. Add {"it" if one else "them"}?',
                [(c['id'],next(iter(c['files'].values()))) for c in new],f'Add {"it" if one else f"all {len(new)}"} to the study',
                note=(f'Careful: {lost} coin{" of this study has" if lost==1 else "s of this study have"} no photo any more. If {"it is" if lost==1 else "they are"} among these photos under a new name, click Not now and give {"it" if lost==1 else "them"} the old name again; otherwise {"it comes" if lost==1 else "they come"} in twice. ' if lost>0 else '')+f'Adding takes {took}. Your dies and answers stay as they are; the new coins appear in To Review. With Not now, you are asked again the next time you open the study.')
            self.asking=False
            if ok:self.add_now(new)
        threading.Thread(target=lambda:self.q.put(('call',lambda out=self._try(work):found(out))),daemon=True).start()
    def tell_twins(self,twins):
        """Photos left out because a coin of the study has their name already: say so, once while the study is open."""
        r=self.result;twins=[(c,p) for c,p in twins if p not in getattr(self,'asked_twins',set())]
        if not twins:return
        self.asked_twins=getattr(self,'asked_twins',set())|{p for _,p in twins};self.asking=True;one=len(twins)==1
        ok=self.photos_window(f'{len(twins)} photo{" is" if one else "s are"} not in the study',f'The study already has {"a coin" if one else "coins"} with the same file name, from another folder. The app knows a coin by its name, so {"this photo was" if one else "these photos were"} left out.',
            [(Path(p).name,p) for c,p in twins],'Show in Finder','Leave out',note=f'If {"it shows a different coin" if one else "they show different coins"}, give {"it" if one else "them"} another name in Finder. The app then offers {"it" if one else "them"} as {"a new photo" if one else "new photos"}.')
        self.asking=False
        if r is not self.result:return
        if ok:subprocess.run(['/usr/bin/open','-R',twins[0][1]],check=False,close_fds=False)
        else:r['left_out']=sorted({*r.get('left_out',[]),*(os.path.relpath(p,r['folder']) for _,p in twins)});self.save()
    def ask_renamed(self,ren):
        """Photos with a new name in Finder: use the new names in the study? Asked once for each while the study is open.
        True when the names were changed. The coins stay as they are otherwise, and are never taken out for it."""
        r=self.result;cs=r['coins'];key={(cs[i]['id'],f['id']) for i,f in ren.items()}
        if key<=getattr(self,'asked_names',set()):return False
        self.asked_names=getattr(self,'asked_names',set())|key;self.asking=True;one=len(ren)==1
        ok=self.photos_window(f'{len(ren)} photo{" has" if one else "s have"} a new name',f'{"This photo was" if one else "These photos were"} renamed in Finder. Use the new name{"" if one else "s"} in the study?',
            [(f"{cs[i]['id']}  →  {f['id']}",next(iter(f['files'].values()))) for i,f in ren.items()],f'Use the new name{"" if one else "s"}',
            note='Your dies and answers stay as they are. Undo cannot go back to before this.')
        self.asking=False
        if not ok or r is not self.result:self.status.set('The new names are not used yet. You are asked again the next time you open the study.');return False
        try:
            keep=STATE/'Backups';keep.mkdir(parents=True,exist_ok=True);import shutil
            shutil.copy2(Path(self.out)/'study.json',keep/f"{r['name']} {time.strftime('%Y-%m-%d %H.%M.%S')} before new names.json")
        except Exception:log_error()
        study.rename_coins(r,ren);self.undos=[];self.redos=[];self.undo_label();self.stage.reset();self.asked_changes-=set(ren)
        self.crops={};self.thumbs={};self.fits={};self.save();self.refresh(keep=self.current)
        if self.view.get()!='dies':self.switch_view()
        self.status.set(f'Saved. {len(ren)} coin{"" if one else "s"} renamed.');return True
    def _try(self,f):
        try:return f()
        except Exception as e:log_error();return e
    def add_now(self,new):
        def done(out):
            if isinstance(out,Exception):self.status.set('Could not add the coins: '+str(out));return
            self.crops={};self.thumbs={};self.fits={};self.save();self.refresh(keep=self.current)
            self.status.set(f'Saved. Added {len(out)} coin{"s" if len(out)!=1 else ""}. They are listed under New specimens in To Review.' if out else 'No coins could be added (see Photos not included).')
            self.root.after(300,self.ask_sides)
        self.busy('Adding new coins',lambda:study.add_coins(self.result,new,say=lambda w,i,n:self.q.put(('progress',w,i,n))),done)
    def add_coins_dialog(self):
        """Pick new photos anywhere; they are copied into the study's photo folder and added."""
        if not self.result or not self.idle():return
        import shutil
        fs=filedialog.askopenfilenames(title='Add coin photos to this study',filetypes=[('Photos','*.jpg *.jpeg *.png *.tif *.tiff *.webp *.JPG *.JPEG *.PNG')])
        if not fs:
            self.check_new();return
        have={c['id'] for c in self.result['coins'] if not c.get('removed')};known=[f for f in fs if study.coin_id(f) in have];fs=[f for f in fs if f not in known]
        if known:          # the study knows a coin by its file name, so a second photo with that name cannot come in
            names=', '.join(Path(f).name for f in known[:5])+(' …' if len(known)>5 else '');one=len(known)==1
            if not self.ask(f'The study already has {"a coin with this name" if one else f"{len(known)} coins with these names"}.',f'{names}\n\n{"It is" if one else "They are"} not added. If {"it is a different coin" if one else "they are different coins"}, give the photo{"" if one else "s"} another name first.',[(f'Add the other {len(fs)}' if len(fs)>1 else 'Add the other one',True),('Cancel',None)] if fs else [('OK',True)]) or not fs:return
        folder=Path(self.result['folder']);dest=folder;copied=0
        for f in fs:
            f=Path(f)
            if folder.resolve() in f.resolve().parents:continue         # already inside the photo folder
            t=dest/f.name
            if not t.exists():shutil.copy2(f,t);copied+=1
        new=study.new_photos(self.result)
        if not new:self.status.set('Those photos are already in the study.');return
        self.status.set(f'{copied} photo{"s" if copied!=1 else ""} copied into the photo folder.' if copied else '');self.add_now(new)
    def check_changes(self,event=None):
        """Photos edited in their folder since the study compared them: offer to compare them again."""
        if not self.result or getattr(self,'updating',False) or getattr(self,'asking',False) or self.on_setup():return
        ch=[i for i in study.changed(self.result) if i not in self.asked_changes]
        # photos moved, renamed or deleted in Finder: follow them quietly (no question), at most once a minute
        miss=[i for i in ch if any(study._stat(p) is None for p in set(self.result['coins'][i].get('source',{}).values()))]
        if miss:
            ch=[i for i in ch if i not in miss]
            if time.time()-getattr(self,'_miss_t',0)>60 and not getattr(self,'following',False):self.follow_missing(miss)
        if not ch:return
        self.asked_changes|=set(ch);cs=self.result['coins'];self.asking=True;one=len(ch)==1
        ok=self.photos_window(f'{len(ch)} photo{" has" if one else "s have"} changed',f'{"This photo was" if one else "These photos were"} edited after the study compared {"it" if one else "them"}. Compare {"it" if one else "them"} again?',
            [(cs[i]['id'],next(iter(cs[i].get('source',{}).values()),'')) for i in ch],'Compare again',note='Your dies and answers stay as they are.')
        self.asking=False
        if not ok:
            self.status.set('Edited photos not compared again yet: the study still uses their old scores.');return
        def done(out):
            # on failure the photos stay 'asked': offered again when the study is next opened, not every few seconds
            if isinstance(out,Exception):self.status.set('Could not update: '+str(out));return
            self.asked_changes-=set(ch)
            self.crops={};self.thumbs={};self.fits={};self.save();self.refresh(keep=self.current)
            self.status.set(f'Compared {len(ch)} edited photo{"s" if len(ch)>1 else ""} again.'+(f' Sides now correct in the photo file: {", ".join(out)} (swap mark removed).' if out else '')+' See To Review.')
        if not self.busy('Comparing edited photos again',lambda:study.update_changed(self.result,ch),done):self.asked_changes-=set(ch)
    def follow_missing(self,miss):
        """Photos moved, renamed or deleted in Finder: look through the photo folder in the background (slow on
        Google Drive), then follow moved photos and start or continue the 10-minute clock of the missing ones."""
        self._miss_t=time.time();self.following=True;r=self.result
        def work():
            f={c['id']:c for c in study.collect(r['folder'],r.get('layout','Auto'))};return f,study.renamed(r,f)
        def found(out):
            self.following=False
            if isinstance(out,Exception) or r is not self.result or getattr(self,'updating',False):return
            f,ren=out
            if ren and not getattr(self,'asking',False) and not self.on_setup():self.ask_renamed(ren)
            cs=r['coins'];still=[i for i in miss if i not in ren and not cs[i].get('removed') and any(study._stat(p) is None for p in set(cs[i].get('source',{}).values()))]
            started=[i for i in still if 'missing_since' not in cs[i]]
            moved,gone,_=study.follow_missing(r,still,f)
            if moved or gone:self.crops={};self.thumbs={};self.fits={};self.refresh(keep=self.current)
            if moved or gone or started:self.save()             # the clock is saved too, so quitting does not restart it
            if moved or gone:
                moved=[cs[i]['id'] for i in moved];gone=[cs[i]['id'] for i in gone]
                self.status.set((f"Followed moved photo{'s' if len(moved)>1 else ''}: {', '.join(moved[:6])}. " if moved else '')+(f"Taken out (photo gone for 10 minutes): {', '.join(gone[:6])}." if gone else ''))
        threading.Thread(target=lambda:self.q.put(('call',lambda out=self._try(work):found(out))),daemon=True).start()
    def follow_moved(self):
        """On opening: photos moved or reorganised in Finder since the study was saved, many at once included
        (the every-few-seconds check leaves mass changes alone, in case Google Drive is only offline)."""
        if not self.result:return
        r=self.result
        if not any(not c.get('removed') and any(study._stat(p) is None for p in set(c.get('source',{}).values())) for c in r['coins']):return
        def work():return {c['id']:c for c in study.collect(r['folder'],r.get('layout','Auto'))}
        def found(f):
            if isinstance(f,Exception) or r is not self.result:return
            if getattr(self,'updating',False):self.root.after(2000,lambda:found(f));return
            moved=study.relink_moved(r,f)
            if moved:
                self.crops={};self.thumbs={};self.fits={};self.save();self.refresh(keep=self.current)
                self.status.set(f"Saved. Followed {len(moved)} photo{'s' if len(moved)!=1 else ''} moved to other folders.")
        threading.Thread(target=lambda:self.q.put(('call',lambda out=self._try(work):found(out))),daemon=True).start()
    def check_misread(self):
        """Coins whose photos were read the wrong way (a pair photo taken as one side): read them again, once."""
        if not self.result:return
        fix=study.misread(self.result)
        if not fix:return
        if getattr(self,'updating',False):self.root.after(3000,self.check_misread);return
        r=self.result;ids=[r['coins'][i]['id'] for i in fix]
        def done(out):
            if isinstance(out,Exception):self.status.set('Could not read the photos again: '+str(out));return
            if r is not self.result:return
            self.crops={};self.thumbs={};self.fits={};self.save();self.refresh(keep=self.current)
            self.root.after(300,self.ask_sides)
            self.status.set(f"Saved. Photos read again the right way: {', '.join(ids[:6])}{' …' if len(ids)>6 else ''}. They are under New specimens in To Review.")
        self.busy(f'Reading {len(ids)} photo{"s" if len(ids)!=1 else ""} again',lambda:study.reread(r,fix,say=lambda w,i,n:self.q.put(('progress',w,i,n))),done)
    def ask_sides(self):
        """Photos of one coin whose side neither the folder, the name nor the dies tell: ask which side each shows."""
        if not self.result or getattr(self,'updating',False) or getattr(self,'asking',False) or getattr(self,'sides_win',None):return
        todo=study.unknown_sides(self.result)
        if not todo:return
        w=self.sides_win=tk.Toplevel(self.root);w.title('Which side is this?');w.configure(bg=BG);w.transient(self.root)
        w.protocol('WM_DELETE_WINDOW',lambda:(w.destroy(),setattr(self,'sides_win',None)))
        f=ttk.Frame(w,padding=18);f.pack(fill='both',expand=True)
        ttk.Label(f,text=f'{len(todo)} photo{"s" if len(todo)!=1 else ""} of one side of a coin',style='Die.TLabel').pack(anchor='w')
        ttk.Label(f,text='The folder and file name do not say which side these show, and they match no die in the study well enough to tell. '
                         'Choose the side for each; your choice is remembered. (Next time, a REVs or OBVs folder or a name ending in r or o does it.)',
                  style='Muted.TLabel',wraplength=640,justify='left').pack(anchor='w',pady=(4,10))
        box=tk.Frame(f,bg=BG);box.pack(fill='both',expand=True);self.sides_imgs=[];pick={}
        for n,(cid,p) in enumerate(todo):
            cell=tk.Frame(box,bg=BG);cell.grid(row=n//4,column=n%4,padx=8,pady=8)
            try:im=photo(images_read(p),130);self.sides_imgs.append(im);tk.Label(cell,image=im,bg=BG).pack()
            except Exception:tk.Label(cell,text='(cannot read)',bg=BG,fg=MUTED).pack()
            tk.Label(cell,text=cid,bg=BG,fg=TEXT,font=F_TILE).pack()
            v=tk.StringVar(value='');pick[cid]=(v,p);rb=tk.Frame(cell,bg=BG);rb.pack()
            for lab,val in (('Obverse','obv'),('Reverse','rev')):ttk.Radiobutton(rb,text=lab,value=val,variable=v).pack(side='left')
        def go():
            new=[dict(id=cid,files={v.get():p},side_guess=v.get()) for cid,(v,p) in pick.items() if v.get()]
            w.destroy();self.sides_win=None
            if new:self.add_now(new)
        bb=ttk.Frame(f);bb.pack(fill='x',pady=(10,0))
        ttk.Button(bb,text='Add to the study',command=go,default='active').pack(side='right')
        ttk.Button(bb,text='Not now',command=lambda:(w.destroy(),setattr(self,'sides_win',None))).pack(side='right',padx=6)
    def check_crops(self):
        """Once per study: coins the improved crop finder cuts differently are compared again."""
        if not self.result or self.result.get('crop_version',1)>=study.CROP_VERSION:return
        if getattr(self,'updating',False):self.root.after(3000,self.check_crops);return
        r=self.result
        def done(out):
            if isinstance(out,Exception):self.status.set('Could not check the coin crops: '+str(out));return
            if r is not self.result:return
            self.crops={};self.thumbs={};self.fits={};self.save();self.refresh(keep=self.current)
            self.status.set(f'Better crops for {len(out)} coin{"s" if len(out)!=1 else ""} whose photo was cut in the wrong place; compared again. See To Review.' if out else '')
        self.busy('Checking coin crops',lambda:study.recrop(r),done)
    def save(self):
        if getattr(self,'updating',False):self.save_later=True;return      # written when the running job ends (see finish)
        self.save_later=False;study.save(self.result,self.out)
        if self.links:
            if self.view.get()=='links':self.links.update()
            else:self.links.stale=True
        w=getattr(self,'same_win',None)
        if w is not None and w.winfo_exists():self.fill_same()

    # dies list, hints, gallery
    def update_counts(self):
        """Coins and dies in the title line, kept up to date after every decision."""
        r=self.result;n=sum(1 for c in r['coins'] if c.get('source') and not c.get('same_coin_as') and not c.get('removed'))
        dies={s:len(set(d['labels'])) for s,d in r['sides'].items()}
        self.name_title.set(r['name']);self.subtitle.set(f"{n} coins  ·  "+'  ·  '.join(f"{v} {SIDE_NAME[s].lower()} dies" for s,v in dies.items()))
    @study.whole
    def refresh(self,keep=None):
        """Redraw lists and gallery. The coins being compared stay on screen when their die is still the one shown; when you
        switch between obverse and reverse, the two coins you were comparing are shown on the other side."""
        seen=self.seen
        if hasattr(self,'view') and self.view.get() in ('order','seq') and self.side.get()!='obv':self.view.set('dies');self.switch_view();return
        if hasattr(self,'segctl'):self.paint_seg()
        if not self.result:return
        self.update_counts()
        s=self.side.get();r=self.result;ordering=hasattr(self,'view') and self.view.get()=='order'
        if s not in r['sides']:self.tree.delete(*self.tree.get_children());return
        g=review.groups(r,s);d=r['sides'][s];coins=r['coins']
        self.hint_list=review.suggestions(r,s,limit=100000);flag=set()
        for h in self.hint_list:
            if h['kind']=='weak':continue
            if h['kind']=='split':flag.add(h['label'])
            else:flag|={d['labels'][h['coin']],h['to']}
        checked=set(d.get('checked',[]))
        self.tree.delete(*self.tree.get_children())
        def text(l):
            return f"{review.die_name(r,s,l)}  ·  {len(g[l])} coin{'s' if len(g[l])>1 else ''}"+('   ⚑' if l in flag else '')+('   ✓' if l in checked else '')
        if ordering:        # the dies with most coins first: those are the ones where a change can be seen
            g={l:m for l,m in g.items() if len(m)>1}
            for l in sorted(g,key=lambda l:(-len(g[l]),coins[d['coins'][g[l][0]]]['obverse'] or 0)):self.tree.insert('','end',iid=f'die:{l}',text=self.stage_row(l))
            if not g:self.stage.reset();self.stage.message('No obverse die has two coins yet, so there is nothing to compare.');return
            if self.current not in g:self.current=next(iter(sorted(g,key=lambda l:-len(g[l]))))
            return self.show_die(self.current if keep not in g else keep)
        if s=='obv':
            for l in sorted(g,key=lambda l:coins[d['coins'][g[l][0]]]['obverse'] or 0):self.tree.insert('','end',iid=f'die:{l}',text=text(l))
        else:
            parents={}
            for l in g:
                p=str(r.get('reverse_parent',{}).get(str(l),0));parents.setdefault(p,[]).append(l)
            for p in sorted(parents,key=lambda x:int(x) if x.isdigit() else 1e9):
                self.tree.insert('','end',iid=f'ob:{p}',text=f'Obverse die {p}' if p!='0' else 'No obverse',open=True)
                for l in sorted(parents[p],key=lambda l:int(coins[d['coins'][g[l][0]]]['reverse'])):self.tree.insert(f'ob:{p}','end',iid=f'die:{l}',text=text(l))
        self.hints.delete(*self.hints.get_children());self.hint_full={};self.hint_say(None);self.set_badge(sum(h.get("left",1) for h in self.hint_list if h["kind"]!="weak"))
        ns=self.n_strong=len(review.strong(r,s));self.strong_link.configure(text=f'Accept {ns} strong…' if ns else '')
        if not self.hint_list:self.hints.insert('','end',iid='none',text='  Nothing to check here')
        # grouped by kind, each group folds open like the reverse-die list; open/closed state is remembered
        cats=[('ask','Asked to check'),('conflict','Your answers disagree'),('check','Check automatic joins'),('new','New specimens'),('swap','Sides swapped?'),('dup','Same specimen?'),('dies','Possibly the same die'),('split','Possibly two dies'),
              ('missed','Possible die link missed'),('coin','Singletons to check'),('weak','No match found')]
        opened=getattr(self,'hint_open',None)
        if opened is None:opened=self.hint_open={'ask','conflict','new','swap','dup'}
        for kind,title in cats:
            hs=[(k,h) for k,h in enumerate(self.hint_list) if h['kind']==kind]
            if not hs:continue
            n=sum(h.get('left',1) for _,h in hs)
            self.hints.insert('','end',iid='cat:'+kind,text=f'{title}  ·  {n}',open=kind in opened)
            for k,h in hs:
                if kind=='split':
                    a_,b_=h['coins'];t=f"{review.die_name(r,s,h['label'])}:  {coins[d['coins'][a_]]['id']} ↔ {coins[d['coins'][b_]]['id']}"+(f"  ({h['left']} left)" if h.get('left',1)>1 else '')
                elif kind=='dup':t=f"{coins[d['coins'][h['coins'][0]]]['id']} = {coins[d['coins'][h['coins'][1]]]['id']}"
                elif kind=='ask':t=f"{coins[d['coins'][h['coins'][0]]]['id']} ↔ {coins[d['coins'][h['coins'][1]]]['id']}"+(f"  ·  {h['why']}" if h['why'] else '')
                elif kind=='conflict':t=f"{coins[d['coins'][h['coins'][0]]]['id']} {'=' if h['said'] else '≠'} {coins[d['coins'][h['coins'][1]]]['id']}"
                elif kind=='check':t=f"{coins[d['coins'][h['coins'][0]]]['id']} ↔ {coins[d['coins'][h['coins'][1]]]['id']}  ·  {h['why']}"
                elif kind=='dies':t=f"{review.die_name(r,s,d['labels'][h['coin']])} = {review.die_name(r,s,h['to'])} ?  ·  {h['links']} strong link{'s' if h['links']!=1 else ''}"
                elif kind=='swap':t=coins[d['coins'][h['coin']]]['id']
                elif kind=='weak':t=f"{coins[d['coins'][h['coin']]]['id']}  ·  {review.die_name(r,s,d['labels'][h['coin']])}"
                elif kind=='new':t=coins[d['coins'][h['coin']]]['id']+('  in ' if h['placed'] else '  →  ')+review.die_name(r,s,h['to'])+('' if h['placed'] else ' ?')
                else:t=f"{coins[d['coins'][h['coin']]]['id']}  →  {review.die_name(r,s,h['to'])}"
                self.hints.insert('cat:'+kind,'end',iid=str(k),text=t);self.hint_full[str(k)]=t
            if kind=='weak':self.hints.insert('cat:weak','end',iid='weak:clear',text='✓ Clear this list')
        self.hint_fit()
        target=keep if keep is not None else self.current
        if target is None or target not in g:target=min(g,key=lambda l:review.die_name(r,s,l))
        if seen and self.view.get()=='dies' and self.result is seen[0]:
            _,s0,cur,sel,pin,multi,auto=seen;pos={i:k for k,i in enumerate(d['coins'])}
            if sel and all(i in pos for i in sel):
                sel=[pos[i] for i in sel];pin=pos.get(pin) if pin is not None else None;L=d['labels']
                if s0!=s:
                    if len(sel)==2:return self.show_pair(*sel)
                    if len(sel)==1 and not auto:self.show_die(L[sel[0]]);return self.select([sel[0]])
                elif target==cur and all(L[k]==target or k==pin for k in sel) and (pin is None or L[pin]!=target):
                    self.show_die(target,pin,draw=False);return self.select(sel,multi,auto)
        self.show_die(target)
    @study.whole
    def select(self,ks,multi=False,auto=False):
        """The coins being compared (first and last of ks); multi: chosen one by one with ⌘; auto: chosen by the app."""
        self.selected=list(ks);self.multi=multi;self.auto_first=auto;self.draw_gallery();self.compare()
    def show_pair(self,a,b):
        """Coins a and b together. In two dies: a is kept fixed on top (pinned) and the die of b is shown below it, so a can
        be compared with the other coins of that die too."""
        L=self.result['sides'][self.side.get()]['labels']
        if L[a]==L[b]:self.show_die(L[a],draw=False)
        else:self.show_die(L[b],a,draw=False)
        self.select([a,b]);self.see(b)
    def see(self,k):
        """Scroll the gallery to coin k."""
        try:
            n=self.members.index(k);cols=self.cols;total=max(1,float(self.gallery.cget('scrollregion').split()[3]))
            self.gallery.yview_moveto(max(0,(self.top+(n//cols)*162-120)/total))
        except (ValueError,AttributeError,IndexError):pass
    @study.whole
    def show_die(self,label,pin=None,draw=True):
        if hasattr(self,'view') and self.view.get()=='order':
            self.current=label;iid=f'die:{label}'
            if self.tree.exists(iid) and self.tree.selection()!=(iid,):self.tree.selection_set(iid)
            if self.tree.exists(iid):self.tree.see(iid)
            if self.old_on and not self.has_old(label):return self.old_order(False)
            (self.order if self.old_on else self.stage).show(label);return
        s=self.side.get();g=review.groups(self.result,s)
        if label not in g:                                 # its last coin just left the study
            if g:self.current=None;self.seen=None;self.refresh()
            return
        self.current=label;iid=f'die:{label}'
        if self.tree.exists(iid):self.tree.selection_set(iid);self.tree.see(iid)
        best=set(self.result['sides'][s].get('best',[]));coins=self.result['coins'];d_=self.result['sides'][s]
        self.pin=pin if pin is not None and pin not in g[label] else None;S=d_['scores']
        if self.pin is not None:self.members=sorted(g[label],key=lambda k:-S[self.pin][k])
        else:st=stages.stage_of(self.result,label,s);self.members=sorted(g[label],key=lambda k:(coins[d_['coins'][k]]['id'] not in best,st.get(coins[d_['coins'][k]]['id'],99)))          # the star first, then stage by stage
        self.selected=([self.pin] if self.pin is not None else [])+self.members[:1];self.multi=False;self.auto_first=True
        done=label in set(d_.get('checked',[]))
        self.die_title.set(f"{review.die_name(self.result,s,label)}  ·  {len(self.members)} coin{'s' if len(self.members)>1 else ''}"+('   ✓ checked' if done else ''))
        if draw:self.draw_gallery();self.compare()
    def pick_die(self,e=None):
        sel=self.tree.selection()
        if sel and sel[0].startswith('die:'):
            l=int(sel[0][4:])
            if l!=self.current:self.finding=[];self.show_die(l,self.pin if getattr(self,'pin_kept',False) else None)
    def find_coin(self):
        """Coins whose number or photo name contains the typed text, on the side shown; go to the first."""
        q=self.find_var.get().strip().lower()
        if not self.result or not q or self.find_hint:return
        if self.view.get()!='dies':self.view.set('dies');self.switch_view()
        s=self.side.get();d=self.result['sides'].get(s)
        if not d:return
        rank=self.coin_rank(q)
        hits=sorted((r,k) for k,i in enumerate(d['coins']) if (r:=rank(i)) is not None)
        self.find_hits=[k for _,k in hits];self.find_pos=0;self.find_side=s
        if not hits:
            self.find_arrows(False)
            other='rev' if s=='obv' else 'obv'
            n2=sum(1 for i in self.result['sides'][other]['coins'] if rank(i) is not None) if other in self.result['sides'] else 0
            self.status.set(f'No coin matching "{q}" on the {SIDE_NAME[s].lower()} side.'+(f' {n2} on the {SIDE_NAME[other].lower()} side: switch sides and press Return.' if n2 else ''));return
        self.find_arrows(len(hits)>1);self.find_go()
    def coin_rank(self,q):
        """How well a coin (index) fits the typed text: 0 best … 4, or None."""
        coins=self.result['coins'];q=q.strip().lower()
        def files(c):return [Path(p).stem.lower() for p in set(c.get('source',{}).values())|set(c.get('files',{}).values())]
        def rank(i):
            c=coins[i];n=c['id'].lower();digits=''.join(ch for ch in n if ch.isdigit())
            if n==q:return 0
            if q.isdigit() and digits.lstrip('0')==q.lstrip('0'):return 1        # 758 -> coin-00758
            if n.endswith(q):return 2
            if q in n:return 3
            if any(q in f for f in files(c)):return 4
            return None
        return rank
    def find_arrows(self,on):
        self.find_bar.set_count(None if not on else (self.find_pos+1,len(self.find_hits)))
    def find_step(self,step):
        if getattr(self,'find_hits',None):self.find_pos=(self.find_pos+step)%len(self.find_hits);self.find_go()
    def find_go(self):
        s=self.find_side
        if self.side.get()!=s:self.side.set(s);self.refresh()
        d=self.result['sides'][s];k=self.find_hits[self.find_pos]
        self.finding=[];self.show_die(d['labels'][k],draw=False);self.select([k]);self.see(k)
        cid=self.result['coins'][d['coins'][k]]['id'];n=len(self.find_hits)
        self.find_bar.set_count((self.find_pos+1,n) if n>1 else None);self.find_q=self.find_var.get()
        self.status.set(f"{cid} is in {review.die_name(self.result,s,d['labels'][k])}."+(f'  Match {self.find_pos+1} of {n}.' if n>1 else ''))
    HINT_TIPS={
     'ask':'Pairs you were not sure about, or that were put on the list for you to look at. Compare them and answer Same die or Different dies; an answered pair leaves the list.',
     'conflict':'You answered these pairs one way, but the dies are now the other way round: you said same die and they sit in two dies, or you said different and they sit in one. = means you said same die, ≠ different dies. Compare them and answer again; your new answer puts it right.',
     'weak':'Coins with a die of their own that match nothing in the study well, so there is nothing you need to do. Click one to see it next to the nearest coin, in case you know better. Clear this list when you have seen it.',
     'new':'A coin you just added. It was put into the group of the coin it matches best, or into a group of its own if nothing matched well. Compare the two and answer Same die or Different dies to confirm it.',
     'check':'Pairs that were put in one die without you looking: joined automatically by Accept strong matches, or in a folder named "same obv die …" / "same rev die …". Compare the two and answer Same die or Different dies; an answered pair leaves this list.',
     'dies':'Two dies whose coins match each other as strongly as coins of one die usually do. They may be one and the same die. The pair shown is their strongest link: Same die offers to merge the two dies, Different dies keeps them apart and the question is not asked again.',
     'split':'These coins were put together as struck by one die, but one pair of them looks only a little alike. They may really come from two different dies. Compare the pair: Same die or Different dies.',
     'missed':'This coin looks very much like a coin in another group, almost as much as like its own group. It may belong there. Compare the two: Same die moves it, Different dies leaves it.',
     'coin':'This coin is alone in its group (a singleton), but it looks fairly like a coin in another group. Compare the two: Same die adds it to that group, Different dies keeps it alone.',
     'dup':'These two photos are almost identical on both sides. They are probably the same coin, photographed or sold twice. Same specimen counts it once.',
     'swap':'When it was checked, this photo matched the others better with its two sides swapped. The photo may show the back where the front should be. Click the coin and answer on the right: Yes takes it off this list, No lets you fix it.'}
    def hint_tip(self,e):
        it=self.hints.identify_row(e.y);kind=it[4:] if it.startswith('cat:') else None          # description on the category title only; coin rows stay clear
        t=getattr(self,'_htip',None)
        if t and t.kind==kind:return
        if t:t.leave();self._htip=None
        if kind:
            t=Tooltip.__new__(Tooltip);t.w=self.hints;t.text=self.HINT_TIPS[kind];t.job=None;t.tip=None;t.kind=kind
            bx=self.hints.bbox(it);t.at=(self.hints.winfo_rootx()+20,self.hints.winfo_rooty()+(bx[1]+bx[3] if bx else 0)+4)
            self._htip=t;t.enter()
    def hint_click(self,e):
        it=self.hints.identify_row(e.y)
        if it.startswith('cat:'):
            if 'indicator' not in self.hints.identify_element(e.x,e.y):
                on=not self.hints.item(it,'open');self.hints.item(it,open=on);self.hints.focus(it);self.hint_fold(on)
            return
        self.pick_hint()
    def set_badge(self,n):
        """Count as a small rounded grey badge next to TO REVIEW, as in Mail's sidebar."""
        c=self.hint_badge;c.delete('all')
        if not n:c.configure(width=1);return
        from tkinter import font as tkfont
        t=f'{n:,}';f=(F_SMALL[0],F_SMALL[1],'bold');w=tkfont.Font(font=f).measure(t)+14;h=18;S=4
        bg=tuple(v//257 for v in c.winfo_rgb(SIDE))
        im=Image.new('RGB',(w*S,h*S),bg);ImageDraw.Draw(im).rounded_rectangle((0,0,w*S-1,h*S-1),radius=h*S//2,fill=(214,214,220))
        c.img=ImageTk.PhotoImage(im.resize((w,h),Image.LANCZOS));c.configure(width=w);c.create_image(0,0,image=c.img,anchor='nw')
        c.create_text(w/2,h/2,text=t,font=f,fill='#5a5a60')
    def hint_fit(self):
        """Shorten the rows of To Review to the width of the list, in the middle of long names, never in the number at the end.
        A reason that does not fit is left out; the note below the list has the whole text of the chosen row."""
        from tkinter import font as tkfont
        room=self.hints.winfo_width()-46;m=tkfont.Font(font=F_BODY).measure
        if room<80:return
        for iid,full in getattr(self,'hint_full',{}).items():
            if not self.hints.exists(iid):continue
            t=full
            if m(t)>room:
                name,dot,why=full.partition('  ·  ');name=re.sub(r'  \(\d+ left\)$','',name);t=name
                # names that start alike (coin-03604 ↔ coin-03588): say the common part once, then not at all
                x=re.match(r'^(.*?)((\D+)\d\S*)( ↔ | = | ≠ )\3(\d\S*)$',name)
                if x:
                    t=x[1]+x[2]+x[4]+x[5]
                    if m(t)>room:t=x[1]+x[2][len(x[3]):]+x[4]+x[5]
                    name=t
                parts=re.split(r'( ↔ |  →  | = | ≠ |:  )',name)
                while m(''.join(parts))>room:
                    # auction names give way first (down to 'Sale…26)'), a catalogue number like coin-00550 only when it must
                    long=[j for j in range(0,len(parts),2) if (' ' in full.split('  ·  ')[0] and len(parts[j].replace('…',''))>8 and not re.fullmatch(r'[\w.]*-?\d+',parts[j].replace('…','')))] or [j for j in range(0,len(parts),2) if len(parts[j].replace('…',''))>7]
                    if not long:break
                    k=max(long,key=lambda j:m(parts[j]));x=parts[k].replace('…','')
                    c=len(x)*6//10;parts[k]=x[:c-1].rstrip()+'…'+x[c:].lstrip()
                t=''.join(parts)
            if self.hints.item(iid,'text')!=t:self.hints.item(iid,text=t)
    def hint_say(self,iid):
        """The whole text of the chosen row, wrapped, when the row itself had no room for it."""
        t=getattr(self,'hint_full',{}).get(iid,'') if iid else ''
        if t and self.hints.exists(iid) and self.hints.item(iid,'text')!=t:
            name,dot,why=t.partition('  ·  ');self.hint_note.configure(text=name.replace(' ↔ ',' ↔\n')+('\n'+why[:1].upper()+why[1:] if why else ''),wraplength=max(200,self.left.winfo_width()-32))
            if self.hints.winfo_manager():self.hint_note.pack(fill='x',pady=(6,0),after=self.hints)
        else:self.hint_note.pack_forget()
    def hint_fold(self,on):
        it=self.hints.focus()
        if it.startswith('cat:'):
            self.hint_open=getattr(self,'hint_open',set());(self.hint_open.add if on else self.hint_open.discard)(it[4:])
    def pick_hint(self,e=None):
        sel=self.hints.selection()
        if not sel or sel[0]=='none':return
        if sel[0].startswith('cat:'):self.hints.selection_remove(sel[0]);return
        if sel[0]=='weak:clear':return self.clear_weak()
        self.hint_say(sel[0]);h=self.hint_list[int(sel[0])];lab=self.result['sides'][self.side.get()]['labels'];self.finding=[];self.pin_kept=False
        a,b=h['coins']
        if h['kind']=='swap':
            self.show_die(lab[a],draw=False);self.select([a]);self.see(a)
            self.status.set('When it was checked, this coin matched the others better with its two sides swapped. Answer on the right.');return
        if h['kind']=='dies':a,b=b,a             # the smaller die's coin is kept on top, the bigger die shown below it
        self.show_pair(a,b)
        if h['kind']=='conflict':
            dn=lambda k:review.die_name(self.result,self.side.get(),lab[k])
            self.status.set((f'You answered same die, but they are now in {dn(a)} and {dn(b)}.' if h['said'] else f'You answered different dies, but both are now in {dn(a)}.')+' Answer again and the dies follow your answer.')
    def clear_weak(self):
        if not self.idle():return
        s=self.side.get();d=self.result['sides'][s];ids=[review._ids(self.result,s,h['coin']) for h in self.hint_list if h['kind']=='weak']
        self.remember('clearing the “No match found” list');d['alone_ok']=sorted(set(d.get('alone_ok',[]))|set(ids));self.save();self.refresh(keep=self.current)
        self.status.set(f'Saved. {len(ids)} coins without a match taken off the list; each keeps its own die. ⌘Z brings the list back.')
    THUMB=112
    def pair_loop(self):
        """Background thread that lines up the pairs looked at, one after the other (a new thread for each kept more memory)."""
        while True:
            try:self.pair_jobs.get()()
            except Exception:log_error()
    def thumb_loop(self):
        """Background thread: cuts the small coin pictures out of the photos, those in view first."""
        while True:
            with self.thumb_cv:
                while not self.thumb_jobs:self.thumb_cv.wait()
                token,key,r=self.thumb_jobs.pop(0)
            s,k=key
            try:
                im=study.crop(r,r['sides'][s]['coins'][k],s)[0];h,w=im.shape[:2];f=min(self.THUMB/w,self.THUMB/h)
                im=cv2.cvtColor(cv2.resize(im,(max(1,int(w*f)),max(1,int(h*f))),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2RGB)
            except Exception:log_error();im=None
            self.q.put(('thumb',token,key,im))
    def thumb_ready(self,token,key,im):
        if token is not self.thumbs.get('token'):return        # the photos changed meanwhile, or another study is open
        im=self.thumbs[key]=ImageTk.PhotoImage(Image.fromarray(im)) if im is not None else False
        if im and key[0]==self.side.get():self.gallery.itemconfigure(f'im{key[1]}',image=im);self.gallery.delete(f'ph{key[1]}')
    def thumb_order(self,want=None):
        """What the background thread does next: the pictures missing in the gallery, nearest to what is in view first."""
        with self.thumb_cv:
            if want is not None:self.thumb_jobs=want
            if not self.thumb_jobs:return
            c=self.gallery;y=c.canvasy(c.winfo_height()/2);self.thumb_jobs.sort(key=lambda j:abs(self.tile_y.get(j[1][1],0)+80-y));self.thumb_cv.notify_all()
    def crop(self,k):
        s=self.side.get();key=(s,k)
        if key not in self.crops:
            i=self.result['sides'][s]['coins'][k]
            try:self.crops[key]=study.crop(self.result,i,s)[0]
            except (OSError,ValueError):return no_photo()          # moved in Finder, or damaged: the page still opens, and follow_moved looks for it
            if len(self.crops)>40:self.crops.pop(next(iter(self.crops)))
        return self.crops[key]
    def draw_gallery(self):
        c=self.gallery;c.delete('all')
        if not self.result or self.current is None:return
        s=self.side.get();d=self.result['sides'][s];coins=self.result['coins'];S=d['scores'];cid=lambda k:coins[d['coins'][k]]['id']
        self.seen=(self.result,s,self.current,[d['coins'][k] for k in self.selected],d['coins'][self.pin] if self.pin is not None else None,self.multi,self.auto_first)
        best=set(d.get('best',[]));acting=set(self.acting())
        w=max(1,c.winfo_width());tile=132;cols=self.cols=max(1,w//tile)
        anchor=self.selected[0] if self.selected else None
        twice={x for q in coins if q.get('same_coin_as') and not q.get('removed') for x in (q['id'],q['same_coin_as'])};want=[];self.tile_y={}
        token=self.thumbs.setdefault('token',object())      # the thread gets this, never the pictures: Tk pictures may only be freed by the main thread
        st=stages.stage_of(self.result,self.current,s)
        if len(set(st.values()))<2:st={}          # all its coins of one stage: nothing to tell apart
        def draw(k,x,y):
            im=self.thumbs.get((s,k));sel=k in self.selected;tag=(f'k{k}',)
            c.create_rectangle(x-3,y-3,x+118,y+146,outline=ACCENT if sel else LINE,width=3 if k in acting else 1.5 if sel else 1,fill='#eaf3ff' if k in acting else BG,tags=tag)
            self.tile_y[k]=y
            if im is None:want.append((token,(s,k),self.result));c.create_oval(x+8,y+8,x+108,y+108,fill='#f0f0f3',outline='',tags=tag+(f'ph{k}',))
            c.create_image(x+2,y+2,image=im or '',anchor='nw',tags=tag+(f'im{k}',))
            on=cid(k) in best
            if on or sel:        # ★ the best example of its die; click it to mark or unmark
                c.create_text(x+7,y+4,text='★' if on else '☆',fill='#f5a623' if on else '#8e8e93',font=(F_DIE[0],F_DIE[1]+2),anchor='nw',tags=(f'star{k}',))
                c.tag_bind(f'star{k}','<Button-1>',lambda e,k=k:self.toggle_best(k));c.tag_bind(f'star{k}','<Enter>',lambda e,k=k:self.star_tip(e,k));c.tag_bind(f'star{k}','<Leave>',lambda e:self.star_tip(None))
            if cid(k) in st:c.create_oval(x+97,y+1,x+114,y+18,fill=stageview.STAGE[st[cid(k)]%7],outline=BG,tags=tag);c.create_text(x+105.5,y+9.5,text=str(st[cid(k)]+1),fill='white',font=F_TILE,tags=tag)
            co=coins[d['coins'][k]];name=cid(k)+('  ⇄' if co.get('swapped') else '')+('  ⧉' if co['id'] in twice else '')
            c.create_text(x+57,y+124,text=name if len(name)<18 else name[:16]+'…',fill=TEXT,font=F_TILE,tags=tag)
            if anchor is not None and k!=anchor:c.create_text(x+57,y+139,text=f'{S[anchor][k]:.0f} matches' if S[anchor][k]>0 else 'not compared',fill=MUTED,font=F_TILE2,tags=tag)
            c.tag_bind(f'k{k}','<Command-Button-1>',lambda e,k=k:self.click(k,True))
            for ev in ('<Button-2>','<Button-3>','<Control-Button-1>'):c.tag_bind(f'k{k}',ev,lambda e,k=k:self.right_click(k,e))
        self.top=0;L=d['labels']
        if self.pin is not None:
            # the coin kept fixed: every coin clicked below is compared with it
            p=self.pin;band=c.create_rectangle(0,0,w,176,fill='#f2f2f7',outline='');draw(p,12,14)
            here,own=review.die_name(self.result,s,self.current),review.die_name(self.result,s,L[p]);m=max(self.members,key=lambda k:S[p][k]);v=float(S[p][m]);many=len(self.members)>1
            kind,_,to,nv,off=review.level(self.result,s,p,self.current);nd=review.die_name(self.result,s,to) if to is not None else ''
            level,say={'strong':('Strong match',f'Almost certainly {here}.'),'possible':('Possible match','Look closely.'),'weak':('Weak match',f'Probably not {here}.'),
                       'none':('No real match','Nothing in the study may fit it; this is only a die to compare with.' if getattr(self,'pin_kept',False) else f'{here} is only shown because it is the nearest die.')}[kind]
            if off:say='In this study, different dies often match this well too, so look closely.'
            elif to is not None and kind!='none':say+=f' The next best die, {nd}, has {nv:.0f}.' if v>=nv else f' {nd} fits better, with {nv:.0f}.'
            h_=c.create_text(150,14,anchor='nw',width=max(120,w-170),fill=TEXT,font=F_HEAD,text=f'Does {cid(p)} belong to {here}?')
            h_=c.create_text(150,c.bbox(h_)[3]+6,anchor='nw',width=max(120,w-170),fill='#1e7e34' if kind=='strong' else TEXT if kind=='possible' else WARN,font=F_HEAD,text=f'{level}: {v:.0f}' if v>0 else 'Not compared')
            h_=c.create_text(150,c.bbox(h_)[3]+4,anchor='nw',width=max(120,w-170),fill=MUTED,font=F_BODY,
                text=(f'{say} Its best match here is {cid(m)}. ' if v>0 else '')+f'The coin is in {own} now.'+(' Click the coins below to compare it with each, best match first.' if many else ''))
            y_=max(150,c.bbox(h_)[3]+4);c.coords(band,0,0,w,y_+26);self.top=y_+38      # the box grows with its text
            c.create_text(150,y_,anchor='nw',text='✕ Stop comparing with it',fill=ACCENT,font=F_SMALL,tags=('unpin',));c.tag_bind('unpin','<Button-1>',lambda e:self.unpin())
        for n,k in enumerate(self.members):
            draw(k,(n%cols)*tile+6,self.top+(n//cols)*(tile+30)+6)
            c.tag_bind(f'k{k}','<Button-1>',lambda e,k=k:self.click(k,False));c.tag_bind(f'k{k}','<Double-Button-1>',lambda e,k=k:self.anchor(k))
        c.configure(scrollregion=(0,0,w,self.top+((len(self.members)-1)//cols+1)*(tile+30)+10));self.thumb_order(want)
        note=any(p.get('whole') for p in stages.places(stages.entry(self.result,self.current,side=s)))
        self.hint_line.set((('This die was re-engraved. ' if note else '')+'The numbers on the coins are its stages, 1 is the oldest.\n' if st else '')+self.next_step())
    def next_step(self):
        """One line above the coins: what to do next."""
        n=len(self.acting());left=sum(h.get('left',1) for h in self.hint_list if h['kind']!='weak')
        if self.multi and n>1:return f'{n} coins chosen  ·  Actions works on all of them'
        if self.pin is not None:return 'Compare the coin on top with the coins of this die, then answer on the right.'
        if len(self.selected)>1:return 'Same die or different dies? Answer on the right  ·  or click another coin'
        ns=getattr(self,'n_strong',0)
        if ns:return f"Next: look through {ns} strong match{'es' if ns!=1 else ''} with Accept {ns} strong…, bottom left  ·  or click a coin"
        if left:return f"Next: {left} thing{'s' if left!=1 else ''} to check in To Review, bottom left  ·  or click a coin"
        return 'Click a coin to compare it with the first one  ·  ⌘-click to choose several'
    def star_tip(self,e,k=None):
        t=getattr(self,'_stip',None)
        if t:t.leave();self._stip=None
        if e is None:self.gallery.configure(cursor='');return
        self.gallery.configure(cursor=widgets.HAND);t=Tooltip.__new__(Tooltip);t.w=self.gallery;t.job=None;t.tip=None;t.at=(e.x_root+10,e.y_root+14)
        t.text='The best-looking example of this die: shown first, and used as the picture of the die in Links. Click to mark or unmark.';self._stip=t;t.enter()
    def click(self,k,add):
        """Click: compare with the first selected coin; click a selected coin to deselect it. Double-click: start from this coin.
        ⌘-click: choose several (a first coin the app chose by itself is not one of them)."""
        if add:
            if not self.multi and self.auto_first and self.pin is None:self.selected=self.selected[1:]
            if k in self.selected and k!=self.pin:self.selected.remove(k)
            elif k!=self.pin:self.selected.append(k)
            return self.select(self.selected,True)
        if self.pin is not None:return self.select([self.pin,k])
        if self.multi:return self.select([self.selected[0],k] if self.selected and k!=self.selected[0] else [k])
        if k in self.selected:self.selected.remove(k);return self.select(self.selected)
        if not self.selected:return self.select([k])
        self.select([self.selected[0],k],auto=self.auto_first)
    def acting(self):
        """The coins a menu command works on: those ⌘-clicked, or else the last one clicked."""
        return [k for k in self.selected if k!=self.pin] if self.multi else self.selected[-1:]
    def right_click(self,k,e):
        if k not in self.acting():
            if k==self.pin:self.selected=[x for x in self.selected if x!=k]+[k];self.multi=False;self.draw_gallery()
            else:self.click(k,False)
            if k not in self.acting():self.select([k])
        self.fill_coin_menu();self.coin_menu.tk_popup(e.x_root,e.y_root);return 'break'
    def unpin(self):
        self.pin_kept=False;self.finding=[];self.show_die(self.current)
    def step_list(self):
        """The coins ‹ › go through: the shown die without the first coin, best match with it first."""
        if not self.result or not self.selected or self.current is None:return []
        a=self.selected[0];S=self.result['sides'][self.side.get()]['scores'];return sorted((k for k in self.members if k!=a),key=lambda k:-S[a][k])
    def step(self,n):
        o=self.step_list()
        if not o:return
        a,b=self.selected[0],self.selected[-1];i=o.index(b) if b in o and len(self.selected)>1 else (-1 if n>0 else 0)
        k=o[(i+n)%len(o)];self.select([a,k],auto=self.auto_first);self.see(k)
    def anchor(self,k):
        if self.pin is None:self.select([k])
    # viewer
    def file_title(self,i,s):
        """The coin's photo file name without its extension (.jpg), as it is in Finder (':' in a name shows there as '/')."""
        c=self.result['coins'][i];p=c.get('source',{}).get(s) or c.get('files',{}).get('photo')
        return Path(p).stem if p else c['id']
    def set_title(self,first,second=None):
        self.pair_title.set(first);self.pair_title2.set(second or '')
        for b in self.boxes:b.show()
        two=bool(second);self.pair_arrow.configure(foreground=TEXT if two else '#c9c9cf')
        ask=not two and bool(first) and self.swap_asked()
        want=self.cmp if two else self.swap_q if ask else None
        if any((w is want)!=bool(w.winfo_manager()) for w in (self.cmp,self.swap_q)):
            for w in (self.cmp,self.swap_q,self.pair_note):w.pack_forget()
            if want:want.pack(side='bottom',fill='x',pady=(0,14),before=self.viewer)
            self.right.update_idletasks();self.fit_viewer()
        if not two and first and not ask:self.pair_note.pack(pady=(4,0))
        elif not two:self.pair_note.pack_forget()
    def swap_asked(self):
        """True when the one coin shown is in To Review as 'Sides swapped?'."""
        d=self.result['sides'][self.side.get()]
        if len(self.selected)!=1 or self.selected[0]>=len(d['coins']):return False
        c=self.result['coins'][d['coins'][self.selected[0]]]
        if c.get('swapped') or c['id'] not in self.result.get('swap_suggest',[]):return False
        me,no=(SIDE_NAME[x].lower() for x in (self.side.get(),OTHER_SIDE[self.side.get()]))
        self.swap_ask.set(f'Is this the {me}?');self.sides_ok.configure(text=f'✓ Yes, {me}');self.sides_no.configure(text=f'✗ No, it’s the {no}…')
        self.swap_text.set('The coin matched the others better with its two sides swapped, so they may be swapped in the photo.');return True
    def sides_right(self):
        """The user looked: the photo has its sides the right way round, so the question is not asked again."""
        if not self.idle() or not self.swap_asked():return
        cid=self.result['coins'][self.result['sides'][self.side.get()]['coins'][self.selected[0]]]['id']
        self.remember(f'“sides are correct” for {cid}');self.result['swap_suggest']=[x for x in self.result['swap_suggest'] if x!=cid]
        self.save();self.refresh(keep=self.current);self.status.set(f'Saved. The sides of {cid} are correct. It is off the list.')
    def coin_matches(self,q):
        """Coins (index in the study) whose number or photo name fits the typed text, best first."""
        r=self.result;q=q.strip()
        if not r or not q:return []
        on=set().union(*(set(d['coins']) for d in r['sides'].values()));rank=self.coin_rank(q)
        h=sorted((k,r['coins'][i]['id'],i) for i in on if not r['coins'][i].get('removed') and (k:=rank(i)) is not None)
        if h and h[0][0]<2:h=[x for x in h if x[0]<2]
        return [i for _,_,i in h]
    def set_coin(self,n,i):
        """Put coin i (index in the study) in the First (0) or Second (1) box."""
        if not self.result or not self.idle():return
        d=self.result['sides'][self.side.get()];now=[d['coins'][k] for k in self.selected];pair=[now[0] if now else None,now[-1] if len(now)>1 else None];pair[n]=i;a,b=pair
        cid=lambda x:self.result['coins'][x]['id'];S=self.result['sides']
        if a is None or b is None:
            x=a if a is not None else b;s=self.side.get()
            if x not in S[s]['coins']:s=OTHER_SIDE[s];self.side.set(s);self.seen=None;self.refresh()
            k=S[s]['coins'].index(x);self.finding=[];self.pin_kept=False;self.show_die(S[s]['labels'][k],draw=False);self.select([k]);self.see(k);return
        if a==b:self.status.set(f'{cid(a)} is in both boxes. Choose another coin for one of them.');return
        if not any(a in x['coins'] and b in x['coins'] for x in S.values()):self.status.set(f'{cid(a)} and {cid(b)} have no side in common in this study.');return
        self.open_coins(a,b)
    def compare(self):
        self.stop_blink();self.align_id+=1;aid=self.align_id;self.pair=None;self.view_pair=None
        s=self.side.get();d=self.result['sides'][s];coins=self.result['coins']
        sel=self.selected;o=self.step_list()
        for x in (self.prev_btn,self.next_btn):x.configure(state='normal' if o else 'disabled')
        self.step_text.set((f'Coin {o.index(sel[-1])+1} of {len(o)} in ' if len(sel)>1 and sel[-1] in o else f'{len(o)} other coin{"s" if len(o)!=1 else ""} in ')+review.die_name(self.result,s,self.current)+', best match first' if o else 'No other coin in this die')
        if not sel:self.viewer.delete('all');self.set_title('');self.pair_info.set('');self.buttons();self.draw_big();return
        a=sel[0];b=sel[-1] if len(sel)>1 else None
        ida=coins[d['coins'][a]]['id']
        if b is None:
            self.set_title(self.file_title(d['coins'][a],s));self.pair_info.set('');self.pair=(a,None,None,0);self.render();return
        idb=coins[d['coins'][b]]['id']
        self.set_title(self.file_title(d['coins'][a],s),self.file_title(d['coins'][b],s))
        hand=self.hand_fit(s,ida,idb)
        if hand is not None:                               # lined up by hand earlier: use that
            try:q=align.agreement(self.crop(a),self.crop(b),hand)
            except Exception:q=None
            self.pair=(a,b,hand,0,q,'hand');self.render();return
        fit=self.fits.get((s,ida,idb))                     # lined up a moment ago
        if fit is not None:self.pair=(a,b)+fit;self.render();return
        self.pair=(a,b,None,None);self.render()
        r=self.result
        def work():
            # a long job (adding coins, a new study…) holds the GPU: show the pair unaligned rather than wait minutes
            if aid!=self.align_id:return
            if not features.GPU.acquire(timeout=2):self.q.put(('aligned',aid,(a,b,None,-1)));return
            q=None;how='auto';keep=True
            try:
                if aid!=self.align_id:return               # you have moved on to another pair meanwhile
                try:M,n=match.alignment(study.feats(r,d['coins'][a],s),study.feats(r,d['coins'][b],s))
                except OSError:raise
                except Exception:log_error();M,n=None,0
                A=study.crop(r,d['coins'][a],s)[0];B=study.crop(r,d['coins'][b],s)[0]
                M,q,how=align.best_fit(A,B,M,careful=aid==self.align_id,say=lambda K:self.q.put(('careful',aid,(a,b,K,n,None,'wait'))))
                keep=aid==self.align_id
            except Exception:log_error();M,n,keep=None,0,False
            finally:features.GPU.release()
            self.q.put(('aligned',aid,(a,b,M,n,q,how),(s,ida,idb) if keep else None))
        self.pair_jobs.put(work)
    def hand_fit(self,s,ida,idb):
        """Matrix laying coin idb on coin ida, if this pair was lined up by hand (either way round)."""
        al=self.result.get('alignments',{});M=al.get(f'{s}|{ida}|{idb}')
        if M is not None:return np.array(M,np.float64)
        M=al.get(f'{s}|{idb}|{ida}')
        return None if M is None else cv2.invertAffineTransform(np.array(M,np.float64))
    def line_up_by_hand(self):
        """Both coins side by side: click a detail on the left coin, then the same detail on the right one; two or more
        such pairs line the right coin up on the left one."""
        if not self.pair or len(self.pair)<2 or self.pair[1] is None:self.status.set('Select two coins to compare first.');return
        a,b=self.pair[0],self.pair[1];s=self.side.get();d=self.result['sides'][s];coins=self.result['coins']
        ida,idb=coins[d['coins'][a]]['id'],coins[d['coins'][b]]['id'];A,B=self.crop(a),self.crop(b)
        V=420;k=V/A.shape[0];pts=[[],[]];cols=['#ff3b30','#0a84ff','#34c759','#ff9500','#af52de','#5ac8fa','#ffcc00','#ff2d55']
        w=tk.Toplevel(self.root);w.title('Line up by hand');w.configure(bg=BG);w.transient(self.root)
        f=ttk.Frame(w,padding=16);f.pack(fill='both',expand=True)
        ttk.Label(f,text=f'{ida}   ·   {idb}',style='Die.TLabel').pack(anchor='w')
        tip=tk.StringVar();ttk.Label(f,textvariable=tip,style='Muted.TLabel',wraplength=2*V+20,justify='left').pack(anchor='w',pady=(4,8))
        row=tk.Frame(f,bg=BG);row.pack()
        cv=[tk.Canvas(row,width=V,height=V,bg=BG,highlightthickness=1,highlightbackground=LINE,cursor='crosshair') for _ in range(2)]
        cv[0].pack(side='left',padx=(0,12));cv[1].pack(side='left')
        imgs=[photo(A,V),photo(B,V)]
        for c,im in zip(cv,imgs):c.create_image(V/2,V/2,image=im)
        w._imgs=imgs
        def draw():
            for side in (0,1):
                cv[side].delete('pt')
                for n,(x,y) in enumerate(pts[side]):
                    c=cols[n%len(cols)];cv[side].create_oval(x*k-7,y*k-7,x*k+7,y*k+7,outline=c,width=3,tags='pt')
                    cv[side].create_text(x*k+13,y*k-11,text=str(n+1),fill=c,font=F_SECTION,tags='pt')
            n0,n1=len(pts[0]),len(pts[1]);pairs=min(n0,n1)
            tip.set((f'Click point {n0+1} on the LEFT coin: a sharp detail you can find on both (a dot, the end of a letter, a die crack).' if n0==n1 else
                     f'Now click the same detail (point {n0}) on the RIGHT coin.')+f'   ·   {pairs} pair{"s" if pairs!=1 else ""} set; 2 are enough, 3 or more spread around the coin are better.')
            ok.configure(state='normal' if pairs>=2 and n0==n1 else 'disabled')
        def click(side,e):
            if (side==0 and len(pts[0])!=len(pts[1])) or (side==1 and len(pts[1])>=len(pts[0])):return
            pts[side].append((e.x/k,e.y/k));draw()
        for side in (0,1):cv[side].bind('<Button-1>',lambda e,side=side:click(side,e))
        def undo():
            side=0 if len(pts[0])>len(pts[1]) else 1
            if pts[side]:pts[side].pop()
            elif pts[0]:pts[0].pop()
            draw()
        def apply():
            M=align.fit_points(pts[0],pts[1])
            if M is None:tip.set('Those points do not give a fit. Undo the last points and try sharper details.');return
            M=align.near(A,B,M,[x[0] for k in ((s,ida,idb),) if (x:=self.fits.get(k))])      # clicked points are never exact
            if not self.idle():return
            self.remember(f'lining up {ida} and {idb} by hand');self.result.setdefault('alignments',{})[f'{s}|{ida}|{idb}']=np.round(M,5).tolist();self.result['alignments'].pop(f'{s}|{idb}|{ida}',None)
            w.destroy();self.save();self.mode.set('Overlay');self.align_id+=1
            self.pair=(a,b,M,0,align.agreement(A,B,M),'hand');self.render();self.status.set(f'Saved. {ida} and {idb} lined up by hand.')
        def forget():
            self.remember(f'the automatic line-up of {ida} and {idb}');al=self.result.get('alignments',{});al.pop(f'{s}|{ida}|{idb}',None);al.pop(f'{s}|{idb}|{ida}',None)
            w.destroy();self.save();self.compare();self.status.set('Saved. Back to the automatic alignment for this pair.')
        bb=ttk.Frame(f);bb.pack(fill='x',pady=(10,0))
        ok=ttk.Button(bb,text='Line them up',command=apply,default='active');ok.pack(side='right')
        ttk.Button(bb,text='Cancel',command=w.destroy).pack(side='right',padx=6)
        ttk.Button(bb,text='Undo last point',command=undo).pack(side='left')
        if self.hand_fit(s,ida,idb) is not None:ttk.Button(bb,text='Use automatic alignment again',command=forget).pack(side='left',padx=6)
        w.bind('<Escape>',lambda e:w.destroy());w.bind('<Command-z>',lambda e:undo());draw();w.grab_set()
        self.hand_win=dict(win=w,pts=pts,click=click,apply=apply,canvas=cv,k=k)
    @study.whole
    def render(self):
        self.stop_blink();self.blink_imgs=None;self.modes.draw()
        if (self.mode.get()=='Overlay')!=bool(self.slider.winfo_manager()):
            if self.mode.get()=='Overlay':self.slider.pack(fill='x',pady=(8,0),before=self.info_label)
            else:self.slider.pack_forget()
        v=self.viewer;v.delete('all')
        if not self.pair:return
        a,b,M,n=self.pair[:4];q=self.pair[4] if len(self.pair)>4 else None;how=self.pair[5] if len(self.pair)>5 else None
        s=self.side.get();d=self.result['sides'][s]
        self.buttons()
        A=self.crop(a);W,H=int(v['width']),int(v['height']);m=10;size=(W-2*m,H-2*m);cx,cy=W//2,H//2
        if b is None:self.view_pair=(A,None,False);self.vimg=photo(A,size);v.create_image(cx,cy,image=self.vimg);self.draw_big();return
        B=self.crop(b)
        if M is not None:
            # Work on a larger white canvas so a bigger or off-centre flan is never cut off at the frame.
            pad=int(A.shape[0]*.2);A=cv2.copyMakeBorder(A,pad,pad,pad,pad,cv2.BORDER_CONSTANT,value=(255,255,255))
            Mp=np.array(M,float).copy();Mp[:,2]+=pad
            B=cv2.warpAffine(B,Mp,(A.shape[1],A.shape[0]),borderValue=(255,255,255))
            # Trim the padding back to the area either coin covers, so the pair fills the frame without clipping.
            ink=(A.min(2)<245)|(B.min(2)<245);ys,xs=np.nonzero(ink)
            if len(xs):
                x0,x1,y0,y1=xs.min(),xs.max()+1,ys.min(),ys.max()+1;c=((x0+x1)/2,(y0+y1)/2);r=max(x1-x0,y1-y0)/2
                x0,y0=int(max(0,c[0]-r)),int(max(0,c[1]-r));x1,y1=int(min(A.shape[1],c[0]+r)),int(min(A.shape[0],c[1]+r))
                A,B=A[y0:y1,x0:x1],B[y0:y1,x0:x1]
        self.view_pair=(A,B,M is not None);mode=self.mode.get()
        if mode=='Side by side' or M is None:
            both=np.full((A.shape[0],A.shape[1]*2+20,3),255,np.uint8);both[:,:A.shape[1]]=A;both[:,A.shape[1]+20:]=B
            self.vimg=photo(both,size)
        elif mode=='Overlay':
            t=self.alpha.get()/100;self.vimg=photo(cv2.addWeighted(A,1-t,B,t,0),size)
        else:
            # both pictures are made once; blinking then only swaps them (no re-drawing, the window stays responsive)
            self.blink_imgs=(photo(A,size),photo(B,size));self.vimg=self.blink_imgs[1 if getattr(self,'blink_on',False) else 0]
            self.blink=self.root.after(600,self.toggle_blink)
        self.vitem=v.create_image(cx,cy,image=self.vimg)
        score=d['scores'][a][b]
        same=d['labels'][a]==d['labels'][b]
        fit={'hand':' · lined up by hand','auto':' · lined up','wait':' · lined up roughly, checking…',
             'rough':'\nLined up by the design. The fine details do not fit closely, which usually means different dies, or worn coins.',
             'unsure':'\nNot sure these are lined up right. If they are not, use Line up by hand.'}.get(how,'') if M is not None else (
             ' · lining up…' if n is None else ' · not lined up while the app is busy, shown side by side' if n==-1 else ' · could not be lined up, shown side by side')
        info=(f'{score:.0f} consistent matches' if score else 'Not compared in detail (large study)')+((' · same die, re-engraved' if stages.between(self.result,s,d['labels'][a],*(self.result['coins'][d['coins'][k]]['id'] for k in (a,b))) else ' · same die in this study') if same else ' · different dies in this study')+fit
        if len(self.selected)>2:info=info.split('\n')[0]+f'\n{len(self.selected)} coins selected: the first and the last are shown. Same specimen marks all of them.'
        self.pair_info.set(info)
        v=review.verdicts(self.result,s).get(frozenset((self.result['coins'][d['coins'][a]]['id'],self.result['coins'][d['coins'][b]]['id'])))
        if v is not None:self.pair_info.set(self.pair_info.get()+('\nYou marked: same die.' if v else '\nYou marked: different dies.'))
        self.draw_big()
    def buttons(self):
        """State and names of the decision buttons for the coins selected."""
        s=self.side.get();d=self.result['sides'][s];ids=[self.result['coins'][d['coins'][k]]['id'] for k in self.selected];two=len(ids)>=2;many=len(ids)>2;blue=None
        self.one_coin=two and len({review.same_group(self.result,c)[0] for c in ids})==1
        asked=len(ids)==2 and any(set(q['coins'])==set(ids) for q in d.get('ask',[])) and frozenset(ids) not in review.verdicts(self.result,s)
        if self.one_coin:blue=self.dup_btn
        elif asked:blue=self.ask_btn
        elif len(ids)==2:said=review.verdicts(self.result,s).get(frozenset(ids));blue=self.same_btn if said is True else self.diff_btn if said is False else None      # the answer given before
        lab=d['labels'];noted=len(ids)==2 and not self.one_coin and lab[self.selected[0]]==lab[self.selected[1]] and stages.between(self.result,s,lab[self.selected[0]],*ids)
        for w,on,txt in ((self.recut_btn,two and not many and not self.one_coin,'Re-engraved: before and after…' if noted else 'Same die, re-engraved…'),(self.same_btn,two and not many,'✓ Same die'),(self.diff_btn,two and not many,'✗ Different dies'),
                         (self.dup_btn,two,'Not the same specimen' if self.one_coin else f'Same specimen ({len(ids)} photos)' if many else 'Same specimen'),(self.ask_btn,two and not many,'On the list: take it off' if asked else 'Not sure, ask later')):
            want=dict(state='normal' if on else 'disabled',default='active' if w is blue else 'normal',text=txt)
            # only touch a button when something changed: reconfiguring it while it is being clicked can swallow the click
            if any(str(w.cget(k))!=v_ for k,v_ in want.items()):w.configure(**want)
    def open_big(self):
        if self.view_pair is None:return
        if self.big is not None and not self.big.win.winfo_exists():self.big=None
        if self.big is None:self.big=bigview.BigView(self,self.colors(),Segmented)
        self.big.win.lift();self.big.win.focus_set();self.big.draw()
    def draw_big(self):
        if self.big is not None:
            try:self.big.draw()
            except tk.TclError:self.big=None
    def toggle_blink(self):
        self.blink_on=not getattr(self,'blink_on',False);self.blink=None
        if self.mode.get()!='Blink' or not getattr(self,'blink_imgs',None):return
        try:
            self.vimg=self.blink_imgs[1 if self.blink_on else 0];self.viewer.itemconfigure(self.vitem,image=self.vimg)
            self.blink=self.root.after(600,self.toggle_blink)
        except tk.TclError:self.render()
    def stop_blink(self):
        if self.blink:self.root.after_cancel(self.blink);self.blink=None

    # what can be done with coins and dies
    def fill_coin_menu(self):
        m=self.coin_menu;m.delete(0,'end')
        if not self.result or self.current is None:return
        s=self.side.get();ks=self.acting();n=len(ks);one=n==1;dn=review.die_name(self.result,s,self.current)
        if n:
            m.add_command(label=review._ids(self.result,s,ks[0]) if one else f'{n} coins',state='disabled')
            m.add_command(label='Move to another die…',command=self.move_dialog)
            if one:m.add_command(label='Compare with other dies',command=self.keep_pinned)
            m.add_command(label='Obverse and reverse are swapped…',command=self.swap_selected)
            if one:m.add_command(label='Show in Finder',command=self.reveal)
        else:m.add_command(label='Click a coin first',state='disabled')
        m.add_separator();m.add_command(label=f'The whole die, {dn}',state='disabled');m.add_command(label='Merge into another die…',command=self.merge_dialog)
    def ask(self,text,detail,options,parent=None):
        """A question with named buttons (no Yes / No to decipher). options: [(button, value)], the first one is the
        default; closing the window or Esc gives None."""
        w=tk.Toplevel(parent or self.root);w.title(APP);w.configure(bg=BG);w.transient(parent or self.root);w.resizable(False,False);out=[None]
        f=ttk.Frame(w,padding=22);f.pack()
        ttk.Label(f,text=text,font=F_HEAD,wraplength=470,justify='left').pack(anchor='w')
        if detail:ttk.Label(f,text=detail,wraplength=470,justify='left',foreground=MUTED).pack(anchor='w',pady=(8,0))
        b=ttk.Frame(f);b.pack(fill='x',pady=(18,0))
        def end(v):out[0]=v;w.destroy()
        for n,(t,v) in enumerate(options):ttk.Button(b,text=t,command=lambda v=v:end(v),default='active' if n==0 else 'normal').pack(side='right',padx=(6,0))
        ttk.Button(b,text='Cancel',command=w.destroy).pack(side='right')
        w.bind('<Escape>',lambda e:w.destroy());w.bind('<Return>',lambda e:end(options[0][1]))
        w.update_idletasks();r=parent or self.root;w.geometry(f'+{r.winfo_rootx()+max(0,(r.winfo_width()-w.winfo_width())//2)}+{r.winfo_rooty()+140}');w.lift();w.focus_force();w.grab_set()
        self.asked=w;self.root.wait_window(w);return out[0]
    def front(self):return self.big.win if self.big is not None else self.root
    def allowed(self,A,B,what,but=()):
        """Coins A and B are about to share a die. When you answered 'different' for some pair between them, ask first;
        going ahead drops those answers. but: a pair of ids being answered right now. False: leave everything as it is."""
        s=self.side.get();no=[p for p in review.cross(self.result,s,A,B,False) if set(p)!=set(but)]
        if not no:return True
        lines='\n'.join(f'{x}  and  {y}' for x,y in no[:5])+(f'\n… and {len(no)-5} more' if len(no)>5 else '')
        if not self.ask('You said some of these coins are from different dies.',f'{lines}\n\n{what} anyway? Those answers are then dropped.',[(f'{what} anyway',True)],self.front()):return False
        self.drop=no;return True
    def dies_window(self,title,text,go,ks,button,new=False,look=None):
        """Choose a die: the ones that match coins ks best come first; typing a number finds a die. Every die is shown with its coin
        that matches best, large on the right beside the coin it would join. go(label or None = new die)."""
        r=self.result;s=self.side.get();d=r['sides'][s];S=np.asarray(d['scores']);g=review.groups(r,s);coins=r['coins'];own={d['labels'][k] for k in ks} if len({d['labels'][k] for k in ks})==1 else set()
        rows=[];cid=lambda k:coins[d['coins'][k]]['id']
        for l,m in g.items():
            if l in own:continue
            sub=S[np.ix_(ks,m)];v=float(sub.max());x,y=np.unravel_index(sub.argmax(),sub.shape);rows.append((v,l,ks[int(x)],m[int(y)],len(m)))
        rows.sort(key=lambda x:-x[0]);by={x[1]:x for x in rows}
        w=tk.Toplevel(self.root);w.title(title);w.configure(bg=BG);w.transient(self.root);H=min(700,w.winfo_screenheight()-140);w.geometry(f'900x{H}');w.minsize(760,520)
        f=ttk.Frame(w,padding=(20,16,20,16));f.pack(fill='both',expand=True)
        ttk.Label(f,text=title,style='Die.TLabel',wraplength=840).pack(anchor='w');ttk.Label(f,text=text,style='Muted.TLabel',wraplength=840,justify='left').pack(anchor='w',pady=(2,10))
        bb=ttk.Frame(f);bb.pack(side='bottom',fill='x',pady=(14,0))
        right=tk.Canvas(f,width=270,bg=BG,highlightthickness=0);right.pack(side='right',fill='y',padx=(18,0))
        q=tk.StringVar();top=ttk.Frame(f);top.pack(fill='x',pady=(0,8));ttk.Label(top,text='Die number').pack(side='left',padx=(0,8));e=ttk.Entry(top,textvariable=q,width=10);e.pack(side='left')
        box=ttk.Frame(f);box.pack(fill='both',expand=True)
        ttk.Style().configure('Dies.Treeview',rowheight=56,font=F_BODY,background=BG,fieldbackground=BG,borderwidth=0);ttk.Style().map('Dies.Treeview',background=[('selected',SEL)],foreground=[('selected',TEXT)]);ttk.Style().configure('Dies.Treeview.Heading',font=F_SMALL,foreground=MUTED)
        lb=ttk.Treeview(box,style='Dies.Treeview',columns=('n','v'),selectmode='browse');sb=ttk.Scrollbar(box,command=lb.yview);sb.pack(side='right',fill='y');lb.pack(side='left',fill='both',expand=True)
        for c,t,wd,an in (('#0','Die',190,'w'),('n','Coins',70,'center'),('v','Best match',250,'w')):lb.heading(c,text=t,anchor=an);lb.column(c,width=wd,anchor=an,stretch=c=='v')
        shown=[];blank={c:ImageTk.PhotoImage(Image.new('RGB',(46,46),c),master=w) for c in (BG,SEL)}
        was=(self.result,s,self.current,list(d['labels']))
        def changed():
            """The dies are not those this window was opened for (coins came or went in the background): change nothing."""
            return not (self.result is was[0] and (self.side.get(),self.current)==was[1:3] and self.result['sides'][s]['labels']==was[3])
        pic=lambda k:F.key(r,s,d['coins'][k])
        def paint(keys=None):
            if not w.winfo_exists():return
            seen=[i for i in dict.fromkeys(lb.identify_row(y) for y in range(26,max(27,lb.winfo_height()),28)) if i];need=[]
            for i in seen:
                l=shown[int(i)];c=SEL if i in lb.selection() else BG;im=F.get(pic(by[l][3]),46,c) if l is not None else None
                lb.item(i,image=im or blank[c])
                if im is None and l is not None:need.append(pic(by[l][3]))
            big=draw();F.want(r,big+need)
        def draw():
            """The two coins large: the one that would move, and the best match in the die chosen."""
            right.delete('all');l=pick();x=by.get(l);H_=max(300,right.winfo_height());z=int(min(236,(H_-90)//2));need=[];y=0
            a=x[2] if x else ks[0]
            for k,cap,sub in [(a,cid(a),'the coin that moves' if len(ks)==1 else 'its best match among the coins that move')]+([(x[3],cid(x[3]),review.die_name(r,s,l))] if x else []):
                im=F.get(pic(k),z,BG)
                if im:right.create_image(135,y,image=im,anchor='n')
                else:right.create_oval(135-z/2+4,y+4,135+z/2-4,y+z-4,fill='#f0f0f3',outline='');need.append(pic(k))
                right.create_text(135,y+z+5,text=cap if len(cap)<34 else cap[:32]+'…',font=F_HEAD,fill=TEXT,anchor='n');right.create_text(135,y+z+22,text=sub,font=F_SMALL,fill=MUTED,anchor='n');y+=z+46
            return need
        F=faces.Faces(self,lambda k:paint(),size=240)
        def pick():s_=lb.selection();return shown[int(s_[0])] if s_ else None
        def fill(*a):
            if changed():return
            x=''.join(ch for ch in q.get() if ch.isdigit());num=lambda l:review.die_number(self.result,s,l);sel=[x_[1] for x_ in rows if num(x_[1]).startswith(x)]
            if x:sel.sort(key=lambda z:num(z)!=x)
            if new and not x:sel=[None]+sel
            shown[:]=sel;lb.delete(*lb.get_children())
            for i,l in enumerate(sel):
                v=by[l] if l is not None else None
                lb.insert('','end',iid=str(i),image=blank[BG],text='  '+(review.die_name(r,s,l) if v else 'A new die'),values=(v[4],f'{v[0]:.0f}  ·  {cid(v[3])}' if v[0]>0 else 'no match') if v else ('','of their own' if len(ks)>1 else 'of its own'))
            if sel:i='1' if new and not x and len(sel)>1 else '0';lb.selection_set(i);lb.focus(i);lb.yview_moveto(0)
            w.after_idle(paint)
        def move(n):
            s_=lb.selection();i=max(0,min(len(shown)-1,(int(s_[0]) if s_ else -1)+n))
            if shown:lb.selection_set(str(i));lb.focus(str(i));lb.see(str(i))
            return 'break'
        def ok(e=None):
            if changed():w.destroy();self.status.set('The dies changed while that window was open, so nothing was done. Open it again.');return
            if not lb.selection():return
            l=pick();w.destroy();go(l)
        lb.configure(yscrollcommand=lambda *x:(sb.set(*x),w.after_idle(paint)));lb.bind('<<TreeviewSelect>>',lambda e:paint());right.bind('<Configure>',lambda e:paint());w.bind('<Destroy>',lambda e:e.widget is w and F.close())
        ttk.Button(bb,text=button,command=ok,default='active').pack(side='right');ttk.Button(bb,text='Cancel',command=w.destroy).pack(side='right',padx=6)
        if look:Link(bb,'Show me the best ones, one after the other',lambda:(w.destroy(),look()),ACCENT,F_SMALL,BG).pack(side='left')
        q.trace_add('write',fill);fill();lb.bind('<Double-Button-1>',lambda e:lb.identify_row(e.y) and ok());w.bind('<Return>',ok);w.bind('<Escape>',lambda e:w.destroy());e.bind('<Down>',lambda e:move(1));e.bind('<Up>',lambda e:move(-1));e.focus_set();w.grab_set()
        self.dies_win=dict(win=w,q=q,list=lb,shown=shown,ok=ok,faces=F)
    def move_dialog(self):
        if not self.idle() or not self.acting():return
        ks=self.acting();s=self.side.get();one=review._ids(self.result,s,ks[0]);L=self.result['sides'][s]['labels'];home=[k for k,l in enumerate(L) if l==L[ks[0]]]
        self.dies_window(f'Move {one}' if len(ks)==1 else f'Move {len(ks)} coins','Choose the die, best match first. Or let the app show you the best ones, one after the other.',self.move_to,ks,'Move here',new=True,look=self.take_out if len(home)==1 or len(ks)<len(home) else None)
    def merge_dialog(self):
        if not self.idle() or self.current is None:return
        s=self.side.get();ks=review.groups(self.result,s)[self.current];n=review.die_name(self.result,s,self.current)
        self.dies_window(f'Merge {n} into…',f'All {len(ks)} coins of {n} go into the die you choose, which keeps its number.' if len(ks)>1 else f'The coin of {n} goes into the die you choose, which keeps its number.',self.merge_into,ks,'Merge')
    def keep_pinned(self):
        """Keep this coin on top while you look through other dies."""
        ks=self.acting()
        if not ks:return
        k=ks[0];s=self.side.get();c=review.candidates(self.result,s,k);self.finding=[]
        L=self.result['sides'][s]['labels'];l=next((x[0] for x in c),next((x for x in L if x!=L[k]),None))
        if l is None:self.status.set('There is only one die on this side.');return
        self.pin_kept=True;self.show_die(l,k);cid=review._ids(self.result,s,k)
        self.status.set(f'{cid} stays on top. This is the die it matches best after its own; choose any other die in the list on the left.')
    def take_out(self):
        """Selected coins don't match their die: take them out, then offer the best other die for each."""
        if not self.idle():return
        ks=self.acting()
        if not ks:self.status.set('Select the coins that do not belong in this die.');return
        s=self.side.get();L=self.result['sides'][s]['labels'];home=L[ks[0]];size=sum(1 for l in L if l==home)
        if len(ks)==size and size>1:
            self.status.set('Those are all the coins of this die. Select only the ones that do not belong.');return
        if size>1:self.remember('taking out '+self.names(ks));review.take_out(self.result,s,ks);self.save()
        self.finding=list(ks);self.find_n=0;self.find_next_coin()
    def take_out_together(self):
        """Selected coins belong together, but not in this die: one new die for all of them."""
        if not self.idle():return
        ks=self.acting();s=self.side.get()
        if len(ks)<2:return
        self.remember('taking out '+self.names(ks));new=review.take_out(self.result,s,ks,together=True)[0];self.save();self.finding=[]
        self.refresh(keep=new);self.show_die(new);self.status.set(f'Saved. {len(ks)} coins taken out together: they are now {review.die_name(self.result,s,new)}.')
    def names(self,ks):
        s=self.side.get();return review._ids(self.result,s,ks[0]) if len(ks)==1 else f'{len(ks)} coins'
    def find_next_coin(self):
        """Taking out: show the coin next to the best die it was not yet compared with; when none is left, the next coin."""
        s=self.side.get()
        if not self.finding:return
        k=self.finding[0];c=review.candidates(self.result,s,k);cid=review._ids(self.result,s,k)
        if c and self.find_n<5:                   # the five best dies, as many as are worth looking at
            self.find_n+=1;l,m,v=c[0];self.refresh();self.show_pair(k,m)
            self.status.set(f'{cid}: best match is {review.die_name(self.result,s,l)} ({int(v)} matches). Same die puts it there; Different dies shows '+('the next best.' if len(c)>1 else 'that nothing else matches, and it keeps a die of its own.'));return
        self.finding.pop(0);self.find_n=0;lab=self.result['sides'][s]['labels'][k];self.refresh(keep=lab);self.show_die(lab)
        self.status.set(f'{cid}: no other die matches it well, so it stays in {review.die_name(self.result,s,lab)} on its own.')
        if self.finding:self.root.after(1500,self.find_next_coin)
    def move_to(self,label):
        if not self.idle():return
        moved=self.acting()
        if not moved:self.status.set('Select coins first.');return
        s=self.side.get();L=self.result['sides'][s]['labels'];self.drop=[]
        if label is not None and not self.allowed(moved,[k for k,l in enumerate(L) if l==label and k not in moved],'Move'):return
        self.remember('moving '+self.names(moved));review.forget(self.result,s,self.drop)
        # moving them on purpose replaces older 'same die' answers with the coins they leave
        for k in moved:review.forget(self.result,s,review.cross(self.result,s,[k],[m for m,l in enumerate(L) if l==L[k] and m not in moved],True))
        old=self.current;new=review.move(self.result,s,moved,label);self.save();self.finding=[]
        rest=[k for k in review.groups(self.result,s).get(old,[])];to=old if rest and self.pin is None else new
        self.refresh(keep=to);self.show_die(to)
        self.status.set(f'Saved. Moved {len(moved)} coin{"s" if len(moved)>1 else ""} to {review.die_name(self.result,s,new)}.')
    def merge_into(self,label):
        if not self.idle() or label is None:return
        s=self.side.get();cur=self.current;L=self.result['sides'][s]['labels'];a=review.die_name(self.result,s,cur);b=review.die_name(self.result,s,label);self.drop=[]
        if not self.allowed([k for k,l in enumerate(L) if l==cur],[k for k,l in enumerate(L) if l==label],'Merge'):return
        self.remember(f'merging {a} into {b}');review.forget(self.result,s,self.drop);review.merge(self.result,s,label,cur);self.save();self.finding=[]
        self.refresh(keep=label);self.show_die(label);self.status.set(f'Saved. Merged {a} into {b}. ⌘Z undoes it.')
    def decide(self,same):
        if not self.idle():return
        if not self.pair or self.pair[1] is None or len(self.selected)>2:return
        a,b=self.pair[0],self.pair[1];s=self.side.get();lab=self.result['sides'][s]['labels'];merge_dies=True;self.drop=[]
        if self.pin is not None:a,b=b,a                  # the coin kept on top is the one that moves into the die shown
        ida,idb=review._ids(self.result,s,a),review._ids(self.result,s,b);dn=lambda k:review.die_name(self.result,s,lab[k])
        if same and lab[a]!=lab[b]:
            A=[k for k,l in enumerate(lab) if l==lab[a]];B=[k for k,l in enumerate(lab) if l==lab[b]]
            if len(B)>1:
                ans=self.ask(f'{idb} is in {dn(b)} with {len(B)-1} other coin{"s" if len(B)>2 else ""}.',
                             f'Join the two dies completely, or move only {idb} into {dn(a)}?',[(f'Join {dn(b)} into {dn(a)}','all'),('Move only this coin','one')],self.front())
                if ans is None:return
                merge_dies=ans=='all'
            if not self.allowed(A,B if merge_dies else [b],'Join' if merge_dies else 'Move',(ida,idb)):return
        note=stages.between(self.result,s,lab[a],ida,idb) if not same and lab[a]==lab[b] else None
        self.remember(f"“{'same die' if same else 'different dies'}” for {ida} and {idb}",notes=[(s,lab[a])] if note else ())
        if note:          # two dies after all, not one re-engraved: they part where they were joined
            put=note['put'];stages.drop_note(self.result,s,lab[a],note);review.move(self.result,s,[k for k,l in enumerate(lab) if l==lab[a] and put.get(review._ids(self.result,s,k))==put[idb]],None);lab=self.result['sides'][s]['labels']
        review.forget(self.result,s,self.drop)
        if same and lab[a]!=lab[b] and not merge_dies:review.forget(self.result,s,review.cross(self.result,s,[b],[k for k,l in enumerate(lab) if l==lab[b] and k!=b],True))
        apart=lab[a]!=lab[b] and not note;msg=review.verdict(self.result,s,a,b,same,merge_dies);d=self.result['sides'][s]
        if note:msg='The two states are two different dies again.'
        self.off_list(d,ida,idb);self.save();was=self.pin
        self.refresh(keep=d['labels'][a])
        if was is not None:self.show_pair(b,a)
        elif apart or same:self.show_pair(a,b)
        else:self.show_die(d['labels'][a],draw=False);self.select([a])      # their die was split: the first coin's half
        self.status.set('Saved. '+msg)
        if self.finding and self.finding[0] in (a,b):
            if same:self.finding.pop(0);self.find_n=0
            if self.finding:self.root.after(1200 if same else 0,self.find_next_coin)
    def recut(self):
        """'Same die, re-engraved…': one question (which came first?), then the two dies are one, in a before and an after."""
        if not self.idle() or not self.pair or self.pair[1] is None or len(self.selected)!=2:return
        a,b=self.pair[:2];s=self.side.get();lab=self.result['sides'][s]['labels']
        if lab[a]!=lab[b]:self.recut_win=recutview.RecutWindow(self,s,a,b,Segmented);return
        note=stages.between(self.result,s,lab[a],review._ids(self.result,s,a),review._ids(self.result,s,b))
        if note:self.recut_win=recutview.RecutWindow(self,s,a,b,Segmented,note=note);return
        dn=review.die_name(self.result,s,lab[a])
        if s=='rev':self.status.set(f'These two are one die already, {dn}. Take the coins of one state out into a die of their own first (Actions), then use this link again.');return
        self.current=lab[a];self.view.set('order');self.switch_view();self.show_die(lab[a])
        self.status.set(f'These two are one die already, {dn}. Click the place that was cut again, then sort its coins into before and after.')
    def join_recut(self,s,a,b,first):
        """Coins a and b (positions) stand for two dies that are one, re-engraved; `first` is the coin of the older state."""
        lab=self.result['sides'][s]['labels'];ida,idb=(review._ids(self.result,s,k) for k in (a,b));self.drop=[]
        if not self.allowed([k for k,l in enumerate(lab) if l==lab[a]],[k for k,l in enumerate(lab) if l==lab[b]],'Join',(ida,idb)):return False
        if review.number_key(self.result,s,lab[a])>review.number_key(self.result,s,lab[b]):a,b=b,a
        later=b if first==a else a;na,nb=(review.die_name(self.result,s,lab[k]) for k in (a,b));keep=lab[a]
        self.remember(f'joining {nb} to {na} as re-engraved',notes=[(s,lab[a]),(s,lab[b])]);review.forget(self.result,s,self.drop)
        stages.recut_note(self.result,s,lab[first],lab[later],keep,{'A':review._ids(self.result,s,first),'B':review._ids(self.result,s,later)})
        review.verdict(self.result,s,a,b,True,True);self.off_list(self.result['sides'][s],ida,idb);self.save();self.finding=[]
        self.refresh(keep=keep);self.show_pair(a,b)
        self.status.set(f'Saved. {nb} is now part of {na}, as one die that was re-engraved. The numbers on the coins show 1 before, 2 after. ⌘Z undoes it.');return True
    def recut_later(self,s,a,b):
        """The user does not know yet which state came first: nothing is joined, the pair waits in To Review."""
        d=self.result['sides'][s];x,y=(review._ids(self.result,s,k) for k in (a,b));self.remember(f'“re-engraved, not sure yet” for {x} and {y}');self.off_list(d,x,y);review.forget(self.result,s,[(x,y)])
        d.setdefault('ask',[]).append(dict(coins=[x,y],why='re-engraved: which came first?'));self.save();self.refresh(keep=self.current);self.status.set(f'Saved. {x} and {y} are in To Review, under Asked to check. Their dies stay apart until you decide.')
    def change_recut(self,s,label,note,what):
        """Swap before and after of a re-engraved die, or take the note back (the coins stay one die)."""
        dn=review.die_name(self.result,s,label);self.remember(f'swapping before and after of {dn}' if what=='swap' else f'removing the note that {dn} was re-engraved',notes=[(s,label)])
        if what=='swap':note['swap']=not note.get('swap')
        else:stages.drop_note(self.result,s,label,note)
        self.save();self.refresh(keep=label);self.compare();self.status.set(f'Saved. Before and after of {dn} are swapped.' if what=='swap' else f'Saved. {dn} is no longer noted as re-engraved. Its coins stay one die.')
    def open_die(self,side,label):
        """Go to a die on the Dies page (from the Sequence page)."""
        self.view.set('dies');self.switch_view();self.side.set(side);self.seen=None;self.refresh(keep=label)
    def off_list(self,d,x,y):
        if d.get('ask'):d['ask']=[q for q in d['ask'] if set(q['coins'])!={x,y}]
    def not_sure(self):
        """Put the pair on the Asked to check list (or take it off); an answer given before is taken back."""
        if not self.idle() or len(self.selected)!=2:return
        s=self.side.get();d=self.result['sides'][s];x,y=(review._ids(self.result,s,k) for k in self.selected)
        listed=any(set(q['coins'])=={x,y} for q in d.get('ask',[])) and frozenset((x,y)) not in review.verdicts(self.result,s)
        self.remember(f'“not sure” for {x} and {y}');self.off_list(d,x,y)
        if not listed:review.forget(self.result,s,[(x,y)]);d.setdefault('ask',[]).append(dict(coins=[x,y],why='not sure'))
        self.save();self.refresh(keep=self.current);self.status.set(f'Saved. {x} and {y} '+('are off the list.' if listed else 'are in To Review, under Asked to check.'))
    # one step back
    def remember(self,what,swap=None,notes=()):
        """Call just before a change: ⌘Z then brings back the study as it is now, and the place you were looking at."""
        self.undos.append(self.state_now(what,swap,notes));del self.undos[:-200];self.redos=[];self.undo_label()
    def state_now(self,what,swap=None,notes=()):
        """notes: [(side, die label)] whose stages this step changes."""
        return dict(what=what,notes={(s,l):copy.deepcopy(self.result.get(stages.BOOK[s],{}).get(str(l))) for s,l in notes},snap=review.snapshot(self.result),swap=study.coin_state(self.result,swap) if swap else None,
                    view=(self.side.get(),self.current,list(self.selected),self.pin,self.multi,self.auto_first))
    def undo_label(self):
        v=self.view.get() if hasattr(self,'stage') else 'dies';on=[] if self.on_setup() else self.undos if v=='dies' else self.stage.undos if v=='order' and not self.old_on else []
        self.undo_btn.configure(state='normal' if on else 'disabled')
    def undo_last(self,e=None,redo=False):
        """⌘Z: take back the last step (any answer, move, merge, mark, swap or line-up made since the study was opened);
        ⇧⌘Z does it again."""
        if e is not None:
            try:
                if e.widget.winfo_toplevel() is not self.root and not (self.big is not None and e.widget.winfo_toplevel() is self.big.win):return
            except (AttributeError,tk.TclError):return
        if not self.result or self.on_setup() or not self.idle():return
        src,dst=(self.redos,self.undos) if redo else (self.undos,self.redos)
        if self.view.get()=='order' and not self.old_on:
            if not redo:self.stage.undo()
            return
        if self.view.get()!='dies':self.status.set('Undo works on the Dies and Stages pages.');return
        if not src:self.status.set('Nothing to redo.' if redo else 'Nothing to undo.');return
        u=src[-1]
        if not review.fits(self.result,u['snap']):
            self.undos=[];self.redos=[];self.undo_label();self.status.set('Cannot undo further back: coins were added or removed since then.');return
        back=self.state_now(u['what'],list(u['swap']) if u['swap'] else None,list(u['notes']));src.pop();dst.append(back)
        if u['swap']:study.put_coin_state(self.result,u['swap']);self.crops={};self.thumbs={}
        self.fits={};had={s:set(map(int,d['labels'])) for s,d in self.result['sides'].items()};review.restore(self.result,u['snap']);self.put_notes(u['notes'])
        anchors.follow(self.result,gone={s:had[s]-set(map(int,d['labels'])) for s,d in self.result['sides'].items()})          # what was noted on a die that this step takes away goes back with its coins
        self.finding=[];self.save()
        s,cur,sel,pin,multi,auto=u['view'];self.side.set(s);self.seen=None;self.refresh(keep=cur)
        L=self.result['sides'][s]['labels']
        if cur in L and all(k<len(L) for k in sel):self.show_die(cur,pin,draw=False);self.select(sel,multi,auto)
        self.undo_label();self.status.set(f"Saved. {'Done again' if redo else 'Undone'}: {u['what']}."+(f"  Next undo: {self.undos[-1]['what']}." if self.undos and not redo else ''))
    def put_notes(self,notes):
        for (s,l),e in notes.items():
            book=self.result.setdefault(stages.BOOK[s],{});book.pop(str(l),None);self.result.get('anchors',{}).get(s,{}).pop(str(l),None)          # its coins are noted again at the next save
            if e is not None:book[str(l)]=copy.deepcopy(e)
        self.stage.undos=[u for u in self.stage.undos if ('obv',u[1]) not in notes]
    def redo_last(self,e=None):self.undo_last(e,redo=True)
    def gaps(self):
        """True when numbers of merged dies are missing between the others."""
        for x in self.result.get('numbers',{}).values():
            v=[n if isinstance(n,int) else 0 for n in x.values()]
            if v and max(v)>len(v):return True
        return False
    def renumber(self):
        """Close the gaps left by merged dies (asked before an export)."""
        self.remember('renumbering the dies');study.number(self.result,renumber=True);self.save();self.refresh(keep=self.current)
    def open_coins(self,i,j):
        """Coins i and j (numbers in the study) together, on the side shown when both are on it."""
        s=self.side.get();S=self.result['sides']
        if not (i in S[s]['coins'] and j in S[s]['coins']):s=OTHER_SIDE[s];self.side.set(s);self.seen=None;self.refresh()
        a,b=S[s]['coins'].index(i),S[s]['coins'].index(j);self.finding=[];self.pin_kept=False;self.show_pair(a,b)
        self.status.set(f"{self.result['coins'][i]['id']} and {self.result['coins'][j]['id']}: "+('in one die here.' if self.pin is None else 'in different dies here.')+(' Switch between Obverse and Reverse to see their other side.' if len(S)>1 else ''))
    def busy(self,label,work,done):
        """Run work() in the background with the progress bar; then done(result) on the main thread.
        Until it ends, edits that change the dies wait (see idle) and saves are held back (see save),
        so the study is never changed or written from two places at once. Returns False (and starts nothing)
        while another job is still running."""
        if not self.idle():return False
        self.updating=label;self.status.set(label+'…');self.show_bar();self.bar.configure(mode='indeterminate');self.bar.start(15)
        def run():
            with features.GPU:
                try:out=work()
                except Exception as e:
                    log_error();out=RuntimeError(str(e))     # not e: its traceback would keep GPU memory alive outside the lock
            self.q.put(('finish',out,done))      # through the queue, after the job's last progress message (see poll)
        threading.Thread(target=run,daemon=True).start();return True
    def finish(self,out,done):
        self.updating=False;self.bar.stop();self.bar.configure(mode='determinate',value=0);self.hide_bar()
        try:done(out)
        except Exception:log_error();self.status.set('Something went wrong; details are in errors.log.')
        if getattr(self,'save_later',False):self.save()
    def idle(self):
        """False, with a note, while a background job is changing the study: edits to the dies wait until it ends."""
        if getattr(self,'updating',False):
            self.status.set(f'Please wait until “{self.updating}” has finished.' if isinstance(self.updating,str) else 'Please wait until the current job has finished.')
            return False
        return True
    def swap_selected(self):
        """Obverse and reverse the wrong way round in a photo: a window with a before / after preview and the choices."""
        if not self.idle():return
        if not self.acting():self.status.set('Select the coin whose sides are swapped.');return
        s=self.side.get();idx=[self.result['sides'][s]['coins'][k] for k in self.acting()];coins=self.result['coins']
        other=[coins[i]['id'] for i in idx if not study.one_photo(coins[i])]
        if other:self.status.set(f"{', '.join(other)}: obverse and reverse are separate photos, so they cannot be exchanged. Only a photo showing both sides can be.");return
        done=[i for i in idx if coins[i].get('swapped')];todo=[i for i in idx if not coins[i].get('swapped')]
        if done and todo:self.status.set('Select either coins already swapped (⇄) or coins not yet swapped, not both.');return
        ids=', '.join(coins[i]['id'] for i in idx);already=bool(done)
        w=tk.Toplevel(self.root);w.title('Swap obverse and reverse');w.configure(bg=BG);w.transient(self.root);w.resizable(False,False)
        f=ttk.Frame(w,padding=20);f.pack(fill='both')
        ttk.Label(f,text=ids if len(idx)<=3 else f'{len(idx)} coins',style='Die.TLabel').pack(anchor='w')
        ttk.Label(f,text=('The study already treats the sides of this photo as swapped (⇄). The photo file itself is unchanged.' if already else
                          'Use this when the photo shows the reverse where the obverse should be. Only the two halves of this one photo are exchanged.'),
                  style='Muted.TLabel',wraplength=560,justify='left').pack(anchor='w',pady=(4,12))
        # preview: the file now, and as it would be with the halves exchanged
        try:
            img=images_read(coins[idx[0]]['source']['obv']);h,wd=img.shape[:2];sw=study.swap_halves(img)
            pv=ttk.Frame(f);pv.pack(anchor='w',pady=(0,14));self.swap_imgs=[]
            for col,(im,lab) in enumerate(((img,'The photo file now'),(sw,'With the sides exchanged'))):
                ph=photo(im,(270,150));self.swap_imgs.append(ph)
                tk.Label(pv,image=ph,bg=BG).grid(row=0,column=col,padx=(0,16));ttk.Label(pv,text=lab,style='Muted.TLabel').grid(row=1,column=col,sticky='w')
        except Exception:log_error()
        bb=ttk.Frame(f);bb.pack(fill='x')
        def close():w.destroy()
        def run(file_too,undo=False):
            close();self.remember('swapping the sides of '+(ids if len(idx)==1 else f'{len(idx)} coins'),swap=idx)
            def work():
                if undo or not already:
                    rows=study.swap_rows(self.result,idx)
                    for i in idx:study.swap_coin(self.result,i,rows[i])
                bad=[]
                for i in idx if file_too else ():
                    try:study.fix_photo_file(self.result,i,self.out)
                    except Exception as e:log_error();bad.append(f"{coins[i]['id']} ({e})")
                return bad
            def fin(out):
                if isinstance(out,Exception):
                    if self.undos:
                        u=self.undos.pop();self.undo_label();study.put_coin_state(self.result,u['swap']);review.restore(self.result,u['snap'])
                        self.crops={};self.thumbs={};self.fits={};self.save();self.refresh(keep=self.current)
                    self.status.set('Could not swap, nothing was changed: '+str(out));return
                if file_too and len(out)<len(idx):self.undos=[];self.redos=[];self.undo_label()      # the photo itself changed: going back would mix up its sides
                self.result['swap_suggest']=[x for x in self.result.get('swap_suggest',[]) if x not in {coins[i]['id'] for i in idx}]
                self.crops={};self.thumbs={};self.fits={};self.save()
                k=self.result['sides'][s]['coins'].index(idx[0]);self.refresh(keep=self.result['sides'][s]['labels'][k])
                if out:self.status.set('The sides are exchanged in the study, but the photo file could not be rewritten: '+', '.join(out[:3])+('…' if len(out)>3 else ''))
                elif undo:self.status.set(f'Saved. Swap undone for {ids}.')
                elif file_too:self.status.set(f'Saved. Photo file corrected for {ids}; the original is kept in the study folder under Original photos.')
                else:self.status.set(f'Saved. Sides exchanged for {ids} in the study (photo file unchanged). See To Review for where it belongs.')
            self.busy('Comparing the exchanged faces' if (undo or not already) else 'Correcting the photo file',work,fin)
        ttk.Button(bb,text='Cancel',command=close).pack(side='right')
        if already:
            ttk.Button(bb,text='Undo the swap',command=lambda:run(False,undo=True)).pack(side='right',padx=6)
            ttk.Button(bb,text='Fix the photo file too',command=lambda:run(True),default='active').pack(side='right')
        else:
            ttk.Button(bb,text='Fix the photo file too',command=lambda:run(True)).pack(side='right',padx=6)
            ttk.Button(bb,text='Fix in study only',command=lambda:run(False),default='active').pack(side='right')
        ttk.Label(f,text='Fix the photo file too: the photo in Finder is rewritten with the halves exchanged; the original is kept in the study folder under "Original photos".',
                  style='Muted.TLabel',wraplength=560,justify='left').pack(anchor='w',pady=(12,0))
        w.bind('<Escape>',lambda e:close());w.update_idletasks()
        x=self.root.winfo_rootx()+(self.root.winfo_width()-w.winfo_width())//2;y=self.root.winfo_rooty()+120;w.geometry(f'+{x}+{y}');w.grab_set()
    def same_coin(self):
        """All selected coins (two or more) are photos of one coin; when they already are, the last ones are taken out of the group."""
        if not self.idle() or len(self.selected)<2:return
        s=self.side.get();ks=list(self.selected);ids=[review._ids(self.result,s,k) for k in ks];multi=self.multi;pin=self.pin
        if self.one_coin:
            self.remember('“not the same specimen” for '+(' and '.join(ids) if len(ids)==2 else f'{len(ids)} photos'))
            for c in ids[1:]:review.unmark_same(self.result,c)
            self.save();self.refresh(keep=self.current);self.status.set(f"Saved. {', '.join(ids[1:])} {'is a separate coin' if len(ids)==2 else 'are separate coins'} again.");return
        self.drop=[];L=self.result['sides'][s]['labels'];group=[c for x in ids for c in review.same_group(self.result,x)]
        self.remember('“same specimen” for '+(' and '.join(ids) if len(ids)==2 else f'{len(ids)} photos'))
        every=review.same_specimen(self.result,s,ks if pin is None or multi else [k for k in ks if k!=pin]+[pin])
        for c in ids[1:]:self.off_list(self.result['sides'][s],ids[0],c)
        self.save()
        L=self.result['sides'][s]['labels'];self.refresh(keep=L[ks[0]]);self.show_die(L[ks[0]],draw=False);self.select(ks,len(ks)>2)
        self.status.set(f"Saved. {len(every)} photos of one coin: {', '.join(every[:6])}{' …' if len(every)>6 else ''}. {every[0]} is the one counted.")
    def accept_strong(self):
        """A window listing the joins the scores make near-certain, ticked; one button applies the ticked ones."""
        if not self.result or not self.idle():return
        s=self.side.get();r=self.result;T,yes,no=review.strong_limit(r,s);items=review.strong(r,s,T)
        if not items:self.status.set('No strong matches waiting on this side.');return
        d=r['sides'][s];coins=r['coins'];cid=lambda k:coins[d['coins'][k]]['id'];dn=lambda k:review.die_name(r,s,d['labels'][k])
        w=tk.Toplevel(self.root);w.title(f'Accept strong matches — {SIDE_NAME[s].lower()} dies');w.configure(bg=BG);w.geometry('760x640');w.transient(self.root)
        f=ttk.Frame(w,padding=18);f.pack(fill='both',expand=True)
        ttk.Label(f,text=f'{len(items)} strong match{"es" if len(items)!=1 else ""}',style='Die.TLabel').pack(anchor='w')
        ttk.Label(f,text=f'Each line is a pair of coins with {T} or more matches that sit in different dies. '
                         +(f'On this side you have judged {yes+no} pairs that strong: {yes} same die, {no} different. ' if yes+no else 'You have not judged pairs this strong on this side yet, so look at a few first. ')
                         +(f'The limit is {T} here instead of {review.STRONG}, because you found different dies with {review.STRONG}+ matches in this study. ' if T!=review.STRONG else '')
                         +'Click a line to tick or untick it; double-click to see the two coins in the main window. Dies held together by only one strong pair start unticked. Accepting can be undone with ⌘Z.',
                  style='Muted.TLabel',wraplength=710,justify='left').pack(anchor='w',pady=(4,10))
        box=ttk.Frame(f);box.pack(fill='both',expand=True)
        tv=ttk.Treeview(box,show='tree',selectmode='browse');sb=ttk.Scrollbar(box,command=tv.yview);tv.configure(yscrollcommand=sb.set)
        sb.pack(side='right',fill='y');tv.pack(side='left',fill='both',expand=True)
        on=[h['default'] for h in items]
        def text(k):
            h=items[k];a,b=h['a'],h['b']
            if h['kind']=='place':t=f"{cid(b)}  →  {dn(a)}     {h['score']:.0f} matches with {cid(a)}"
            else:t=f"{dn(b)}  +  {dn(a)}     {h['links']} strong pair{'s' if h['links']!=1 else ''}, best {h['score']:.0f}  ({cid(b)} ↔ {cid(a)})"
            return ('☑  ' if on[k] else '☐  ')+t
        heads={}
        for kind,title in (('place','Lone coins to put into a die'),('join','Dies to join')):
            ks=[k for k,h in enumerate(items) if h['kind']==kind]
            if not ks:continue
            heads[kind]=tv.insert('','end',iid='h:'+kind,text=f'{title}  ·  {len(ks)}',open=True)
            for k in ks:tv.insert(heads[kind],'end',iid=str(k),text=text(k))
        bb=ttk.Frame(f);btn=ttk.Button(bb,default='active')
        def count():btn.configure(text=f'Accept {sum(on)} ticked',state='normal' if sum(on) else 'disabled')
        def click(e):
            it=tv.identify_row(e.y)
            if it.isdigit():k=int(it);on[k]=not on[k];tv.item(it,text=text(k));count()
            elif it.startswith('h:'):
                ks=[k for k,h in enumerate(items) if h['kind']==it[2:]];val=not all(on[k] for k in ks)
                if 'indicator' in tv.identify_element(e.x,e.y):return
                for k in ks:on[k]=val;tv.item(str(k),text=text(k))
                count();return 'break'
        def look(e):
            it=tv.identify_row(e.y)
            if not it.isdigit():return
            k=int(it);on[k]=not on[k];tv.item(it,text=text(k));count()      # the double-click's two clicks ticked it twice over: leave it as it was
            h=items[k];self.finding=[];self.show_pair(h['b'],h['a']);return 'break'
        tv.bind('<Button-1>',click);tv.bind('<Double-Button-1>',look)
        def go():
            if not self.idle():return
            chosen=[h for k,h in enumerate(items) if on[k]];w.destroy()
            try:
                keep=STATE/'Backups';keep.mkdir(parents=True,exist_ok=True);import shutil
                shutil.copy2(Path(self.out)/'study.json',keep/f"{r['name']} {time.strftime('%Y-%m-%d %H.%M.%S')} before accepting strong matches.json")
            except Exception:log_error()
            n0=len(set(d['labels']));self.remember(f'accepting {len(chosen)} strong matches');done,skipped=review.accept(r,s,chosen)
            self.save();self.refresh(keep=self.current if self.current in set(d['labels']) else None)
            self.status.set(f"Saved. Accepted {done} strong match{'es' if done!=1 else ''}: {n0} → {len(set(d['labels']))} {SIDE_NAME[s].lower()} dies."+(f' {skipped} left out (a “different” answer stands between those dies).' if skipped else '')+'  ⌘Z undoes this.')
        bb.pack(fill='x',pady=(12,0));btn.configure(command=go);btn.pack(side='right');ttk.Button(bb,text='Cancel',command=w.destroy).pack(side='right',padx=6)
        count();w.bind('<Escape>',lambda e:w.destroy());self.strong_win=w;self.strong_go=go
    def toggle_best(self,k=None):
        """The selected coin is the best-looking example of its die (one per die): ★, shown first. Again: unmark."""
        if not self.result or not self.idle():return
        if k is None and not self.acting():return
        self.star_tip(None)
        s=self.side.get();d=self.result['sides'][s];coins=self.result['coins'];k=self.acting()[-1] if k is None else k;cid=coins[d['coins'][k]]['id']
        same=[coins[d['coins'][m]]['id'] for m in review.groups(self.result,s)[d['labels'][k]]]
        self.remember(f'the ★ mark of {cid}');best=d.setdefault('best',[])
        if cid in best:best.remove(cid);msg=f'{cid} is no longer marked as the best example.'
        else:d['best']=[x for x in best if x not in same]+[cid];msg=f'Saved. {cid} is the best example of {review.die_name(self.result,s,d["labels"][k])}.'
        self.save();keep=(list(self.selected),self.multi,self.auto_first);self.show_die(self.current,self.pin,draw=False);self.select(*keep);self.status.set(msg)
    def reveal(self):
        if not self.acting():return
        s=self.side.get();i=self.result['sides'][s]['coins'][self.acting()[-1]]
        subprocess.run(['/usr/bin/open','-R',self.result['coins'][i]['source'][s]],check=False,close_fds=False)       # full path and close_fds=False: started without a fork, which can hang while other threads work
    def export(self):
        """Export in the background (it takes long on a big study): the window stays usable, edits wait."""
        if not self.result or not self.idle():return
        if self.gaps():
            again=self.ask('Number the dies 1, 2, 3 … again before the export?','Some numbers are missing, because dies were merged while you worked. Numbering them again changes the number of most dies. Undo brings the old numbers back.',[('Number again',True),('Keep the numbers',False)])
            if again is None:return
        else:again=False
        p=filedialog.askdirectory(title='Export folders into…',initialdir=str(Path(self.out)))
        if not p:return
        if again:self.renumber()
        r=self.result;dest=Path(p)/f"{r['name']} dies"
        def prog(side,k,n):self.q.put(('progress',f"Exporting: lining up {'obverse' if side=='obv' else 'reverse'} photos",k,n))
        def done(out):
            if isinstance(out,Exception):self.status.set('Export failed: '+str(out));return
            folder,skipped=out
            self.status.set(f'Exported to {folder}.'+(f' {len(skipped)} photo{"s" if len(skipped)!=1 else ""} could not be read; they are listed in "Photos not included.txt" there.' if skipped else ''))
            subprocess.run(['/usr/bin/open',str(folder)],check=False,close_fds=False)
        self.busy('Exporting',lambda:export.export(r,dest,r['name'],prog),done)

    def show_links(self):self.view.set('links');self.switch_view()
    def show_coin(self,i):
        """Coin i (number in the study) on the Dies page, in its die."""
        S=self.result['sides'];s=self.side.get()
        if s not in S or i not in S[s]['coins']:s=OTHER_SIDE[s]
        if s not in S or i not in S[s]['coins']:return
        self.side.set(s);self.view.set('dies');self.seen=None;self.switch_view();k=S[s]['coins'].index(i);self.finding=[];self.show_die(S[s]['labels'][k],draw=False);self.select([k]);self.see(k)
    def open_links(self):
        """Links page: network (dots or coin photos), diagonal table, diagram and key numbers, for the study as it is now."""
        if self.links is None:self.links=linksview.LinksView(self,self.review,self.left,self.colors(),Segmented)
        L=self.links;L.side.pack(fill='both',expand=True);L.win.pack(side='left',fill='both',expand=True)
        if L.stale:L.update()
    def colors(self):
        return dict(BG=BG,WARN=WARN,F_TITLE=F_TITLE,MUTED=MUTED,TEXT=TEXT,ACCENT=ACCENT,LINE=LINE,SIDE=SIDE,F_SMALL=F_SMALL,F_BODY=F_BODY,F_SECTION=F_SECTION,F_TILE=F_TILE,F_TILE2=F_TILE2,F_HEAD=F_HEAD,F_DIE=F_DIE)

    def show_same(self):
        """A separate window listing the photos marked 'Same coin', with both faces, to review or undo."""
        w=getattr(self,'same_win',None)
        if w is None or not w.winfo_exists():
            w=self.same_win=tk.Toplevel(self.root);w.title(f"{self.result['name']} — same specimens");w.geometry('900x700');w.configure(bg=BG)
            self.same_head=tk.StringVar();ttk.Label(w,textvariable=self.same_head,font=F_DIE).pack(anchor='w',padx=16,pady=(12,2))
            ttk.Label(w,text='Each row: the coin kept in the study, then its other photo. Obverse and reverse of each.',style='Muted.TLabel').pack(anchor='w',padx=16,pady=(0,8))
            box=ttk.Frame(w);box.pack(fill='both',expand=True,padx=12,pady=(0,12))
            self.same_canvas=tk.Canvas(box,bg=BG,highlightthickness=0);sb=ttk.Scrollbar(box,command=self.same_canvas.yview)
            self.same_canvas.configure(yscrollcommand=sb.set);sb.pack(side='right',fill='y');self.same_canvas.pack(fill='both',expand=True)
            self.same_canvas.configure(yscrollincrement=1);wheel(self.same_canvas,lambda px:self.same_canvas.yview_scroll(int(round(px)),'units'))
            self.same_inner=tk.Frame(self.same_canvas,bg=BG);self.same_canvas.create_window(0,0,window=self.same_inner,anchor='nw')
            self.same_inner.bind('<Configure>',lambda e:self.same_canvas.configure(scrollregion=self.same_canvas.bbox('all')))
        w.lift();self.fill_same();add_tips(w)
    def fill_same(self):
        for x in self.same_inner.winfo_children():x.destroy()
        r=self.result;coins=r['coins'];byid={c['id']:i for i,c in enumerate(coins)};self.same_images=[]
        pairs=[(byid[c['same_coin_as']],i) for i,c in enumerate(coins) if c.get('same_coin_as') in byid and not c.get('removed')]
        self.same_head.set(f"{len(pairs)} photo{'s' if len(pairs)!=1 else ''} marked as the same specimen as another")
        def face(i,s):
            if s not in coins[i].get('source',{}):return None
            try:im=photo(study.crop(r,i,s)[0],96);self.same_images.append(im);return im
            except Exception:log_error();return None
        for n,(a,b) in enumerate(pairs):
            row=tk.Frame(self.same_inner,bg=BG,highlightthickness=1,highlightbackground='#e3e7eb');row.pack(fill='x',pady=4)
            for col,i in enumerate((a,b)):
                cell=tk.Frame(row,bg=BG);cell.pack(side='left',padx=10,pady=6)
                ims=tk.Frame(cell,bg=BG);ims.pack()
                for s in ('obv','rev'):
                    im=face(i,s)
                    if im:tk.Label(ims,image=im,bg=BG).pack(side='left',padx=2)
                c=coins[i];die=' · '.join(x for x in (naming.tag('obv',c['obverse']) if c.get('obverse') else '',naming.tag('rev',c['reverse']) if c.get('reverse') else '') if x)
                tk.Label(cell,text=('Kept: ' if col==0 else 'Other photo: ')+c['id']+(f'   ({die})' if die else ''),bg=BG,fg=TEXT,font=F_BODY).pack(anchor='w')
                if col==0:tk.Label(row,text='=',bg=BG,fg=MUTED,font=F_TITLE).pack(side='left')
            acts=tk.Frame(row,bg=BG);acts.pack(side='right',padx=10)
            ttk.Button(acts,text='Show in study',command=lambda a=a,b=b:self.goto_pair(a,b)).pack(fill='x',pady=2)
            ttk.Button(acts,text='Not the same specimen',command=lambda b=b:self.undo_same(b)).pack(fill='x',pady=2)
        add_tips(self.same_inner)
        if not pairs:tk.Label(self.same_inner,text='None yet. Compare two photos and click Same specimen.',bg=BG,fg=MUTED,font=F_BODY).pack(anchor='w',pady=20)
    def goto_pair(self,a,b):
        if self.on_setup():self.back_to_study()
        if self.view.get()!='dies':self.view.set('dies');self.switch_view()
        s=self.side.get();d=self.result['sides'][s]
        if a not in d['coins'] or b not in d['coins']:s=OTHER_SIDE[s];self.side.set(s)
        d=self.result['sides'][s];ka,kb=d['coins'].index(a),d['coins'].index(b)
        self.seen=None;self.refresh(keep=d['labels'][ka]);self.finding=[];self.show_pair(ka,kb);self.root.lift()
    def undo_same(self,b):
        if not self.idle():return
        c=self.result['coins'][b];self.remember(f"“not the same specimen” for {c['id']}");review.unmark_same(self.result,c['id']);self.save()
        self.status.set(f"{c['id']} is a separate coin again.");self.refresh(keep=self.current);self.fill_same()

OTHER_SIDE={'obv':'rev','rev':'obv'}

def main():
    root=tk.Tk()
    try:                                            # app icon for the Dock and for dialogs (instead of Python's)
        ic=tk.PhotoImage(file=str(Path(__file__).with_name('icon.png')));root.iconphoto(True,ic);root._icon=ic
    except tk.TclError:pass
    App(root);root.mainloop()

if __name__=='__main__':main()
