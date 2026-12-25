"""Write a finished study as folders in the Ob / Re layout, plus a summary spreadsheet. Copies only."""
from pathlib import Path
import shutil,csv,time
import cv2
import numpy as np
from . import images,linkchart,study,match,align,stages,naming

def _name(t,c):
    """File name inside the study's folder: the study name is already on the top folder, so it is left out here.
    ' : ' shows in Finder as ' / '."""
    if c['obverse'] and c['reverse']:return f"{naming.tag('obv',c['obverse'])} : {naming.tag('rev',c['reverse'])}{c['letter']} {c['id']}"
    if c['obverse']:return f"{naming.tag('obv',c['obverse'])}{c['letter']} {c['id']}"
    if c['reverse']:return f"{naming.tag('rev',c['reverse'])}{c['letter']} {c['id']}"
    return c['id']

def _why(e):
    return e.strerror if isinstance(e,OSError) and e.strerror else str(e)

def _die_aligned(result,side,ks,S,bad):
    """The coins of one die (positions ks on this side) turned, scaled and shifted onto one reference coin of the die
    (the one that matches the rest best), so flipping through a die's photos works like Blink.
    The coins are placed on a larger white canvas first, so a bigger or off-centre flan is never cut off;
    then all photos of the die are trimmed to the same square that holds every one of them.
    Returns {coin index: image}; coins whose photo cannot be read are put in bad {coin index: problem}."""
    d=result['sides'][side];ref=None
    for k in sorted(ks,key=lambda k:-S[k,ks].sum()):           # the best-matching coin that can be read
        try:A=study.crop(result,d['coins'][k],side)[0];ref=k;break
        except Exception as e:bad[d['coins'][k]]=_why(e)
    if ref is None:return {}
    ri=d['coins'][ref];pad=int(A.shape[0]*.25);WW=A.shape[1]+2*pad;HH=A.shape[0]+2*pad
    die={ri:cv2.copyMakeBorder(A,pad,pad,pad,pad,cv2.BORDER_CONSTANT,value=(255,255,255))};fa=None
    for k in ks:
        i=d['coins'][k]
        if k==ref or i in bad:continue
        try:B=study.crop(result,i,side)[0]
        except Exception as e:bad[i]=_why(e);continue
        M=None
        try:
            if fa is None:fa=study.feats(result,ri,side)
            M,_=match.alignment(fa,study.feats(result,i,side))
            M=align.finetune(A,B,M)
        except Exception:M=None
        if M is None:Mp=np.float32([[1,0,pad],[0,1,pad]])
        else:Mp=np.asarray(M,np.float32).copy();Mp[:,2]+=pad
        die[i]=cv2.warpAffine(B,Mp,(WW,HH),flags=cv2.INTER_CUBIC,borderValue=(255,255,255))
    # one square for the whole die that holds every coin, with a small margin
    ink=np.zeros((HH,WW),bool)
    for im in die.values():ink|=im.min(2)<245
    ys,xs=np.nonzero(ink)
    if len(xs):
        cx,cy=(xs.min()+xs.max())/2,(ys.min()+ys.max())/2;r=max(xs.max()-xs.min(),ys.max()-ys.min())/2*1.03+4
        x0,y0,x1,y1=int(max(0,cx-r)),int(max(0,cy-r)),int(min(WW,cx+r)),int(min(HH,cy+r))
        die={i:im[y0:y1,x0:x1].copy() for i,im in die.items()}     # copies, so the big padded images are freed
    return die

def _write_crop(img,dest):
    ok,buf=cv2.imencode('.jpg',img,[cv2.IMWRITE_JPEG_QUALITY,95]);buf.tofile(str(dest))

def export(result,dest,type_name=None,progress=None):
    """Returns (folder written, files that could not be read). An unreadable photo is listed in
    'Photos not included.txt' and the export goes on without it."""
    t=type_name or result['name'];dest=Path(dest)
    if dest.exists() and any(dest.iterdir()):dest=dest.with_name(dest.name+time.strftime(' %Y-%m-%d %H.%M'))
    dest.mkdir(parents=True,exist_ok=True);rows=[];place={};skipped={};stage={'obv':{},'rev':{}}
    for s,book in stages.BOOK.items():          # the stage of its die each coin was sorted into
        for l in result.get(book,{}):stage[s].update(stages.stage_of(result,int(l),s))
    for i,c in enumerate(result['coins']):
        if not c.get('source'):continue
        top=dest/(naming.tag('obv',c['obverse']) if c['obverse'] else 'Obverse not found')
        folder=top/(naming.tag('rev',c['reverse']) if c['reverse'] else '.')
        folder.mkdir(parents=True,exist_ok=True);base=_name(t,c);place[i]=(folder,base)
        photo=c['files'].get('photo')
        if photo:
            try:shutil.copy2(photo,folder/(base+Path(photo).suffix.lower()))
            except OSError as e:skipped.setdefault(photo,('photo',_why(e)))
        rows.append(dict(coin=c['id'],obverse_die=naming.tag('obv',c['obverse']) if c['obverse'] else '',reverse_die=naming.tag('rev',c['reverse']) if c['reverse'] else '',**{f'{w}_stage':stage[s][c['id']]+1 if c['id'] in stage[s] else '' for s,w in (('obv','obverse'),('rev','reverse'))},
                         letter=c['letter'],die_link=('Reverse die also used with obverse dies '+', '.join(map(str,c['die_link']))) if c.get('die_link') else '',
                         checked='yes' if c.get('checked') else '',sides_swapped_in_photo='yes' if c.get('swapped') else '',same_coin_as=c.get('same_coin_as',''),file=photo or ', '.join(c['source'].values())))
    # side crops, one die at a time: lined up within the die and written at once
    # (holding a whole big study's aligned photos took more memory than the Mac has)
    for s,sub,suffix in (('obv','OBVs','o'),('rev','REVs','r')):
        if s not in result['sides']:continue
        d=result['sides'][s];S=np.asarray(d['scores'],float);groups={};bad={};done=0
        for k,l in enumerate(d['labels']):groups.setdefault(l,[]).append(k)
        for ks in groups.values():
            lined=_die_aligned(result,s,ks,S,bad)
            for k in ks:
                i=d['coins'][k];done+=1
                if i in place and s in result['coins'][i]['source']:
                    if i in bad:skipped.setdefault(result['coins'][i]['source'][s],(s,bad[i]))
                    else:
                        folder,base=place[i];(folder/sub).mkdir(exist_ok=True)
                        _write_crop(lined[i],folder/sub/f'{base}{suffix}.jpg')
                if progress:progress(s,done,len(d['coins']))
            del lined
    with (dest/f'{t} die study.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]) if rows else ['coin']);w.writeheader();w.writerows(rows)
    if rows and any(c.get('obverse') and c.get('reverse') for c in result['coins']):
        linkchart.svg(result,dest/f'{t} die links.svg',t);linkchart.table(result,dest/f'{t} die link table.csv')
    if result.get('problems') or skipped:
        with (dest/'Photos not included.txt').open('w',encoding='utf-8') as f:
            for p in result.get('problems',[]):f.write(f"{p['file']}  ({p['side']}): {p['problem']}\n")
            for file,(side,why) in skipped.items():f.write(f"{file}  ({side}): could not be read for the export: {why}\n")
    return dest,list(skipped)
