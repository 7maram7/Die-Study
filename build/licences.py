"""Collects the licence texts of everything that goes into the app into diestudy/licences/Other-software.txt. Run by build.sh."""
import importlib.metadata as M,sys
from pathlib import Path
R=Path(__file__).resolve().parent.parent;OUT=R/'diestudy/licences/Other-software.txt'
TOOLS={'pip','setuptools','altgraph','macholib','hdbscan','pyinstaller-hooks-contrib','pandas','openpyxl','et_xmlfile','python-dateutil','six'}          # used to build, or not part of the app
parts=[('XFeat (code and weights)',[R/'diestudy/xfeat/LICENSE-XFeat']),('LoFTR (weights)',[R/'diestudy/models/LICENSE-LoFTR'])];missing=[]
for d in sorted(M.distributions(),key=lambda d:d.metadata['Name'].lower()):
    n=d.metadata['Name']
    if n.lower() in TOOLS:continue
    f=[Path(d.locate_file(x)) for x in d.files or [] if '.dist-info' in str(x) and any(k in Path(x).name.lower() for k in ('licen','copying','notice'))]
    f=[x for x in f if x.is_file()]
    if f:parts.append((f"{n} {d.version}",f))
    else:missing.append(n);parts.append((f"{n} {d.version}",[d.metadata.get('License-Expression') or (d.metadata.get('License') or 'see its web page')[:200]]))
py=Path(sys.base_prefix).resolve();cellar=Path('/opt/homebrew/opt')
f=next((x for q in (py,*py.parents) for x in [q/'LICENSE'] if x.is_file()),None);parts.append((f'Python {sys.version.split()[0]}',[f] if f else ['Python Software Foundation License']))
for n in ('tcl-tk','openssl@3','xz','mpdecimal','zstd'):
    p=(cellar/n).resolve();f=[x for x in sorted(p.glob('*')) if x.is_file() and any(k in x.name.lower() for k in ('licen','copying'))] if p.is_dir() else []
    if f:parts.append((p.parent.name+' '+p.name,f))
    else:missing.append(n)
out=['Die Study contains the software listed here. Each part keeps its own licence; the texts follow.','']+['  '+n for n,_ in parts]
for n,F in parts:
    out+=['','='*78,n,'='*78]
    for x in F:out.append(x if isinstance(x,str) else x.read_text(errors='replace').strip('\n'))
OUT.parent.mkdir(exist_ok=True);OUT.write_text('\n'.join(out)+'\n');print(len(parts),'licences,',OUT.stat().st_size//1024,'KB; without a text of its own:',missing)
