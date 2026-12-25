"""The die-link diagram to print: the long row of dies cut into lines, like text, on as many pages as it needs (PDF, vector)."""
from collections import defaultdict
from pathlib import Path
import zlib,math
from . import linkchart,network,naming

W,H,M=792,612,36                 # US Letter, landscape (points); prints on A4 as well
PER_OBV,PER_REV=16,30            # dies in one line at most
GREEN,RED,INK,MUTED,LINE,AMBER=(30,126,100),(194,69,45),(28,34,39),(95,106,115),(150,168,162),(154,90,0)

class Pdf:
    """Just enough PDF: lines, dots, arrows and Helvetica text. y runs downwards."""
    def __init__(s):s.pages=[];s.fonts={};s.new()
    def new(s):s.c=[];s.pages.append(s.c)
    def rgb(s,c,op):return '%.3f %.3f %.3f %s'%(*(v/255 for v in c),op)
    def line(s,x,y,x2,y2,c=LINE,w=.8):s.c.append(f"{s.rgb(c,'RG')} {w:.2f} w {x:.2f} {H-y:.2f} m {x2:.2f} {H-y2:.2f} l S")
    def dash(s,x,y,x2,y2,c=AMBER,w=.9):s.c.append('[2 2] 0 d');s.line(x,y,x2,y2,c,w);s.c.append('[] 0 d')
    def dot(s,x,y,r,c):
        k=.5523*r;y=H-y;s.c.append(f"{s.rgb(c,'rg')} {x+r:.2f} {y:.2f} m {x+r:.2f} {y+k:.2f} {x+k:.2f} {y+r:.2f} {x:.2f} {y+r:.2f} c {x-k:.2f} {y+r:.2f} {x-r:.2f} {y+k:.2f} {x-r:.2f} {y:.2f} c {x-r:.2f} {y-k:.2f} {x-k:.2f} {y-r:.2f} {x:.2f} {y-r:.2f} c {x+k:.2f} {y-r:.2f} {x+r:.2f} {y-k:.2f} {x+r:.2f} {y:.2f} c f")
    def arrow(s,x,x2,y,c=INK):
        """Curved arrow from x to x2, hanging just under the dots."""
        d=min(20,8+abs(x2-x)*.08);cx=(x+x2)/2;s.c.append(f"{s.rgb(c,'RG')} 1.2 w {x:.2f} {H-y:.2f} m {x+(cx-x)*.67:.2f} {H-y-d:.2f} {x2+(cx-x2)*.67:.2f} {H-y-d:.2f} {x2:.2f} {H-y:.2f} c S")
        a=math.atan2(d,(x2-cx)*.67);p=[(x2-6*math.cos(a+q),H-y-6*math.sin(a+q)) for q in (.4,-.4)]
        s.c.append(f"{s.rgb(c,'rg')} {x2:.2f} {H-y:.2f} m {p[0][0]:.2f} {p[0][1]:.2f} l {p[1][0]:.2f} {p[1][1]:.2f} l f")
    def width(s,t,z,b=False):
        if b not in s.fonts:s.fonts[b]=network._font(100,b)
        return s.fonts[b].getlength(t)*z/100
    def text(s,x,y,t,z=8,c=INK,b=False,a='l',up=False):
        w=s.width(t,z,b);k=0 if a=='l' else w/2 if a=='m' else w;q=t.encode('cp1252','replace').replace(b'\\',b'\\\\').replace(b'(',b'\\(').replace(b')',b'\\)').decode('latin-1')
        m=f'0 1 -1 0 {x+z*.36:.2f} {H-y-(k if a!="l" else 0):.2f}' if up else f'1 0 0 1 {x-k:.2f} {H-y:.2f}'
        s.c.append(f"BT {s.rgb(c,'rg')} /F{2 if b else 1} {z:.2f} Tf {m} Tm ({q}) Tj ET")
    def save(s,path,title=''):
        n=len(s.pages);obj=['<< /Type /Catalog /Pages 2 0 R >>','<< /Type /Pages /Count %d /Kids [%s] >>'%(n,' '.join(f'{6+2*i} 0 R' for i in range(n))),
            '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>','<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>','<< /Title <%s> /Producer (Die Study) >>'%('\ufeff'+title).encode('utf-16-be').hex()]
        obj=[x.encode('latin-1') for x in obj]
        for i,c in enumerate(s.pages):
            z=zlib.compress('\n'.join(c).encode('latin-1'))
            obj+=[f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W} {H}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {7+2*i} 0 R >>'.encode(),f'<< /Length {len(z)} /Filter /FlateDecode >>\nstream\n'.encode()+z+b'\nendstream']
        out=bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n');at=[]
        for i,x in enumerate(obj,1):at.append(len(out));out+=f'{i} 0 obj\n'.encode()+x+b'\nendobj\n'
        k=len(out);out+=f'xref\n0 {len(obj)+1}\n0000000000 65535 f \n'.encode()+b''.join(b'%010d 00000 n \n'%a for a in at)+f'trailer\n<< /Size {len(obj)+1} /Root 1 0 R /Info 5 0 R >>\nstartxref\n{k}\n%%EOF\n'.encode()
        Path(path).write_bytes(bytes(out));return path

def lines(pl,most=PER_OBV,most_rev=PER_REV):
    """Cut the obverse dies into lines. Every reverse die stands in the line where most of its coins are.
    most, most_rev: dies in one line at most (an obverse die with more reverse dies than that has a longer line of its own).
    -> [(obverse dies, reverse dies)]"""
    rows=pl['rows'];home=defaultdict(list)
    for r in pl['cols']:
        i,_=max(pl['use'][r],key=lambda t:(t[1],-t[0]));home[i].append(r)
    starts={i for i,_ in pl['cuts']};out=[];A=[];B=[]
    for i,o in enumerate(rows):
        if A and (len(A)>=most or len(B)+len(home[i])>most_rev or (i in starts and len(A)>=most//2)):out.append((A,B));A,B=[],[]
        A=A+[o];B=B+home[i]
    if A:out.append((A,B))
    k={r:j for j,r in enumerate(pl['cols'])};return [(a,sorted(b,key=k.get)) for a,b in out]

def wrap(pdf,t,z,room):
    out=[''];
    for w in t.split(' '):
        if out[-1] and pdf.width(out[-1]+' '+w,z)>room:out.append(w)
        else:out[-1]=(out[-1]+' '+w).strip()
    return out

def save(result,path,title='',obs=None,shared=False):
    pl=linkchart.plan(result,obs,shared);n=linkchart.short(result);L=lines(pl);where={o:k for k,(a,_) in enumerate(L) for o in a};rwhere={r:k for k,(_,b) in enumerate(L) for r in b};ar=linkchart.arrows(result,pl['rows']);pdf=Pdf()
    x0,x1=M+22,W-M-6;RH=166;y=M+36
    def head():
        pdf.text(M,M+10,title or result['name'],14,b=True)
        pdf.text(M,M+25,'Top: reverse dies.  Bottom: obverse dies, in the order of the sequence. Each line goes on in the next, like text.  Thicker: more coins.  Dashed: goes on in another line; “Ob 12 / 3” is Ob 12 in line 3.',8,MUTED)
    head();partners=defaultdict(list)
    for (o,r),v in pl['links'].items():partners[r].append(o)
    seen=drawn=False
    for k,(A,B) in enumerate(L):
        if y+RH>H-M:pdf.new();head();y=M+36
        yt,yb=y+40,y+122;room=x1-x0;s=min(46,room/max(1,len(B)));xr={r:x0+s*(j+.5) for j,r in enumerate(B)};want=[];last=x0
        for o in A:
            q=[xr[r] for r in B if (o,r) in pl['links']];last=sum(q)/len(q) if q else last;want.append(last-x0)
        step=min(46,room/len(A));xo={o:x0+x for o,x in zip(A,linkchart.settle(want,step,room-step/2))}
        pdf.text(M+4,(yt+yb)/2+5,str(k+1),13,(165,175,182),True,'m')
        for r in B:
            for o in partners[r]:
                if o in xo:v=pl['links'][o,r];pdf.line(xr[r],yt,xo[o],yb,LINE,.5+.35*min(v,6))
        for o,P,Q in ar:
            q=linkchart.nearest(P,Q,xr)
            if q and o in xo:drawn=True;pdf.arrow(xr[q[0]],xr[q[1]],yt+3)
        for r in B:
            pdf.dot(xr[r],yt,2.4,RED);t=n[f'r{r}'];away=sorted((o for o in partners[r] if o not in xo),key=where.get)
            flat=s>=max(12,pdf.width(t,6.5)+2)
            if not flat:pdf.text(xr[r],yt-5,t,6.5,up=True)
            else:pdf.text(xr[r],yt-5,t,7,a='m')
            if away:
                seen=True;N=[f"{naming.tag('obv',n[f'o{o}'])} / {where[o]+1}" for o in away];N=N if len(N)<4 else N[:2]+[f'+{len(N)-2} more']
                y0=yt-(12 if flat else 7+pdf.width(t,6.5));pdf.dash(xr[r],y0,xr[r],y0-8)
                if s>=24:
                    for q,t in enumerate(reversed(N)):pdf.text(xr[r],yt-23-6*q,t,min(5.6,5.6*(s-1)/max(1,pdf.width(t,5.6))),AMBER,a='m')
                else:                                                  # no room beside each other: upright, two columns at most
                    N=[f"{naming.tag('obv',n[f'o{o}'])} / {where[o]+1}" for o in away];N=N if len(N)<3 else [N[0],f'+{len(N)-1} more'];y0=yt-(22 if flat else 17+pdf.width(n[f'r{r}'],6.5))
                    for q,w in enumerate(N):pdf.text(xr[r]+(5.4*(q-.5) if len(N)>1 else 0),y0,w,4.8 if s>=11 else 4,AMBER,up=True)
        for o in A:
            pdf.dot(xo[o],yb,2.8,GREEN);t=naming.tag('obv',n[f'o{o}']);pdf.text(xo[o],yb+12,t,min(8,8*(step-1)/pdf.width(t,8,True)),b=True,a='m')
            if not any((o,r) in pl['links'] for r in B):                # its reverse dies all stand in other lines
                R=sorted((r for r in pl['cols'] if (o,r) in pl['links']),key=lambda r:rwhere[r])
                if R:seen=True;t=f"{naming.tag('rev',n[f'r{R[0]}'])} / {rwhere[R[0]]+1}"+(f' +{len(R)-1}' if len(R)>1 else '');pdf.dash(xo[o],yb+16,xo[o],yb+24);pdf.text(xo[o],yb+31,t,min(5.6,5.6*(step-1)/max(1,pdf.width(t,5.6))),AMBER,a='m')
            elif pl['hidden'].get(o) and not pl['none']:pdf.text(xo[o],yb+21,f"+{pl['hidden'][o]}",6.5,MUTED,a='m')
        y+=RH
    notes=[]
    if seen:notes.append('Dashed line, for example “Ob 12 / 3” above a reverse die: the link goes on to Ob 12, which stands in line 3.')
    if pl['hidden'] and not pl['none']:notes.append('“+3” under an obverse die: three more reverse dies, used with that obverse die only.')
    if ar:
        notes.append((linkchart.ARROW_NOTE+' In full:') if drawn else 'Order of use, as the changes on the obverse dies show (Stages):');say=lambda R:', '.join(naming.tag('rev',x) for x in sorted((n[f'r{r}'] for r in R),key=linkchart._key))
        notes+=[f"    {naming.tag('obv',n[f'o{o}'])}:  {say(P)}  before  {say(Q)}" for o,P,Q in ar]
    notes+=['']+linkchart.summary_lines(linkchart.stats(result));T=[w for t in notes for w in wrap(pdf,t,8,W-2*M)]
    if y+12*min(len(T),4)>H-M:pdf.new();head();y=M+44
    y+=6
    for t in T:
        if y>H-M:pdf.new();head();y=M+50
        pdf.text(M,y,t,8,MUTED);y+=12
    N=len(pdf.pages)
    for i,c in enumerate(pdf.pages):pdf.c=c;pdf.text(W-M,H-20,f'{i+1} / {N}',7.5,MUTED,a='r')
    return pdf.save(path,title or result['name'])
