"""How dies are named on screen, in charts and in exports: 'Ob 12' / 'Re 5' unless you choose other letters
(Study menu > Die names). Only the letters change; the numbers, and what is saved in a study, stay the same."""
CHOICES=[('Ob ','Re '),('O','R'),('A','P')]          # A / P: anvil and punch die
NAMES={'obv':'Ob ','rev':'Re '}

def clean(t):
    """Letters typed by hand, made safe for folder names and the PDF (Latin letters); a word gets a space before the number, one letter does not."""
    t=''.join(c for c in str(t) if c.isprintable() and c not in '/:\\' and c.encode('cp1252','ignore')).strip().lstrip('.')[:10].strip()
    return t+' ' if len(t)>1 else t

def use(o,r):
    """Use these letters from now on. Both are needed, and they must differ. Returns whether they were taken."""
    o,r=clean(o),clean(r)
    if not o or not r or o.lower()==r.lower():return False
    NAMES.update(obv=o,rev=r);return True

def tag(side,n):return f'{NAMES[side]}{n}'
