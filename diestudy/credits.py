"""Study menu > Credits: whose the app is, what it is built on, and under which licences. Study menu > Instructions."""
import subprocess,tkinter as tk
from pathlib import Path
from tkinter import ttk
from . import __version__
from .widgets import Link
HERE=Path(__file__).with_name('licences')
PAPER='https://arxiv.org/abs/2407.20876'
OWNER='© 2026 Aram Manasaryan';PUBLISHER='Published by ANRO, Armenian Numismatic Research Organization'
METHOD=('Cornet, Aumaître, Besançon, Olivier, Faucher, Le Borgne: “Automatic Die Studies for Ancient Numismatics” (2024)','The idea of counting matching points between coins and grouping them into dies.')
TOOLS=[('XFeat','finds matching details on two coins','Apache 2.0','https://github.com/verlab/accelerated_features'),
       ('LoFTR','helps to line up difficult pairs','Apache 2.0','https://github.com/zju3dv/LoFTR'),
       ('Kornia','runs LoFTR','Apache 2.0','https://kornia.org'),
       ('PyTorch','runs both on the Mac','BSD','https://pytorch.org'),
       ('OpenCV','reads, cuts out and turns the photos','Apache 2.0, with FFmpeg (GPL)','https://opencv.org'),
       ('Pillow','draws the pictures on screen and in exports','MIT-CMU','https://python-pillow.org'),
       ('NumPy, SciPy, scikit-learn, scikit-network','the calculations and the grouping','BSD','https://scipy.org'),
       ('Python, Tcl/Tk','the language and the windows','PSF, Tcl/Tk','https://www.python.org')]

def go(what):
    """Open a page or a file with the Mac's own program for it (full path and close_fds=False: started without a fork, which can hang while other threads work)."""
    subprocess.run(['/usr/bin/open',what],check=False,close_fds=False)
def topic(app):
    """The part of the instructions that explains what is on screen; '' = the beginning."""
    if app.on_setup():return 'pause' if app.new.page=='run' else 'new' if app.result else ''
    return dict(dies='dies',order='stages',seq='sequence',links='links').get(app.view.get(),'') if app.result else ''
def at_topic(page,t):
    """The Mac forgets the topic (#links) when it opens a file, so a small page in the cache leads there."""
    if not t:return str(page)
    from .features import cache_dir
    u=f'{page.resolve().as_uri()}#{t}'
    try:
        f=cache_dir()/'instructions.html';f.write_text(f'<!DOCTYPE html><meta charset="utf-8"><title>Die Study</title><meta http-equiv="refresh" content="0;url={u}"><script>location.replace("{u}")</script><p><a href="{u}">Open the instructions</a></p>');return str(f)
    except OSError:return str(page)
def instructions(app):
    """The instructions in the browser, at the topic of the page that is open: inside the app, or in the docs folder beside the code."""
    for p in (Path(__file__).with_name('docs'),Path(__file__).resolve().parent.parent/'docs'):
        if (p/'index.html').exists():go(at_topic(p/'index.html',topic(app)));return
    app.status.set('The instructions are missing in this copy of the app.')
def show(app,C):
    w=getattr(app,'credits_win',None)
    if w is not None and w.winfo_exists():w.lift();return w
    w=app.credits_win=tk.Toplevel(app.root);w.title('Credits');w.configure(bg=C['BG']);w.transient(app.root);w.resizable(False,False)
    f=tk.Frame(w,bg=C['BG'],padx=26,pady=22);f.pack()
    L=lambda text,font=C['F_BODY'],fg=C['TEXT'],pad=(0,0),**k:tk.Label(f,text=text,bg=C['BG'],fg=fg,font=font,justify='left',anchor='w',wraplength=600,**k).pack(anchor='w',pady=pad)
    L('Die Study',C['F_TITLE']);L(f'Version {__version__}',C['F_SMALL'],C['MUTED'],(0,8));L(OWNER);L(PUBLISHER);L('Free software under the GNU General Public License, version 3 or later. You may use, share and change it; if you share a changed version, share its code too. It comes without any warranty.',fg=C['MUTED'],pad=(4,16))
    L('METHOD',C['F_SECTION'],C['MUTED'],(0,4));Link(f,METHOD[0],lambda:go(PAPER),color=C['ACCENT'],font=C['F_BODY'],bg=C['BG']).pack(anchor='w');L(METHOD[1],C['F_SMALL'],C['MUTED'],(1,16))
    L('BUILT WITH',C['F_SECTION'],C['MUTED'],(0,4));g=tk.Frame(f,bg=C['BG']);g.pack(anchor='w')
    for k,(n,t,l,u) in enumerate(TOOLS):
        Link(g,n,lambda u=u:go(u),color=C['ACCENT'],font=C['F_BODY'],bg=C['BG']).grid(row=k,column=0,sticky='w',pady=2)
        tk.Label(g,text=t,bg=C['BG'],fg=C['TEXT'],font=C['F_SMALL']).grid(row=k,column=1,sticky='w',padx=16);tk.Label(g,text=l,bg=C['BG'],fg=C['MUTED'],font=C['F_SMALL']).grid(row=k,column=2,sticky='w')
    b=tk.Frame(f,bg=C['BG']);b.pack(fill='x',pady=(20,0));ttk.Button(b,text='Close',command=w.destroy,default='active').pack(side='right')
    ttk.Button(b,text='Licence of Die Study',command=lambda:text(app,C,'Licence of Die Study','Die-Study-GPL-3.txt')).pack(side='left');ttk.Button(b,text='Licences of the others',command=lambda:text(app,C,'Licences of the others','Other-software.txt')).pack(side='left',padx=8)
    w.bind('<Escape>',lambda e:w.destroy());w.bind('<Return>',lambda e:w.destroy());w.update_idletasks()
    w.geometry(f'+{max(0,app.root.winfo_rootx()+(app.root.winfo_width()-w.winfo_width())//2)}+{app.root.winfo_rooty()+60}');w.focus_set();return w

def text(app,C,title,name):
    w=tk.Toplevel(app.root);w.title(title);w.configure(bg=C['BG']);w.geometry('760x600');w.transient(app.root)
    s=ttk.Scrollbar(w);s.pack(side='right',fill='y');t=tk.Text(w,wrap='word',bg=C['BG'],fg=C['TEXT'],font=('Menlo',11),bd=0,highlightthickness=0,padx=18,pady=14,yscrollcommand=s.set);t.pack(fill='both',expand=True);s.configure(command=t.yview)
    try:t.insert('1.0',(HERE/name).read_text(errors='replace'))
    except OSError:t.insert('1.0','The text is missing in this copy of the app. It is on the page where Die Study is published.')
    t.configure(state='disabled');w.bind('<Escape>',lambda e:w.destroy());return w
